"""Embedding, the fifth step of the pipeline.

Reads [Chunks].jsonl from chunking, routes by data_ownership, gets the vectors through the model
gateway, writes them with their metadata to Chroma and logs the run.

The steps:
  (1) Fields and uniqueness: key fields not empty, each chunk_id once in the paper; checked before
      the gateway or Chroma is touched.
  (2) Route by ownership: self to the cloud slot embed_cloud, entrusted to the local slot
      embed_local; a missing or unknown ownership stops the paper (nothing is guessed, nothing goes
      to the cloud by default).
  (3) For entrusted data, the gateway's healthcheck asks whether the local model is ready (without
      sending text). If not, EmbedLocalNotReadyError stops the paper with nothing written; this
      module never catches it to call embed_cloud instead. That the local endpoint is a loopback
      address is enforced by the gateway's Ollama adapter.
  (4) The collection must not hold another embedding_model or vector_type (a different model
      means re-embedding the library); an incomplete read-back stops the paper as well.
  (5) No chunk_id may already be in the collection (vectors are only added). One case replaces: the
      paper was converted again and its stored vectors belong to the text before that. They are removed
      right before the write, when all new vectors are made and saved.
  (6) All vectors are made in memory first, chunk by chunk, and checked; any failure before the
      write leaves nothing written. A chunk's checkpoint on disk is written only after the model that
      answered is known to be bge-m3. The write goes in batches of at most 5000 (Chroma's limit) and is
      checked after; a failure while writing deletes this run's vectors by embedding_run_id, so nothing
      is left, and raises. Then they are kept once more for the research search (chunk_vectors.py).

Chroma 1.5.9 ignores an id that is already stored, keeping the old value, and raises
DuplicateIDError for a repeated id within one add; that is why step (1) checks uniqueness itself.
One writer is assumed: the duplicate check and the add are not atomic and Chroma has no
cross-process lock; the run_id check after the write is the last guard.

This module only reads the ownership, picks the slot, calls the gateway's embed and healthcheck,
writes to Chroma and logs. Endpoint, model, name normalization, the loopback rule, the health check
and the ownership message are the gateway's; the canonical model name comes from the gateway.

Each vector's metadata has 12 fields and is never changed afterwards.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from memorive.platform.logs import log, log_error
from memorive.models.gateway import CANONICAL_EMBED_MODEL as CANON_EMBED_MODEL   # the gateway's canonical name
from memorive.models.gateway import canonical_embed_model
from memorive.models.gateway import embed as model_gateway_embed
from memorive.models.gateway import healthcheck as model_gateway_healthcheck

from memorive.documents.processing import chunk_vectors
from memorive.documents.processing.config import COLLECTION, chroma_dir
from memorive.documents.processing.errors import (EmbedLocalNotReadyError, DocumentProcessingError, OwnershipMissingError,
                     OwnershipRouteError, VectorDuplicateError,
                     VectorModelConflictError, VectorWriteVerifyError)
from memorive.documents.processing.chroma_durability import (
    drop_embedding_checkpoint, ensure_chroma_writable, write_embedding_checkpoint)

VECTOR_TYPE = "chunk"                   # chunk vectors only; card field vectors are not made here
_SLOT = {"self": "embed_cloud", "entrusted": "embed_local"}    # ownership -> gateway slot
_BACKEND = {"embed_cloud": "cloud", "embed_local": "local"}
_MAX_ADD_BATCH = 5000                   # below Chroma's limit of 5461
_STRUCTURE_METADATA = ("page_start", "page_end", "section_path", "block_type")


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    with temporary.open("xb") as stream:
        stream.write(
            json.dumps(
                value,
                ensure_ascii=False,
                allow_nan=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            + b"\n"
        )
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _spool_root(target: str, paper_id: str, source_sha256: str) -> Path:
    safe_paper = "".join(
        character if character.isalnum() or character in "._-" else "_"
        for character in str(paper_id)
    )[:96]
    parent = (chroma_dir(target).parent / "embedding-spool").resolve(strict=False)
    return (parent / f"{safe_paper}_{source_sha256[:20].lower()}").resolve(
        strict=False
    )


def _spool_record_path(root: Path, index: int, chunk_id: str) -> Path:
    identity = hashlib.sha256(chunk_id.encode("utf-8")).hexdigest()[:16]
    return root / f"{index:06d}_{identity}.json"


def _load_spooled_vector(path: Path, record: dict) -> tuple[list[float], str] | None:
    if not path.is_file():
        return None
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise VectorWriteVerifyError(
            f"[{record['chunk_id']}] 嵌入恢复检查点结构无效；已挡下。"
        )
    text_sha = hashlib.sha256(record["text"].encode("utf-8")).hexdigest().upper()
    vector = value.get("vector")
    if (
        value.get("chunk_id") != record["chunk_id"]
        or value.get("text_sha256") != text_sha
        or value.get("embedding_model") != CANON_EMBED_MODEL
        or not isinstance(value.get("provider_model_id"), str)
        or not isinstance(vector, list)
        or not vector
        or any(
            not isinstance(item, (int, float)) or isinstance(item, bool)
            for item in vector
        )
    ):
        raise VectorWriteVerifyError(
            f"[{record['chunk_id']}] 嵌入恢复检查点与当前 chunk 不一致；已挡下。"
        )
    # COMPATIBILITY (兼容): earlier versions wrote the checkpoint before the model's name was checked, so one
    # may hold another model's vector under the name bge-m3. It is embedded again and overwritten.
    if canonical_embed_model(value["provider_model_id"]) != CANON_EMBED_MODEL:
        return None
    return [float(item) for item in vector], value["provider_model_id"]


def _remove_spool(root: Path, target: str) -> None:
    parent = (chroma_dir(target).parent / "embedding-spool").resolve(strict=False)
    resolved = root.resolve(strict=False)
    if resolved.parent != parent or not resolved.name:
        raise VectorWriteVerifyError("嵌入检查点清理路径越界；已保留检查点并挡下。")
    if resolved.is_dir():
        shutil.rmtree(resolved)


def _now_minute() -> str:
    """One timestamp for the run, with the offset, to the minute (not one per chunk)."""
    return datetime.now().astimezone().isoformat(timespec="minutes")


def _open_collection(target: str):
    """Open or create the Chroma collection, in the ops area outside the library; chromadb is loaded here."""
    import chromadb                                   # loaded here, so the package imports without chromadb
    cdir = chroma_dir(target)
    cdir.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(cdir))
    name = COLLECTION[target]
    return client.get_or_create_collection(name), name


def _validate_records(recs: list, chunk_ids: list, paper_id, src: str):
    """(1) Key fields present and each chunk_id once (before the gateway or Chroma; only chunk ids are logged)."""
    for r in recs:                                     # key fields present (None in metadata would make Chroma raise)
        cid, pid = r.get("chunk_id"), r.get("paper_id")
        if not (isinstance(cid, str) and cid.strip()):
            log_error("M1e", "chunk_id 缺失/非法,挡下", context={
                "step": "embed/字段校验", "paper_id": str(paper_id), "source": src,
                "error": f"有 chunk 的 chunk_id 缺失/非字符串:{cid!r};无法作向量 id,挡下。"})
            raise DocumentProcessingError(f"[{paper_id}] chunk_id 缺失/非法:{cid!r}。")
        if not (isinstance(pid, str) and pid.strip()):
            log_error("M1e", "paper_id 缺失/非法,挡下", context={
                "step": "embed/字段校验", "paper_id": str(paper_id), "chunk_id": cid, "source": src,
                "error": f"chunk {cid} 的 paper_id 缺失/非字符串:{pid!r};挡下。"})
            raise DocumentProcessingError(f"[{paper_id}] chunk {cid} 的 paper_id 缺失/非法。")
        txt = r.get("text")                            # text a non-empty string
        if not (isinstance(txt, str) and txt.strip()):
            log_error("M1e", "chunk text 缺失/空,挡下", context={
                "step": "embed/字段校验", "paper_id": str(paper_id), "chunk_id": cid, "source": src,
                "error": f"chunk {cid} 的 text 缺失/空/非字符串;无可嵌,挡下。"})
            raise DocumentProcessingError(f"[{paper_id}] chunk {cid} 的 text 缺失/空;挡下。")
    seen, dups = set(), set()                          # each chunk_id once in the paper
    for c in chunk_ids:
        (dups if c in seen else seen).add(c)
    if dups:
        log_error("M1e", "篇内 chunk_id 重复,挡下", context={
            "step": "embed/唯一性", "paper_id": str(paper_id), "source": src,
            "error": f"同篇 chunk_id 重复 {sorted(dups)[:5]}(共 {len(dups)});一篇内 chunk_id 必须唯一,挡下(零写入)。"})
        raise VectorDuplicateError(f"[{paper_id}] 篇内重复 chunk_id {sorted(dups)[:5]};必须唯一。")


def _route(recs: list, paper_id, src: str) -> str:
    """(2) The paper's one ownership; missing, not a string, unknown or mixed stops it."""
    raw = [r.get("data_ownership") for r in recs]
    # Type first, then strip: a value that is not a string, or empty, is unreadable and stops the paper.
    bad = [v for v in raw if not isinstance(v, str) or not v.strip()]
    if bad:
        kinds = sorted({repr(v) if isinstance(v, str) else type(v).__name__ for v in bad})
        log_error("M1e", "归属标记缺失/非字符串,挡下(未上云)", context={
            "step": "embed/分流", "paper_id": str(paper_id), "source": src,
            "error": f"有 chunk 的 data_ownership 缺失/空/非字符串({kinds});归属不明**绝不默认上云**,挡下待人确认(拍板①)。"})
        raise OwnershipMissingError(f"[{paper_id}] 有 chunk 归属缺失/非字符串({kinds});归属不明不嵌入、绝不默认云端。")
    owners = {v.strip() for v in raw}
    unknown = owners - {"self", "entrusted"}
    if unknown:
        log_error("M1e", "归属标记非法,挡下(未上云)", context={
            "step": "embed/分流", "paper_id": str(paper_id), "source": src,
            "error": f"未知 data_ownership 值 {sorted(unknown)};只认 self/entrusted,挡下。"})
        raise OwnershipRouteError(f"[{paper_id}] 未知归属值 {sorted(unknown)};只认 self/entrusted。")
    if len(owners) > 1:
        log_error("M1e", "同篇归属不一致,挡下", context={
            "step": "embed/分流", "paper_id": str(paper_id), "source": src,
            "error": f"同篇 chunks 归属混合 {sorted(owners)};一篇应统一归属,挡下。"})
        raise OwnershipRouteError(f"[{paper_id}] 同篇归属混合 {sorted(owners)};一篇应统一,挡下。")
    return owners.pop()


def _safety_valve(paper_id):
    """(3) For entrusted data: is the local model ready? If not, stop with nothing written."""
    hc = model_gateway_healthcheck("embed_local")               # GET /api/tags only, no chunk text; the loopback rule applies
    if not hc.get("ready"):
        msg = hc.get("message") or "[MODEL_GATEWAY/embed_local] 本地嵌入未就绪;他人托付数据已挡下、未上云。"
        log_error("M1e", "安全阀:他人托付+本地未就绪,挡下(未上云)", context={
            "step": "embed/安全阀", "paper_id": str(paper_id),
            "dependency": "ollama/bge-m3(embed_local)", "error": msg})
        raise EmbedLocalNotReadyError(msg)           # raised as it is; never caught to use embed_cloud


def _check_rebuild_conflict(col, col_name, paper_id):
    """(4) Stop when stored vectors have another embedding_model or vector_type. An incomplete
    read-back (paging in a future chromadb, say) stops too, so another model is never missed."""
    total = col.count()
    if total == 0:
        return                                        # an empty collection: no conflict
    metas = col.get(include=["metadatas"]).get("metadatas") or []
    if len(metas) < total:
        log_error("M1e", "整库一致性检查取回不全,保守挡下", context={
            "step": "embed/整库检查", "paper_id": str(paper_id),
            "error": f"collection {col_name} count={total} 但 get 只回 {len(metas)};无法确保穷尽,保守挡下(防漏检异模型)。"})
        raise VectorModelConflictError(
            f"collection {col_name} 一致性检查取回不全({len(metas)}<{total});保守挡下,请人工核查。")
    # None stays: metadata without embedding_model or vector_type counts as a conflict
    models = {(m or {}).get("embedding_model") for m in metas}
    vtypes = {(m or {}).get("vector_type") for m in metas}
    if models - {CANON_EMBED_MODEL}:                  # None (a missing field) counts too
        shown = sorted(map(str, models))              # map(str), so None sorts with strings
        log_error("M1e", "整库重嵌冲突:模型不一致/缺失,挡下", context={
            "step": "embed/整库检查", "paper_id": str(paper_id),
            "error": (f"collection {col_name} 含 embedding_model={shown}(非全 {CANON_EMBED_MODEL},None=缺字段);"
                      f"换模型=整库重嵌、不能新旧混查。")})
        raise VectorModelConflictError(
            f"collection {col_name} 含模型 {shown}(非全 {CANON_EMBED_MODEL});换模型须整库重嵌(清库/新 collection),不能混入。")
    if vtypes - {VECTOR_TYPE}:
        shown = sorted(map(str, vtypes))
        log_error("M1e", "向量类型冲突/缺失,挡下", context={
            "step": "embed/整库检查", "paper_id": str(paper_id),
            "error": f"collection {col_name} 含 vector_type={shown}(非全 {VECTOR_TYPE},None=缺字段;防卡片字段向量混入 chunk 库)。"})
        raise VectorModelConflictError(
            f"collection {col_name} 含 vector_type {shown}(非全 {VECTOR_TYPE});不与 chunk 向量混库。")


def _check_duplicates(col, chunk_ids, paper_id):
    """(5) Stop when a chunk_id is already stored (Chroma's add would ignore it silently)."""
    existing = col.get(ids=chunk_ids).get("ids") or []
    if existing:
        log_error("M1e", "chunk_id 已存在,挡下(只增不改)", context={
            "step": "embed/去重", "paper_id": str(paper_id),
            "error": (f"{len(existing)} 个 chunk_id 已在 collection(如 {existing[:3]});"
                      f"只增不改,要重嵌请清库/新 collection/走重嵌流程。")})
        raise VectorDuplicateError(
            f"[{paper_id}] {len(existing)} 个 chunk_id 已存在;只增不改,勿重复写。")


def _outdated_ids(col, recs, paper_id) -> list:
    """The ids stored for this paper when their texts are not the paper's chunks as they are now."""
    stored = col.get(where={"paper_id": paper_id}, include=["documents"])
    texts = dict(zip(stored.get("ids") or [], stored.get("documents") or []))
    return [] if texts == {r["chunk_id"]: r["text"] for r in recs} else list(texts)


def _remove_outdated(col, outdated, paper_id):
    """Remove a paper's vectors of an earlier conversion. Adding over a leftover id would be ignored silently
    and keep the old text, so nothing may be left. After an interruption here the next run writes the saved
    vectors without asking the model again."""
    col.delete(where={"paper_id": paper_id})
    left = col.get(where={"paper_id": paper_id}).get("ids") or []
    log("M1e", "旧文字的向量已移除", data={"paper_id": paper_id, "removed": len(outdated) - len(left)})
    if left:
        raise VectorWriteVerifyError(f"[{paper_id}] 旧文字的向量还剩 {len(left)} 条；未写入新向量。")


def _verify_written(col, chunk_ids, run_id, paper_id):
    """After the write: the count read back and this run's run_id, model and vector_type must all match."""
    got = col.get(ids=chunk_ids, include=["metadatas"])
    got_ids = got.get("ids") or []
    if len(got_ids) != len(chunk_ids):
        raise VectorWriteVerifyError(f"[{paper_id}] 写后校验数量不符:写 {len(chunk_ids)}、回 {len(got_ids)}。")
    for m in (got.get("metadatas") or []):
        if not (m and m.get("embedding_run_id") == run_id
                and m.get("embedding_model") == CANON_EMBED_MODEL
                and m.get("vector_type") == VECTOR_TYPE):
            raise VectorWriteVerifyError(f"[{paper_id}] 写后校验:metadata 与本批不符。")


def _write_atomic(col, chunk_ids, vectors, metadatas, documents, run_id, paper_id):
    """(6) Write in batches of at most 5000 and check; on any failure delete this run's vectors by
    run_id, leaving nothing, and raise."""
    try:
        for i in range(0, len(chunk_ids), _MAX_ADD_BATCH):
            s = slice(i, i + _MAX_ADD_BATCH)
            col.add(ids=chunk_ids[s], embeddings=vectors[s], metadatas=metadatas[s], documents=documents[s])
        _verify_written(col, chunk_ids, run_id, paper_id)
    except Exception as exc:
        try:
            col.delete(where={"embedding_run_id": run_id})     # delete exactly this run's vectors
        except Exception as del_exc:
            log_error("M1e", "回滚失败(需人工按 run_id 清理)", context={
                "step": "embed/回滚", "paper_id": str(paper_id),
                "error": f"写失败后按 run_id={run_id} 回滚亦失败:{type(del_exc).__name__}: {del_exc}"})
        if not isinstance(exc, DocumentProcessingError):                       # a Chroma exception: log it and raise this package's error
            log_error("M1e", "写入失败(已回滚),转受控", context={
                "step": "embed/写入", "paper_id": str(paper_id),
                "error": f"{type(exc).__name__}: {exc};已按 run_id={run_id} 回滚零残留。"})
            raise VectorWriteVerifyError(
                f"[{paper_id}] 写入失败(已回滚零残留):{type(exc).__name__}: {exc}") from exc
        raise                                                 # a known error (the check after the write): raised as it is


def _vector_metadata(r: dict, *, ownership: str, provider_model_id: str,
                     backend: str, embedded_at: str, run_id: str) -> dict:
    """Build Chroma metadata and additively preserve valid DocumentChunk structure fields."""
    metadata = {
        "paper_id": r["paper_id"],
        "chunk_id": r["chunk_id"],
        "data_ownership": ownership,
        "embedding_model": CANON_EMBED_MODEL,
        "provider_model_id": provider_model_id,
        "embed_backend": backend,
        "embedded_at": embedded_at,
        "embedding_run_id": run_id,
        "vector_type": VECTOR_TYPE,
        "review_status": "pending",
        "is_derived": False,
        "chunk_schema_version": str(r.get("chunk_schema_version", "1")),
    }
    for key in ("page_start", "page_end"):
        value = r.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            metadata[key] = value
    for key in ("section_path", "block_type"):
        value = r.get(key)
        if isinstance(value, str) and value.strip():
            metadata[key] = value.strip()
    return metadata


def _keep_for_research(target, paper_id, recs, vectors) -> None:
    """Keep the vectors for the research search (chunk_vectors.py). When that fails the paper is searched there by its
    words, and the service copies the vectors from Chroma at its next start."""
    source = (recs[0].get("source_anchor") or {}).get("source_sha256")
    try:
        chunk_vectors.keep(chunk_vectors.file_for(target), paper_id, [r["text"] for r in recs], vectors,
                           model=CANON_EMBED_MODEL, source_sha256=source)
    except Exception as exc:  # noqa: BLE001 - the step itself is done
        log_error("M1e", "向量未能另存给研究检索", context={
            "step": "embed/另存", "paper_id": str(paper_id), "error": f"{type(exc).__name__}: {exc}"})


def embed(chunks_jsonl, *, target: str = "sandbox") -> dict:
    """Embed one paper's [Chunks].jsonl and write the vectors; returns a summary of the run."""
    p = Path(chunks_jsonl)
    if not p.exists():
        log_error("M1e", "Chunks 不存在", context={
            "step": "embed", "error": f"Chunks jsonl 不存在: {p}", "source": str(p)})
        raise DocumentProcessingError(f"Chunks 不存在: {p}")
    recs = [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not recs:
        log_error("M1e", "Chunks 为空", context={
            "step": "embed", "error": f"Chunks 为空、无可嵌: {p}", "source": str(p)})
        raise DocumentProcessingError(f"Chunks 为空: {p}")
    paper_id = recs[0].get("paper_id")
    chunk_ids = [r.get("chunk_id") for r in recs]

    # (1) fields and uniqueness
    _validate_records(recs, chunk_ids, paper_id, str(p))

    # (2) route by ownership
    ownership = _route(recs, paper_id, str(p))
    slot = _SLOT[ownership]
    backend = _BACKEND[slot]

    # (3) the local model must be ready for entrusted data
    if slot == "embed_local":
        _safety_valve(paper_id)

    # (4) and (5): set aside an HNSW store that cannot be reopened before the Chroma client is made.
    try:
        ensure_chroma_writable(target)
    except RuntimeError as exc:
        raise VectorWriteVerifyError(str(exc)) from exc
    col, col_name = _open_collection(target)
    _check_rebuild_conflict(col, col_name, paper_id)
    outdated = _outdated_ids(col, recs, paper_id)
    if not outdated:
        _check_duplicates(col, chunk_ids, paper_id)

    # (6) Each chunk's model result is saved as it comes; Chroma still gets the whole paper at once.
    # After a crash of the process or the local service, the run continues from the last saved chunk
    # without paying for earlier calls again.
    run_id = uuid.uuid4().hex          # the full 128 bits: run_id is what a rollback deletes by, so a shortened id could delete another run's vectors
    embedded_at = _now_minute()
    vectors, provider_ids = [], set()
    source_sha256 = hashlib.sha256(p.read_bytes()).hexdigest().upper()
    spool_root = _spool_root(target, str(paper_id), source_sha256)
    spool_root.mkdir(parents=True, exist_ok=True)
    _atomic_json(
        spool_root / "manifest.json",
        {
            "schema_version": "DesktopEmbeddingSpool-v1",
            "paper_id": paper_id,
            "source_sha256": source_sha256,
            "chunk_count": len(recs),
            "embedding_model": CANON_EMBED_MODEL,
            "raw_text_recorded": False,
        },
    )
    reused_checkpoint_count = 0
    new_embedding_count = 0
    from memorive.platform.progress import scope
    with scope('VECTOR_GENERATION', chunk_ids) as node_units:
        for index, r in enumerate(recs):
            checkpoint_path = _spool_record_path(spool_root, index, r["chunk_id"])
            recovered = _load_spooled_vector(checkpoint_path, r)
            if recovered is not None:
                vector, provider_id = recovered
                vectors.append(vector)
                provider_ids.add(provider_id)
                reused_checkpoint_count += 1
                node_units.complete(r["chunk_id"])
                continue
            res = model_gateway_embed(slot, [r["text"]])            # the gateway checked one vector came back and normalized the model name
            embs = res.get("embeddings") or []
            if len(embs) != 1:                            # checked again here
                log_error("M1e", "单块嵌入返回数量异常", context={
                    "step": "embed/累积", "paper_id": str(paper_id), "chunk_id": r["chunk_id"],
                    "error": f"chunk {r['chunk_id']} 返回 {len(embs)} 条(期望 1);零写入。"})
                raise VectorWriteVerifyError(f"[{r['chunk_id']}] 单块返回数量异常;零写入。")
            v = embs[0]                                   # a malformed vector (empty, None, not numbers)
            if not (isinstance(v, (list, tuple)) and v
                    and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)):
                log_error("M1e", "嵌入向量畸形,挡下", context={
                    "step": "embed/累积", "paper_id": str(paper_id), "chunk_id": r["chunk_id"],
                    "error": f"chunk {r['chunk_id']} 返回向量非空数值列表(len={len(v) if hasattr(v,'__len__') else '?'});零写入。"})
                raise VectorWriteVerifyError(f"[{r['chunk_id']}] 嵌入向量畸形;零写入。")
            if res.get("embedding_model") != CANON_EMBED_MODEL:     # the normalized name of the model that answered
                log_error("M1e", "嵌入模型归一化后非预期", context={
                    "step": "embed/一致性", "paper_id": str(paper_id), "chunk_id": r["chunk_id"],
                    "error": f"chunk {r['chunk_id']} 的 embedding_model={res.get('embedding_model')}(期望 {CANON_EMBED_MODEL});零写入。"})
                raise VectorModelConflictError(
                    f"[{paper_id}] 向量模型是 {res.get('embedding_model')},处理流程 02 只支持 {CANON_EMBED_MODEL};零写入。")
            accepted_vector = [float(item) for item in v]
            vectors.append(accepted_vector)
            provider_id = str(res.get("provider_model_id") or CANON_EMBED_MODEL)
            provider_ids.add(provider_id)
            _atomic_json(
                checkpoint_path,
                {
                    "schema_version": "DesktopEmbeddingChunkCheckpoint-v1",
                    "chunk_id": r["chunk_id"],
                    "text_sha256": hashlib.sha256(
                        r["text"].encode("utf-8")
                    ).hexdigest().upper(),
                    "embedding_model": CANON_EMBED_MODEL,
                    "provider_model_id": provider_id,
                    "vector": accepted_vector,
                    "raw_text_recorded": False,
                },
            )
            new_embedding_count += 1
            node_units.complete(r["chunk_id"])

    if len(vectors) != len(recs):                     # the total count
        raise VectorWriteVerifyError(f"[{paper_id}] 累积向量数 {len(vectors)} ≠ chunk 数 {len(recs)};零写入。")
    provider_model_id = "|".join(sorted(x for x in provider_ids if x)) or CANON_EMBED_MODEL

    documents = [r["text"] for r in recs]             # documents: the cleaned chunk texts (stored outside the library)
    metadatas = [
        _vector_metadata(
            r,
            ownership=ownership,
            provider_model_id=provider_model_id,
            backend=backend,
            embedded_at=embedded_at,
            run_id=run_id,
        )
        for r in recs
    ]

    if outdated:
        drop_embedding_checkpoint(p, target=target, paper_id=paper_id)
        chunk_vectors.forget(chunk_vectors.file_for(target), paper_id)
        _remove_outdated(col, outdated, paper_id)
    _write_atomic(col, chunk_ids, vectors, metadatas, documents, run_id, paper_id)
    try:
        write_embedding_checkpoint(
            p,
            target=target,
            embedding_run_id=run_id,
            embedding_model=CANON_EMBED_MODEL,
        )
    except Exception as exc:
        try:
            col.delete(where={"embedding_run_id": run_id})
        except Exception:
            pass
        raise VectorWriteVerifyError(
            f"[{paper_id}] 嵌入完成检查点落盘失败，本批已回滚:{type(exc).__name__}"
        ) from exc
    _remove_spool(spool_root, target)
    _keep_for_research(target, paper_id, recs, vectors)

    log("M1e", "嵌入完成", data={
        "paper_id": paper_id, "collection": col_name, "backend": backend, "chunks": len(recs),
        "embedding_model": CANON_EMBED_MODEL, "embedding_run_id": run_id, "embedded_at": embedded_at})
    return {"paper_id": paper_id, "collection": col_name, "backend": backend,
            "count": len(recs), "embedding_run_id": run_id, "embedded_at": embedded_at,
            "reused_checkpoint_count": reused_checkpoint_count,
            "new_embedding_count": new_embedding_count,
            "durable_resume_enabled": True}

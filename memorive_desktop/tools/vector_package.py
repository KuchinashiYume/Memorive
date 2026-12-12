"""Split the frozen Chroma runtime out of a fresh onedir build, before inventorying it."""
from hashlib import sha256
import json
from zipfile import ZIP_DEFLATED, ZipFile

MODULES = {"chromadb", "chromadb_rust_bindings", "onnxruntime", "grpc"}
DISTRIBUTIONS = {"chromadb", "onnxruntime", "grpcio"}


def vector_member(name):
    return name in MODULES or (name.endswith(".dist-info") and name.partition("-")[0] in DISTRIBUTIONS)


def split_runtime(output, package_id):
    internal = output / "dist/Memorive/_internal"
    target = output / "Memorive-vectors"
    target.mkdir()
    for package in internal.iterdir():
        if vector_member(package.name):
            package.rename(target / package.name)
    for module in MODULES:
        if not (target / module / "__init__.py").is_file():
            raise ValueError("MISSING_VECTOR_MODULE:" + module)
    if (target / "chromadb/test").exists():
        raise ValueError("CHROMA_TESTS_IN_PACKAGE")
    archive = output / (package_id + "-vectors.zip")
    hashes = {}
    with ZipFile(archive, "x", ZIP_DEFLATED, compresslevel=9) as bundle:
        for path in sorted(target.rglob("*")):
            if path.is_file():
                name = path.relative_to(target).as_posix()
                data = path.read_bytes()
                hashes[name] = sha256(data).hexdigest()
                bundle.writestr(target.name + "/" + name, data)
    (internal / "vector-files.json").write_text(json.dumps(hashes, sort_keys=True), encoding="utf8")
    return {"archive": archive.name, "files": len(hashes), "sha256": sha256(archive.read_bytes()).hexdigest()}

"""The steps of the self-check that are about the inbox."""
from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from app_files import sha256_file
from page_calls import evaluate_promise

if TYPE_CHECKING:
    from self_check.run import Run


def import_a_pdf(run: Run) -> None:
    """A PDF is imported through the inbox."""
    run.native_pdf_source = run.evidence_dir / "native-ui-real-user.pdf"
    native_pdf_bytes = run.test_pdf.read_bytes()
    with run.native_pdf_source.open("xb") as stream:
        stream.write(native_pdf_bytes)
    run.native_pdf_source_sha256 = sha256_file(run.native_pdf_source)
    run.native_pdf_stage = run.api.stage_inbox_paths([str(run.native_pdf_source)])
    run.native_pdf_import = run.api.call(
        "inbox.import_paths",
        {
            "paths": run.native_pdf_stage["paths"],
            "request_id": "native-ui-real-pdf-" + hashlib.sha256(native_pdf_bytes).hexdigest()[:16],
            "source_kind": "picker",
        },
    )
    run.native_pdf_item = run.native_pdf_import["items"][0]["item"]
    if run.native_pdf_item.get("state") == "DEDUPLICATED":
        existing_item_id = str(
            (run.native_pdf_item.get("dedupe_receipt") or {}).get(
                "existing_item_id", ""
            )
        )
        if not existing_item_id:
            raise RuntimeError("native UI PDF dedupe target missing")
        existing_detail = run.api.call(
            "inbox.item_detail", {"item_id": existing_item_id}
        )
        # The user-visible card belongs to the already-bound canonical
        # item.  Continue the UI proof against that card instead of the
        # hidden DEDUPLICATED audit row returned for the second import.
        run.native_pdf_item = {
            **run.native_pdf_item,
            "item_id": existing_detail["item_id"],
            "source_name": existing_detail["name"],
        }
    if sha256_file(run.native_pdf_source) != run.native_pdf_source_sha256:
        raise RuntimeError("native UI source PDF changed during import")


def drop_a_file(run: Run) -> None:
    """A file dropped on the inbox is imported and stays as it is."""
    run.native_drop_source = run.evidence_dir / "native-ui-drop-real-user.md"
    native_drop_bytes = (
        "# Native drop regression\n\n"
        "This file must travel through pywebviewFullPath and the controlled inbox staging boundary.\n"
    ).encode("utf-8")
    with run.native_drop_source.open("xb") as stream:
        stream.write(native_drop_bytes)
    run.native_drop_source_sha256 = sha256_file(run.native_drop_source)
    run.native_drop_receipt = run.drop_runtime["callback"]({
        "type": "drop",
        "dataTransfer": {
            "files": [{
                "name": run.native_drop_source.name,
                "size": run.native_drop_source.stat().st_size,
                "type": "text/markdown",
                "pywebviewFullPath": str(run.native_drop_source),
            }]
        },
    })
    if sha256_file(run.native_drop_source) != run.native_drop_source_sha256:
        raise RuntimeError("native drop source changed during import")
    run.native_drop_item_id = run.native_drop_receipt["item_ids"][0]
    run.native_drop_detail = run.api.call("inbox.item_detail", {"item_id": run.native_drop_item_id})


def delete_the_selected_item(run: Run) -> None:
    """Deleting the selected item closes its detail."""
    run.deleted_selected_detail = evaluate_promise(run.window, r"""
          (async () => {
            const root = document.querySelector('[data-desktop-route="inbox"] #desktop-inbox-preview');
            const selected = root.querySelector('.desktop-inbox-card[aria-selected="true"]');
            const itemId = selected?.dataset.itemId || null;
            const remove = selected?.querySelector('.desktop-inbox-delete');
            if (!itemId || !remove) throw new Error('SELECTED_INBOX_DELETE_TARGET_MISSING');
            remove.click();
            const started = Date.now();
            while (root.querySelector(`[data-item-id="${CSS.escape(itemId)}"]`)) {
              if (Date.now() - started > 12000) throw new Error('SELECTED_INBOX_DELETE_TIMEOUT');
              await new Promise((resolve) => setTimeout(resolve, 80));
            }
            await new Promise((resolve) => setTimeout(resolve, 160));
            const bridge = window.Memorive?.inboxBridge.inspect();
            return {
              deleted_item_id: itemId,
              card_absent: !root.querySelector(`[data-item-id="${CSS.escape(itemId)}"]`),
              detail_aria_hidden: root.querySelector('#desktop-right-panel').getAttribute('aria-hidden'),
              selected_card_count: root.querySelectorAll('.desktop-inbox-card[aria-selected="true"]').length,
              preview_child_count: root.querySelector('#inbox-preview').childElementCount,
              bridge_selected_item_id: bridge.selected_item_id,
              bridge_inspector_open: bridge.inspector_open,
            };
          })()
        """, timeout=20.0)

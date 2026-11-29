"""Immutable in-memory receipt ledger used by the broker and offline tests."""

from __future__ import annotations

from collections.abc import Iterable

from memorive.models.gateway.local_capability.contracts import canonical_sha256, validate_contract
from memorive.models.gateway.local_capability.errors import ReceiptConflict
from memorive.models.gateway.local_capability.types import LocalExecutionReceipt


class ReceiptLedger:
    def __init__(self) -> None:
        self._receipts: dict[str, LocalExecutionReceipt] = {}
        self._hashes: dict[str, str] = {}

    def record(self, receipt: LocalExecutionReceipt) -> str:
        from dataclasses import replace

        snapshot = validate_contract(receipt)
        digest = canonical_sha256(snapshot)
        receipt = replace(receipt, metrics=snapshot["metrics"], resource_peaks=snapshot["resource_peaks"])
        existing = self._hashes.get(receipt.receipt_id)
        if existing is not None and existing != digest:
            raise ReceiptConflict(receipt.receipt_id)
        self._receipts.setdefault(receipt.receipt_id, receipt)
        self._hashes.setdefault(receipt.receipt_id, digest)
        return digest

    def get(self, receipt_id: str) -> LocalExecutionReceipt | None:
        from copy import deepcopy

        return deepcopy(self._receipts.get(receipt_id))

    def hash_for(self, receipt_id: str) -> str | None:
        return self._hashes.get(receipt_id)

    def all(self) -> Iterable[LocalExecutionReceipt]:
        from copy import deepcopy

        return tuple(deepcopy(self._receipts[key]) for key in sorted(self._receipts))

    def __len__(self) -> int:
        return len(self._receipts)

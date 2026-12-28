"""Filesystem-only controls for candidate Architecture import admission."""

import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from ..linux_canon.prepare_container_canon__shared import (
    verify_candidate_architecture_imports,
)


class ArchitectureImportAdmission(TestCase):
    def setUp(self):
        self.context = Path(self.enterContext(TemporaryDirectory()))
        self.basis = {
            "revision": "a" * 40,
            "model_digest": sha256(b"frozen Model").hexdigest(),
            "carrier_pins_digest": sha256(
                b'{"frozen": "carriers"}\n'
            ).hexdigest(),
            "lean_version": "Lean (version fixture, aarch64-unknown-linux-gnu)",
        }
        self.package = self.context / "architecture-imports"
        payloads = {
            "LocalSolution.olean": b"checked seed",
            "Nested/Dependency.olean": b"checked dependency",
            "Nested/Dependency.olean.private": b"checked companion",
        }
        for relative, raw in payloads.items():
            path = self.package / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        self.receipt_path = self.package / "receipt.json"
        self.receipt = {
            "schema": "studio-architecture-imports-v1",
            "source_revision": self.basis["revision"],
            "model_sha256": self.basis["model_digest"],
            "carrier_pins_sha256": self.basis["carrier_pins_digest"],
            "lean_version": self.basis["lean_version"],
            "platform": ["linux", "aarch64"],
            "modules": {
                relative: sha256(raw).hexdigest()
                for relative, raw in payloads.items()
            },
        }
        self.write_receipt()
        (self.context / "architecture-imports-unrelated").write_bytes(
            b"outside the admission seam"
        )

    def write_receipt(self):
        raw = (json.dumps(self.receipt, sort_keys=True) + "\n").encode()
        self.receipt_path.write_bytes(raw)
        return sha256(raw).hexdigest()

    def inventory_rows(self):
        return {
            path.relative_to(self.context).as_posix(): (
                f"{sha256(path.read_bytes()).hexdigest()}  "
                f"{path.relative_to(self.context).as_posix()}"
            ).encode()
            for path in sorted(self.context.rglob("*"))
            if path.is_file() and path.name != "SHA256SUMS"
        }

    def verify(self, rows):
        return verify_candidate_architecture_imports(
            self.context, b"\n".join(rows) + b"\n", **self.basis
        )

    def test_admits_exact_rows_from_supplied_snapshot(self):
        rows = self.inventory_rows()
        (self.context / "SHA256SUMS").write_bytes(
            b"not the checked inventory\n"
        )
        self.assertEqual(
            self.verify(reversed(tuple(rows.values()))),
            sha256(self.receipt_path.read_bytes()).hexdigest(),
        )

    def test_rejects_stale_basis_even_with_matching_inventory(self):
        for key, stale in {
            "source_revision": "b" * 40,
            "model_sha256": "b" * 64,
            "carrier_pins_sha256": sha256(
                b'{"frozen":"carriers"}\n'
            ).hexdigest(),
            "lean_version": "another Lean version",
            "platform": ["linux", "x86_64"],
        }.items():
            with self.subTest(key=key):
                original = self.receipt[key]
                try:
                    self.receipt[key] = stale
                    self.write_receipt()
                    with self.assertRaisesRegex(
                        ValueError, "exact candidate basis"
                    ):
                        self.verify(self.inventory_rows().values())
                finally:
                    self.receipt[key] = original

    def test_rejects_missing_mismatched_duplicate_and_extra_rows(self):
        rows = self.inventory_rows()
        receipt_row = rows["architecture-imports/receipt.json"]
        payload_row = rows[
            "architecture-imports/Nested/Dependency.olean.private"
        ]
        wrong_payload_row = b"0" * 64 + payload_row[64:]
        for label, changed in {
            "missing receipt": [
                row for row in rows.values() if row != receipt_row
            ],
            "missing companion": [
                row for row in rows.values() if row != payload_row
            ],
            "mismatched": [
                wrong_payload_row if row == payload_row else row
                for row in rows.values()
            ],
            "identical duplicate": [*rows.values(), receipt_row],
            "conflicting duplicate": [*rows.values(), wrong_payload_row],
            "binary-marker duplicate": [
                *rows.values(),
                payload_row.replace(b"  ", b" *", 1),
            ],
            "extra": [
                *rows.values(),
                b"0" * 64 + b"  architecture-imports/Extra.olean",
            ],
        }.items():
            with (
                self.subTest(label=label),
                self.assertRaisesRegex(
                    ValueError, "does not exactly bind architecture-imports"
                ),
            ):
                self.verify(changed)

    def test_rejects_changed_payload_even_when_inventory_matches_files(self):
        (self.package / "Nested/Dependency.olean").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "does not match its receipt"):
            self.verify(self.inventory_rows().values())

    def test_rejects_missing_payload_even_when_inventory_matches_files(self):
        (self.package / "Nested/Dependency.olean").unlink()
        with self.assertRaisesRegex(
            ValueError, "differs from its exact receipt inventory"
        ):
            self.verify(self.inventory_rows().values())

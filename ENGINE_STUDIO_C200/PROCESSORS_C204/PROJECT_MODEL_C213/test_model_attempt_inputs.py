"""Pinned provenance receipts for the regular C213 Project Model input shape."""

import json
import unittest
from hashlib import sha256
from pathlib import Path

from .lean_engine.project_declarations import (
    PreparedProjectDeclarations,
    SourceRevision,
)
from .model_attempt_inputs import (
    capture_project_model_attempt_inputs,
    compiler_attempt_basis,
)
from .project_config_inputs import PublishedDeclaration


class ProjectModelAttemptInputsTests(unittest.TestCase):
    def _declarations(self, *, first_ref="AN-PC-1000@1", first_formal=None):
        return (
            PublishedDeclaration(
                SourceRevision("project/axiom.md", first_ref),
                "project_axiom",
                "ONT/CONT",
                "Project axiom",
                "A prose explanation.",
                "def project_axiom := True\n"
                if first_formal is None
                else first_formal,
            ),
            PublishedDeclaration(
                SourceRevision("project/rule.md", "AN-PC-1001@3"),
                "project_rule",
                "ONT/CONT",
                "Project rule",
                "Another prose explanation.",
                "theorem project_rule : True := by trivial\n",
            ),
        )

    def test_unchanged_selection_has_pinned_basis(self):
        receipt = capture_project_model_attempt_inputs(self._declarations())

        self.assertEqual(
            receipt.input_basis(),
            {
                "build_type": "project_model",
                "selected_atoms": [
                    {"atom_id": "AN-PC-1000", "version": 1},
                    {"atom_id": "AN-PC-1001", "version": 3},
                ],
                "selected_formal_blocks": [
                    {
                        "atom_id": "AN-PC-1000",
                        "block_type": "Formal Declaration",
                        "bytes": "def project_axiom := True\n",
                    },
                    {
                        "atom_id": "AN-PC-1001",
                        "block_type": "Formal Declaration",
                        "bytes": "theorem project_rule : True := by trivial\n",
                    },
                ],
                "formal_source_hash": "b8b258fe11b6a2b7d2c7de9cd96ee28add50fec75d9478ef06e0ad34c3295446",
            },
        )

    def test_revision_only_change_updates_pin_but_preserves_formal_hash(self):
        original = capture_project_model_attempt_inputs(self._declarations())
        revised = capture_project_model_attempt_inputs(
            self._declarations(first_ref="AN-PC-1000@2")
        )

        self.assertNotEqual(revised.selected_atoms, original.selected_atoms)
        self.assertEqual(
            revised.formal_source_hash, original.formal_source_hash
        )

    def test_changed_formal_bytes_change_formal_hash(self):
        original = capture_project_model_attempt_inputs(self._declarations())
        changed = capture_project_model_attempt_inputs(
            self._declarations(first_formal="def project_axiom := False\n")
        )

        self.assertNotEqual(
            changed.formal_source_hash, original.formal_source_hash
        )

    def test_source_order_is_part_of_the_hash(self):
        declarations = self._declarations()
        original = capture_project_model_attempt_inputs(declarations)
        reversed_basis = capture_project_model_attempt_inputs(
            declarations[::-1]
        )

        self.assertNotEqual(
            reversed_basis.formal_source_hash, original.formal_source_hash
        )

    def _prepared(
        self, selected, *, order=(0, 1), first_module="ProjectAxiom"
    ):
        modules = (first_module, "ProjectRule")
        declarations = [
            {
                "source": vars(selected[index].source),
                "body": selected[index].body,
                "template_id": selected[index].template_id,
                "viewpoint": selected[index].viewpoint,
                "module_name": modules[index],
                "project_parent": None,
            }
            for index in order
        ]
        raw = json.dumps(
            {"canonical": [], "declarations": declarations}
        ).encode("utf-8")
        return PreparedProjectDeclarations(
            Path("lean"),
            Path("model"),
            Path("package"),
            "Lean test fixture",
            "a" * 64,
            "b" * 64,
            frozenset(modules),
            raw,
        )

    def test_exact_attempt_binds_ordered_module_roster_and_request_bytes(self):
        selected = self._declarations()
        prepared = self._prepared(selected)
        evidence = compiler_attempt_basis(selected, prepared)
        self.assertEqual(
            evidence["compiler_request_sha256"],
            sha256(prepared.request).hexdigest(),
        )
        self.assertEqual(
            evidence["canonical_model_sha256"], prepared.model_sha256
        )
        self.assertEqual(
            evidence["canonical_build_receipt_sha256"], prepared.receipt_sha256
        )
        self.assertEqual(
            evidence["selected_modules"],
            [
                {
                    "source": vars(row.source),
                    "module_name": name,
                    "template_id": row.template_id,
                    "viewpoint": row.viewpoint,
                }
                for row, name in zip(
                    selected, ("ProjectAxiom", "ProjectRule"), strict=True
                )
            ],
        )
        renamed = compiler_attempt_basis(
            selected, self._prepared(selected, first_module="Renamed")
        )
        self.assertEqual(
            renamed["formal_source_hash"], evidence["formal_source_hash"]
        )
        self.assertNotEqual(
            renamed["compiler_request_sha256"],
            evidence["compiler_request_sha256"],
        )

    def test_exact_attempt_requires_same_selected_revisions_and_order(self):
        selected = self._declarations()
        for prepared in (
            self._prepared(selected, order=(1, 0)),
            self._prepared(self._declarations(first_ref="AN-PC-1000@2")),
        ):
            with (
                self.subTest(prepared=prepared.request_sha256),
                self.assertRaisesRegex(
                    ValueError, "differs from selected input"
                ),
            ):
                compiler_attempt_basis(selected, prepared)

    def test_missing_formal_block_fails_before_compilation(self):
        with self.assertRaisesRegex(
            ValueError, "Project Model Formal Declaration is missing"
        ):
            capture_project_model_attempt_inputs(
                self._declarations(first_formal="")
            )


if __name__ == "__main__":
    unittest.main()

"""Check that source-only and typed verification share the baseline artifacts."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import verify


class PolicySourcePreparation(unittest.TestCase):
    def test_cli_materializes_the_same_exact_sources_without_elaboration(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            active = root / "active"
            ready = root / "ready"
            review = root / "pinned-ready"
            ready_typed = root / "ready-typed"
            pinned = review / "selected.md"
            baseline = {"Policies/sample": "import Lean\n", "Selected": "def active := 1\n"}
            replacement = {**baseline, "Selected": "def ready := 2\n"}

            def sources(_lean):
                return {None: baseline, review: replacement}[verify.READY_REVIEW]

            with (
                patch.object(verify, "READY_REVIEW", None),
                patch.object(verify, "check_review") as check_review,
                patch.object(verify, "component_identity_checks", return_value="identity\n"),
                patch.object(verify, "registered_components", return_value=[({}, pinned)]),
                patch.object(verify, "compile_sources", side_effect=sources),
                patch.object(verify, "authored_endpoint_checks", return_value=("endpoints\n", "marked\n")),
                patch.object(verify, "active_endpoint_sources", return_value="selected\n"),
                patch.object(verify, "elaborate_case", return_value=(None, "")) as elaborate,
            ):
                self._main(active, "--sources-only")
                check_review.assert_not_called()
                self._main(ready, "--sources-only", "--ready-review-dir", str(review))
                check_review.assert_called_once_with(review)
                elaborate.assert_not_called()
                self._main(ready_typed, "--ready-review-dir", str(review))
                elaborate.assert_called_once_with(Path("lean").resolve(), ready_typed / "runs/baseline", replacement)

            active_files, ready_files = map(self._files, (active, ready))
            self.assertEqual(ready_files, self._files(ready_typed))
            selected = "runs/baseline/Selected.lean"
            self.assertEqual(active_files.pop(selected), b"def active := 1\n")
            self.assertEqual(ready_files.pop(selected), b"def ready := 2\n")
            self.assertEqual(active_files, ready_files)
            self.assertEqual(ready_files, {
                "ActiveEndpointSources.lean": b"selected\n",
                "authored_endpoints.lean": b"endpoints\n",
                "component_contract_paths.txt": f"{pinned}\n".encode(),
                "component_identities.lean": b"identity\n",
                "marked_endpoint_paths.txt": b"marked\n",
                "runs/baseline/Policies/sample.lean": b"import Lean\n",
            })

    def _main(self, destination, *flags):
        with patch.object(sys, "argv", ["verify.py", "lean", "--report-dir", str(destination), *flags]):
            verify.main()

    def _files(self, root):
        return {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*") if path.is_file()}


if __name__ == "__main__":
    unittest.main()

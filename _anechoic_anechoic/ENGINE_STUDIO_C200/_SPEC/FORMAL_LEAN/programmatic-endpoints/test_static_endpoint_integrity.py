"""Mutations/fixtures for the standalone endpoint advisory (no Lean)."""

import hashlib
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import static_endpoint_integrity as advisory


def wiring(expression):
    return f"def requiredCalls : List RequiredCall := {expression}\n\ndef unrelated := []\n"


def endpoint(owner, name, ep_id, flow="some .service"):
    return advisory.Endpoint(
        (owner, name), ep_id, ("test.md", "AN-S-1", "1", "-"), flow
    )


def write_package(
    path,
    atom,
    endpoint_id,
    owner,
    name,
    *,
    imports="import C215",
    status="active",
):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'''---
atom_id: {atom}
state:
  version: 3
  status: {status}
relations:
  IS_CONTAINED_BY: C215
---
## Formal Identity

```lean
{imports}
def endpoint_identity : EndpointIdentity := ⟨.{owner}, "{name}", some .background⟩
def endpoint_id : String := "{endpoint_id}"
```

## Formal Access

```lean
def access := 1
```

## Formal Contract

```lean
def contract := 1
```

## Formal Solution

```lean
def solution := 1
```
''',
        encoding="utf-8",
    )
    return path


def write_component(studio, identity):
    path = studio / "AN-S-200-SWE-COMPONENT_DECLARATION--architecture.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"""---
atom_id: AN-S-200
state:
  version: 1
  status: active
---
## Formal Identity

```lean
{identity}
```
""",
        encoding="utf-8",
    )
    return {"key": "architecture", "component_id": "C215", "path": path.name}


class EndpointIntegrityTests(unittest.TestCase):
    def test_healthy_literal_wiring(self):
        rows = [
            endpoint("db", "read", "EP1"),
            endpoint("files", "read", "EP2"),
        ]
        result = advisory.compare(
            rows,
            wiring(
                '[⟨.client, .db, "read"⟩, ⟨.client, Component.files, "read"⟩]'
            ),
            "",
        )
        self.assertEqual(([], 2, 2), result)

    def test_dangling_and_deferred_edges_are_not_stage1_failures(self):
        rows = [endpoint("db", "read", "EP1")]
        deferred = 'def deferredEndpoints : List (Component × String) := [(.later, "check")]'
        findings, literals, matched = advisory.compare(
            rows,
            wiring(
                '[⟨.client, .db, "read"⟩, ⟨.client, .otherDb, "read"⟩, ⟨.client, .later, "check"⟩]'
            ),
            deferred,
        )
        self.assertEqual((3, 1), (literals, matched))
        self.assertEqual(
            [
                ("unresolved", "unmatched-target"),
                ("unresolved", "deferred-target"),
            ],
            [(f.level, f.code) for f in findings],
        )
        self.assertIn(".client -> .otherDb/read", findings[0].detail)

    def test_nonliteral_members_comments_and_computed_suffix(self):
        rows = [endpoint("db", "read", "EP1")]
        text = wiring("""[
  /- ⟨.fake, .absent, "nested"⟩ /- nested -/ -/
  ⟨.client, .db, "read"⟩, -- ⟨.fake, .absent, "commented"⟩
  ⟨caller, .db, "read"⟩,
  ⟨.client, .db, name⟩,
  (if enabled then ⟨.fake, .absent, "conditional"⟩ else unknown)
  ] ++ (xs.flatMap fun caller => [⟨.fake, .absent, "computed"⟩])""")
        text += 'def other : List RequiredCall := [⟨.fake, .absent, "unrelated"⟩]\n'
        findings, literals, matched = advisory.compare(rows, text, "")
        self.assertEqual((1, 1), (literals, matched))
        self.assertEqual(
            [
                "computed-wiring",
                "nonliteral-edge",
                "nonliteral-edge",
                "nonliteral-edge",
            ],
            [f.code for f in findings],
        )
        self.assertIn("ComponentWiring.lean:4:", findings[1].detail)
        for body in (
            "buildCalls routes",
            '[⟨.fake, .absent, "filtered"⟩].filter allowed',
        ):
            with self.subTest(body=body):
                findings, literals, matched = advisory.compare(
                    rows, wiring(body), ""
                )
                self.assertEqual((0, 0), (literals, matched))
                self.assertEqual(["wiring-shape"], [f.code for f in findings])

    def test_legitimate_apc_local_tool_seed_and_computed_calls_are_coverage_only(
        self,
    ):
        rows = [
            endpoint("runner", "apc", "EP1", "some .background"),
            endpoint("runner", "local", "EP2"),
            endpoint("tools", "tool", "EP3", "some .end_user_request"),
            endpoint("model", "seed", "EP4"),
        ]
        findings, _, _ = advisory.compare(
            rows, wiring('[] ++ [⟨caller, .model, "seed"⟩]'), ""
        )
        self.assertEqual(
            [("unknown", "computed-wiring")]
            + [("hint", "no-literal-inbound")] * 4,
            [(f.level, f.code) for f in findings],
        )

    def test_duplicate_keys_and_ids_are_reported_independently(self):
        rows = [
            endpoint("db", "open", "EP1"),
            endpoint("db", "open", "EP2"),
            endpoint("db", "close", "EP1"),
        ]
        findings, _, _ = advisory.compare(rows, wiring("[]"), "")
        self.assertEqual(
            ["duplicate-endpoint-id", "duplicate-provider-name"],
            [f.code for f in findings if f.level == "confirmed"],
        )

    def test_active_provenance_and_ep27_ep28_import_shapes(self):
        verify = (advisory.ROOT / "verify.sh").read_text(encoding="utf-8")
        guarded = advisory.guarded_atoms(verify)
        cases = [
            ("AN-S-5361", "EP27", "import C215\nimport SolutionImports"),
            ("AN-S-5364", "EP28", "import DraftC217Publication"),
            ("AN-S-5334", "EP15", "import RuntimeHashDiscoveryPerBuilder"),
            ("AN-S-5359", "EP25", "import ModelCompilerManifest"),
        ]
        with TemporaryDirectory() as scratch:
            repo = Path(scratch)
            studio = repo / "studio"
            for atom, ep_id, imports in cases:
                filename = f"{atom}-SWE-DECLARED_PACKAGE--{ep_id}.md"
                path = write_package(
                    studio / "_SWE" / filename,
                    atom,
                    ep_id,
                    "architecture",
                    ep_id,
                    imports=imports,
                )
                for folder, status in (
                    ("01_draft", "draft"),
                    ("02_ready", "ready"),
                    ("09_archived", "archived"),
                    ("01_draft", "active"),
                    ("02_ready", "active"),
                    ("09_archived", "active"),
                ):
                    write_package(
                        studio / folder / path.name,
                        atom,
                        ep_id,
                        "architecture",
                        "not_current",
                        status=status,
                    )
            write_package(
                studio
                / "_SWE"
                / "AN-S-100@2-draft-SWE-DECLARED_PACKAGE--new.md",
                "AN-S-100",
                "EP100",
                "architecture",
                "not_current",
                status="draft",
            )
            component = write_component(
                studio, "def componentIdentity := C215"
            )
            component["path"] = "studio/" + component["path"]
            with patch.dict(
                os.environ,
                {
                    "ANECHOIC_STUDIO_INCLUDE_DRAFTS": "1",
                    "ANECHOIC_STUDIO_READY_REVIEW": "1",
                },
            ):
                rows = list(
                    advisory.active_endpoints(studio, repo, [component])
                )
            self.assertEqual(4, len(rows))
            found = []
            for path, entries, error in rows:
                self.assertIsNone(error)
                (row,) = entries
                path_string, atom, revision, digest = row.provenance
                self.assertEqual(
                    path.relative_to(studio).as_posix(), path_string
                )
                self.assertEqual("3", revision)
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(), digest
                )
                for finding in advisory.import_findings(
                    path, entries, guarded
                ):
                    self.assertEqual(
                        ("confirmed", "component-id-import"),
                        (finding.level, finding.code),
                    )
                    needle = (
                        "import SolutionImports"
                        if atom == "AN-S-5361"
                        else "import DraftC217Publication"
                    )
                    line = (
                        path.read_text(encoding="utf-8")
                        .splitlines()
                        .index(needle)
                        + 1
                    )
                    self.assertIn(
                        f":{line} (Formal Identity): {needle!r}",
                        finding.detail,
                    )
                    found.append(row.endpoint_id)
            self.assertEqual(["EP27", "EP28"], sorted(found))

    def test_direct_declaration_and_nonliteral_package(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            component = write_component(
                root,
                """def direct_endpoints : List (String × EndpointIdentity) :=
  [("EP1", ⟨.architecture, "build", none⟩)]""",
            )
            path = write_package(
                root / "AN-S-1-SWE-DECLARED_PACKAGE--computed.md",
                "AN-S-1",
                "EP2",
                "architecture",
                "computed",
            )
            path.write_text(
                path.read_text(encoding="utf-8").replace(
                    '"computed"', "computedName"
                ),
                encoding="utf-8",
            )
            (_, direct, error), (_, package, unknown) = (
                advisory.active_endpoints(root, root, [component])
            )
            self.assertIsNone(error)
            (row,) = direct
            self.assertEqual(("architecture", "build"), row.key)
            self.assertEqual("EP1", row.endpoint_id)
            self.assertEqual([], package)
            self.assertIn("not a supported literal", unknown or "")

    def test_awk_import_shape_parity(self):
        awk = shutil.which("awk", path="/usr/bin:/bin")
        if awk is None:
            self.skipTest("awk unavailable for verifier parity test")
        # Read the existing verifier's exact awk program, not the shell function.
        shell = (advisory.ROOT / "verify.sh").read_text(encoding="utf-8")
        match = re.search(
            r"check_component_imports\(\) \{\n    compile_only awk '(.*?)' \"\$@\"",
            shell,
            re.S,
        )
        self.assertIsNotNone(
            match,
            "the verifier guard changed; review the prototype's scope and rule",
        )
        assert match is not None
        samples = [
            "import C215",
            "import C217 \t",
            "import SolutionImports",
            "import DraftC217Publication",
            "  import C215",
            "public meta import C215",
            "meta public import C215",
            "import C215 -- comment",
            "import C215 C217",
            "import C215.Support",
            "import C21",
            "import C0217",
            "import\tC215",
            "-- import Other",
            "imports Other",
            "import",
            "import\u00a0NotSpaceInCLocale",
        ]
        for line in samples:
            with self.subTest(line=line):
                result = subprocess.run(
                    [awk, match[1]],
                    env={**os.environ, "LC_ALL": "C"},
                    input=line + "\n",
                    text=True,
                    capture_output=True,
                    check=False,
                )
                self.assertIn(result.returncode, (0, 1))
                python_rejects = bool(
                    advisory.IMPORT.search(line)
                    and not advisory.COMP_IMPORT.fullmatch(line)
                )
                self.assertEqual(result.returncode == 1, python_rejects)


if __name__ == "__main__":
    unittest.main()

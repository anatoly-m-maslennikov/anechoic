"""Focused AN-T-4538 Ready qualification; never an Active overlay or release gate."""

import argparse
import hashlib
import json
import os
import re
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from studio_atoms import (
    ATOM_ID,
    STUDIO,
    atoms,
    frontmatter,
    ready_candidate,
    revision,
    status,
)

PINS = {
    "AN-S-5308@15": "0ee88229aa1c9df7ae61742745e245115cfb2c0cf9d9bd6068c894b78542c029",
    "AN-S-5318@9": "6a69ea2bccf9d873e629e5d0b014f9d07b1609cd591f128f6221f8121ba5a97e",
    "AN-S-5324@7": "b40d1ac6aa7639ef250c1888344c1dd0cd8e0fed02f5e0be056fdcc9247197bb",
    "AN-S-5330@7": "dfeac179c76467aab00ba4f533b7372ed9202ef480971948540e82dd2b26e103",
    "AN-S-5352@7": "62eccf0b2bd9e3a955f6b435395226767f80062d118e0ea1fbf3d5f80c4e4081",
    "AN-S-5853@2": "234440fb9fd5e4be755c1b53d85a4b866e83b85a05e476bcbc18b25c9edd182e",
    "AN-S-5865@2": "4d3ec7f98c032ff936ecd3d371ac841eedda661367c469a1c044e6e7761060f9",
    "AN-S-5929@4": "bc6c8720010b398728146bf6b0fefcf740f398412aa667c99b2005dca170dd15",
    "AN-S-5931@2": "bf7d216ef895956f27e17b1f478402905045b66162b44166e1cd4f61598f4db6",
    "AN-S-5935@1": "475e7add5e16f93b258b5c887f250db76d33e1e23831166a8418a0feb9e559f8",
    "AN-S-5936@1": "64b784a7991d67ea5effd5a1d9407f20111b97b7cef4c7a3f6b3ed12a6e6fbe8",
    "AN-S-5938@1": "99dd3868f7d0e45c29bda0688a1d829e47043f0489aacff409d6c87892bb0133",
}
# Exact current predecessors, or None for a first revision. This is a local
# review roster, not a change to the shared delivery selector.
PREDECESSORS = {
    "AN-S-5308@15": "AN-S-5308@14",
    "AN-S-5318@9": "AN-S-5318@8",
    "AN-S-5324@7": "AN-S-5324@6",
    "AN-S-5330@7": "AN-S-5330@6",
    "AN-S-5352@7": "AN-S-5352@6",
    "AN-S-5853@2": "AN-S-5853@1",
    "AN-S-5865@2": "AN-S-5865@1",
    "AN-S-5929@4": "AN-S-5929@3",
    "AN-S-5931@2": "AN-S-5931@1",
    "AN-S-5935@1": None,
    "AN-S-5936@1": None,
    "AN-S-5938@1": None,
}
_RENAMED = "AN-S-5931@2"
LOCAL = {
    "C211RawCarrierContract": "036c3a252ee558b5874c9eeaae855d29c555696baa69c3a89dc3eedbe18802f3",
    "C211RawWatcherContract": "111f29f482c0fa83f44ca192d8a8715c6755b6b3d0dc5aea997ef2e15e930c21",
    "C211ProjectionHandoff": "281c5d81ba8f83e278f9417dca8b6f15afd343a74e855e651a9bc9f0400a0e92",
    "C211PathCheckpoint": "ca0eb74e53ced8fc3dfd63eaa688713907587f95159d323a0f46e040bcc8aa32",
    "ProjectDataCatalog": "d62734e12f781825f0acb81dc9c46c3471ef74ab68135d8c05f3b8978d6a05c7",
    "OwnedSchemaAdmission": "79599d632dd76d0a2807e1d66d8f30009d6f952ded70883bd6fcd57ea3f7211c",
    "OwnedSchemaAdmissionChecks": "586a0c7fc209b74c3b7bedd0fddeee2a3b037b9748296102c0bda8d14b4a12e0",
    "C211RawCatalogChecks": "6ca514e3faeed40d44730a284a418431253bc79752dcf24b05a439de8b83a738",
}
COMPONENTS = {"AN-S-5308@15", "AN-S-5318@9", "AN-S-5324@7"}
ENDPOINTS = {
    "AN-S-5330@7": "start_project",
    "AN-S-5352@7": "load_anechoic",
    "AN-S-5929@4": "start_loaders",
}
IMPORT = re.compile(r"^import ([a-zA-Z0-9_.]+)[ \t]*\n", re.M)
BLOCK = re.compile(r"^```lean\n(.+?)\n```[ \t]*$", re.M | re.S)
FORMAL = STUDIO / "_SPEC/FORMAL_LEAN"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _check_predecessor(ref, ready, candidates):
    expected = PREDECESSORS[ref]
    claims = ready_candidate(ready)[3]
    if expected is None:
        if candidates or claims:
            raise ValueError(
                f"{ref}: first Ready revision must have no Active predecessor"
            )
        return
    if len(candidates) != 1:
        raise ValueError(f"{ref}: expected one Active predecessor {expected}")
    (previous,) = candidates
    if (
        previous.is_symlink()
        or status(previous) != "active"
        or revision(previous, frontmatter(previous)) != expected
        or claims.count(expected) != 1
        or previous.parent.parent != ready.parent.parent
        or (previous.name != ready.name and ref != _RENAMED)
    ):
        raise ValueError(
            f"{ref}: no exact current Active predecessor {expected}"
        )


def selected(root=STUDIO):
    if PINS.keys() != PREDECESSORS.keys():
        raise ValueError(
            "Watcher Ready byte pins and predecessor roster differ"
        )
    active = {}
    for path in atoms(root):
        if match := ATOM_ID.match(path.name):
            active.setdefault(match[1], []).append(path)
    result = {}
    for ref, expected in PINS.items():
        atom_id = ref.split("@")[0]
        candidates = sorted(root.rglob(f"02_ready/{atom_id}-*.md"))
        if len(candidates) != 1:
            raise ValueError(f"{ref}: expected one Ready candidate")
        path = candidates[0]
        if (
            path.is_symlink()
            or status(path) != "ready"
            or revision(path, frontmatter(path)) != ref
            or digest(path) != expected
        ):
            raise ValueError(
                f"{ref}: Ready carrier no longer matches the reviewed bytes"
            )
        _check_predecessor(ref, path, active.get(atom_id, []))
        result[ref] = path
    return result


def _lean_blocks(path):
    blocks = BLOCK.findall(path.read_text())
    if not blocks:
        raise ValueError(f"No Lean blocks in {path}")
    return tuple(block + "\n" for block in blocks)


class Review:
    def __init__(self, host, work, paths):
        self.work = work
        self.lean = host / "lean/bin/lean"
        self.packages = tuple(
            host / name
            for name in ("formal-package", "rule-package", "model-package")
        )
        self.reported = {
            name: sha
            for sha, name in (
                line.split("  ", 1)
                for line in (host / "SHA256SUMS").read_text().splitlines()
            )
        }
        self.env = {
            **os.environ,
            "LEAN_PATH": os.pathsep.join(map(str, (work, *self.packages))),
        }
        self.sources = tuple(
            FORMAL / name
            for name in (
                "policy-library",
                "programmatic-spec",
                "programmatic-endpoints",
            )
        )
        source_tree = STUDIO.parents[1] / "ENGINE_STUDIO_C200/PROCESSORS_C204"
        self.sources += (
            STUDIO
            / "PROCESSORS_C204/ATOM_AND_RELATION_PROJECTION_C217/01_draft",
            source_tree / "ATOM_AND_RELATION_PROJECTION_C217",
            source_tree / "PROJECT_MODEL_C213/lean_engine",
        )
        self.built = set()
        self.building = set()
        self.host = host
        self.synthetic = {
            "BehaviorTraits.isolate_path_failures_within_a_batch": _lean_blocks(
                paths["AN-S-5936@1"]
            )[0],
        }

    def _check_packaged(self, path):
        if self.reported.get(path.relative_to(self.host).as_posix()) != digest(
            path
        ):
            raise ValueError(f"Unpinned dependency: {path}")

    def build(self, name):
        if name in self.built or name.split(".")[0] in ("Lean", "Std", "Init"):
            return
        module = Path(*name.split("."))
        target = self.work / module.with_suffix(".olean")
        candidates = [
            base / module.with_suffix(".lean")
            for base in self.sources
            if (base / module.with_suffix(".lean")).is_file()
        ]
        if name not in LOCAL and name not in self.synthetic:
            # C213's verified package already includes its checked manifest inputs.
            packages = (self.packages[2],) if candidates else self.packages
            for package in packages:
                packaged = package / module.with_suffix(".olean")
                if packaged.is_file():
                    self._check_packaged(packaged)
                    self.built.add(name)
                    return
        if name in self.synthetic:
            source = self.work / module.with_suffix(".lean")
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_text(self.synthetic[name])
        else:
            if len(candidates) != 1:
                raise ValueError(
                    f"Cannot resolve exact review dependency {name}"
                )
            source = candidates[0]
            if name in LOCAL and digest(source) != LOCAL[name]:
                raise ValueError(f"Reviewed Lean dependency changed: {name}")
        if name in self.building:
            raise ValueError(f"Cyclic review dependency: {name}")
        self.building.add(name)
        for dependency in IMPORT.findall(source.read_text()):
            self.build(dependency)
        target.parent.mkdir(parents=True, exist_ok=True)
        self.run(source, "-o", target)
        self.building.remove(name)
        self.built.add(name)

    def run(self, source, *options):
        subprocess.run(
            [self.lean, "-DwarningAsError=true", *options, source],
            cwd=source.parent,
            env=self.env,
            check=True,
        )

    def elaborate(self, ref, path):
        blocks = _lean_blocks(path)
        imports = tuple(
            dict.fromkeys(
                name for block in blocks for name in IMPORT.findall(block)
            )
        )
        if any("@[endpoint]" in block for block in blocks):
            imports = ("SolutionEntry", *imports)
        for name in imports:
            self.build(name)
        contents = "".join(f"import {name}\n" for name in imports) + "\n"
        parts = [IMPORT.sub("", block) for block in blocks]
        checks = []
        if ref in ENDPOINTS:
            identity, access, contract, solution = parts
            checks = [
                f"run_cmd FormalSpec.check_section_definitions {json.dumps('Formal ' + kind)} "
                f"{json.dumps(code, ensure_ascii=False)} [{json.dumps(name)}]\n"
                for kind, code, name in (
                    ("Access", access, "access"),
                    ("Contract", contract, ENDPOINTS[ref]),
                )
            ]
            parts = [
                identity,
                "namespace Contract\n",
                access,
                contract,
                "end Contract\n",
                "namespace ReviewedSolution\nopen Contract\n",
                solution,
                "end ReviewedSolution\n",
            ]
        out = self.work / (ref.replace("-", "_").replace("@", "_") + ".lean")
        out.write_text(contents + "\n".join(parts))
        self.run(out)
        print(f"PASS exact Ready Lean elaboration {ref}", flush=True)
        if checks:
            shape = out.with_name(out.stem + "_shape.lean")
            shape.write_text(contents + "\n".join(checks))
            self.run(shape)
            print(f"PASS exact Ready declaration shape {ref}", flush=True)


_CANDIDATE_BASE = {
    "AN-S-5308@12": "AN-S-5308@14",
    "AN-S-5314@7": "AN-S-5314@9",
}


@contextmanager
def _component_candidate(directory, ready):
    """Propose only the identified pins in scratch; never adopt the proposal."""
    import verify as policy

    try:
        registry = json.loads(policy.REGISTRATION.read_bytes())
    except (OSError, ValueError) as error:
        raise ValueError(
            "Cannot read the existing registry for a proposal"
        ) from error
    repo = STUDIO.parents[1]
    active = {revision(path, frontmatter(path)): path for path in atoms()}
    replacements = {
        ref.split("@")[0]: (ref, path) for ref, path in ready.items()
    }
    for previous, current in _CANDIDATE_BASE.items():
        (row,) = (r for r in registry["components"] if r["ref"] == previous)
        row.update(
            ref=current, path=active[current].relative_to(repo).as_posix()
        )
        print(
            f"Temporary registry proposal: {previous} → {current}", flush=True
        )
    for group in ("components", "entries"):
        for row in registry[group]:
            if (pin := replacements.get(row["ref"].split("@")[0])) is not None:
                ref, path = pin
                row.update(ref=ref, path=path.relative_to(repo).as_posix())
    effective = {
        ref: path
        for ref, path in active.items()
        if ref.split("@")[0] not in replacements
    }
    effective.update(ready)
    directory.mkdir()
    (directory / "ready-registration.json").write_text(json.dumps(registry))
    (directory / "ready-inputs.json").write_text(
        json.dumps(
            {
                "effective_atoms": [
                    {
                        "ref": ref,
                        "path": path.relative_to(repo).as_posix(),
                        "sha256": digest(path),
                    }
                    for ref, path in sorted(effective.items())
                ]
            }
        )
    )
    prior = policy.READY_REVIEW
    try:
        policy.READY_REVIEW = directory
        yield policy
    finally:
        policy.READY_REVIEW = prior


def _diagnose_components(runner, paths):
    with _component_candidate(
        runner.work / "candidate-registry", paths
    ) as policy:
        runner.synthetic["ActiveEndpointSources"] = (
            policy.active_endpoint_sources()
        )
        identities = policy.component_identity_checks()
        imports = dict.fromkeys(IMPORT.findall(identities))
        runner.synthetic["CandidateComponentIdentities"] = (
            "".join(f"import {name}\n" for name in imports)
            + "\n"
            + IMPORT.sub("", identities)
        )
    runtime = _lean_blocks(paths["AN-S-5308@15"])
    own_imports = tuple(
        dict.fromkeys(
            name for block in runtime[:3] for name in IMPORT.findall(block)
        )
    )
    runner.synthetic["c201_contract"] = "".join(
        f"import {name}\n" for name in own_imports
    ) + "\n".join(IMPORT.sub("", block) for block in runtime[:3])
    runner.build("CandidateComponentIdentities")
    runner.build("c201_contract")
    solution = runner.work / "C201CandidateSolution.lean"
    solution.write_text(runtime[3])
    for name in IMPORT.findall(runtime[3]):
        runner.build(name)
    runner.run(solution)
    print("PASS candidate C201 component declaration and solution", flush=True)
    for ref in sorted(COMPONENTS - {"AN-S-5308@15"}):
        runner.elaborate(ref, paths[ref])
    print(
        "Candidate component diagnostics do not adopt the registry or qualify the delivery gate."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("verified_host_package", type=Path)
    parser.add_argument(
        "--diagnose-component-candidate",
        action="store_true",
        help="try the component checks against a scratch registry proposal only",
    )
    args = parser.parse_args()
    paths = selected()
    failures = []
    with TemporaryDirectory(prefix="watcher-ready-") as location:
        runner = Review(
            args.verified_host_package.resolve(strict=True),
            Path(location),
            paths,
        )
        runner._check_packaged(runner.lean)
        if args.diagnose_component_candidate:
            _diagnose_components(runner, paths)
            if selected() != paths:
                raise ValueError("Ready sources changed during qualification")
            return
        for name in LOCAL:
            runner.build(name)
        for ref, path in paths.items():
            if ref not in COMPONENTS:
                print(f"Checking exact Ready Lean {ref}", flush=True)
                try:
                    runner.elaborate(ref, path)
                except (subprocess.CalledProcessError, ValueError) as error:
                    failures.append(ref)
                    print(
                        f"FAIL focused Ready qualification {ref}: {error}",
                        flush=True,
                    )
    if selected() != paths:
        raise ValueError("Ready sources changed during qualification")
    print(
        "Component blocks require the registered C200 environment; this check does not certify it."
    )
    if failures:
        raise SystemExit(
            "Unqualified focused Ready revisions: " + ", ".join(failures)
        )


if __name__ == "__main__":
    main()

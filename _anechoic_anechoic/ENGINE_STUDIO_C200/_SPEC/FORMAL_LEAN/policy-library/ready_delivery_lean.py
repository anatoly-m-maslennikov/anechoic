"""Assemble the exact selected Ready blocks for isolated Lean elaboration."""
import json
import re
import sys
from pathlib import Path

from ready_delivery_review import check_review, digest, review_paths
from studio_atoms import frontmatter, revision
from verify import ROOT, lean_section

ENDPOINTS = ROOT.parent / "programmatic-endpoints"
PINNED_IMPORTS = {
    "AN-S-5313": "DraftC206SplitDeliveryIntegration",
    "AN-S-5317": "DraftC210ExactUtf8Write",
    "AN-S-5371": "DraftC206SplitDeliveryIntegration",
    "AN-S-5378": "ReadyC207DeliveryRelay",
}
IMPORT = re.compile(r"^import [A-Za-z0-9_.]+\n", re.M)


def sections(path):
    source = path.read_text()
    return {heading: lean_section(path, "Formal " + heading)
            for heading in ("Identity", "Access", "Contract", "Solution", "Checks")
            if f"\n## Formal {heading}\n" in source}


def assemble(module, blocks, package=None, obligations=""):
    imports = [line for block in blocks.values() for line in IMPORT.findall(block)]
    blocks = {name: IMPORT.sub("", block) for name, block in blocks.items()}
    start, end = f"\nnamespace {module}\n", f"\nend {module}\n"
    if not package:
        return ("".join(dict.fromkeys(imports)) + start + blocks["Access"] + blocks["Contract"] + end
                + f"open {module}\n" + blocks.get("Checks", ""))
    heading_checks = "".join(
        f'run_cmd FormalSpec.check_section_definitions "Formal {heading}" '
        f"{json.dumps(blocks[heading], ensure_ascii=False)} [{json.dumps(name)}]\n"
        for heading, name in (("Access", "access"), ("Contract", package)))
    return ("".join(dict.fromkeys(["import SolutionEntry\n", *imports])) + start + blocks["Identity"]
            + heading_checks + "namespace Contract\n" + blocks["Access"] + blocks["Contract"]
            + "end Contract\n" + blocks["Solution"] + blocks["Checks"] + obligations + end)


def generate(review, output):
    check_review(review)
    review_paths_by_id = {revision(path, frontmatter(path)).split("@", 1)[0]: path
                          for path in review_paths(review)}
    modules = {
        "AN-S-5313": ("ReadyC206Component", None, ""),
        "AN-S-5317": ("ReadyC210Component", None, ""),
        "AN-S-5371": ("ReadyC206Entry", "invoke_tool", (ENDPOINTS / "ReadyC206EntryChecks.lean").read_text()),
        "AN-S-5378": ("ReadyC207Entry", "mcp_call_tool", (ENDPOINTS / "ReadyC207EntryChecks.lean").read_text()),
    }
    for ref, (module, package, obligations) in modules.items():
        path = review_paths_by_id[ref]
        imported = PINNED_IMPORTS[ref]
        artifact = ENDPOINTS / f"{imported}.lean"
        actual_pin = digest(artifact.read_bytes())
        if f"`{actual_pin}`" not in path.read_text():
            raise ValueError(f"{path}: authored {imported} import pin does not match {actual_pin}")
        blocks = sections(path)
        (output / f"{module}.lean").write_text(assemble(module, blocks, package, obligations))
        print(f"{module}: {path} sha256={digest(path.read_bytes())}; {imported} sha256={actual_pin}", flush=True)


if __name__ == "__main__":
    generate(*map(Path, sys.argv[1:]))

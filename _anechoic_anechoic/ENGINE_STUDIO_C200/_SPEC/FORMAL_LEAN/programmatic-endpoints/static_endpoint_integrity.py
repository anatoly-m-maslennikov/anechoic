"""Advisory Studio endpoint source checks. Does not run Lean or a gate."""

import json
import re
import shlex
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "policy-library"))
from studio_atoms import STUDIO, atoms, status  # noqa: E402
from verify import (  # noqa: E402
    ENDPOINT_CARRIER,
    ENDPOINT_IDENTITY,
    active_carrier_provenance,
    lean_block,
    package_carrier,
)

WORD = r"[A-Za-z_][A-Za-z_0-9]*"
COMP = rf"(?:Component)?\.({WORD})"
NAME = rf'"({WORD})"'
ENTRY = re.compile(
    rf"⟨\s*{COMP}\s*,\s*{NAME}\s*,\s*(none|some\s+\.{WORD})\s*⟩"
)
EDGE = re.compile(rf"⟨\s*{COMP}\s*,\s*{COMP}\s*,\s*{NAME}\s*⟩")
DEFERRED = re.compile(rf"\(\s*{COMP}\s*,\s*{NAME}\s*\)")
EP_ID = re.compile(r'^def endpoint_id : String := "(EP[0-9]+)"$', re.M)
DIRECT = re.compile(r'\(\s*"(EP[0-9]+)"\s*,\s*(⟨[^⟩]+⟩)\s*\)')
INACTIVE = {"01_draft", "02_ready", "09_archived"}
# Line-oriented C-locale equivalents of check_component_imports in verify.sh.
IMPORT = re.compile(r"^\s*((public|meta)\s+)*import\s", re.ASCII)
COMP_IMPORT = re.compile(r"^import C[0-9]{3}\s*$", re.ASCII)


@dataclass(frozen=True)
class Endpoint:
    key: tuple[str, str]
    endpoint_id: str | None
    provenance: tuple[str, str, str, str]
    flow: str

    def label(self):
        path, atom, revision, _sha = self.provenance
        return f"{self.endpoint_id or '(no EP ID)'} .{self.key[0]}/{self.key[1]} ({atom}@{revision}, {path})"


@dataclass(frozen=True)
class Finding:
    level: str
    code: str
    detail: str


def section(path, source, heading):
    marker = f"\n## Formal {heading}\n"
    before, present, rest = source.partition(marker)
    if not present or marker in rest:
        raise ValueError(f"expected one Formal {heading} section")
    body = rest.split("\n## ", 1)[0]
    code = lean_block(path, f"Formal {heading}", body)
    prose, fence, _ = body.partition("\n```lean\n")
    return code, (before + marker + prose + fence).count("\n") + 1


def literal_entry(provenance, value, ep_id):
    parsed = ENTRY.fullmatch(value.strip())
    if parsed is None:
        raise ValueError("endpoint_identity is not a supported literal")
    owner, name, flow = parsed.groups()
    return Endpoint((owner, name), ep_id, provenance, " ".join(flow.split()))


def direct_entries(path, studio, identity):
    if not re.search(r"^def direct_endpoints\b", identity, re.M):
        return None
    provenance = active_carrier_provenance(path, studio)
    entries, tail = literal_list(
        identity, "direct_endpoints", r"List \(String × EndpointIdentity\)"
    )
    if entries is None or tail:
        raise ValueError("direct_endpoints is not a literal list")
    manifests = []
    for value, _ in entries:
        member = DIRECT.fullmatch(value)
        if member is None:
            raise ValueError("direct_endpoints contains a nonliteral member")
        manifests.append(literal_entry(provenance, member[2], member[1]))
    return manifests


def package_entry(path, studio, source, identity):
    provenance = active_carrier_provenance(path, studio)
    owner = ENDPOINT_CARRIER.findall(source.partition("\n---\n")[0])
    if len(owner) != 1:
        raise ValueError("expected one carrier Component ID")
    declaration = ENDPOINT_IDENTITY.search(
        identity.split("\ndef endpoint_id ", 1)[0].rstrip()
    )
    ids = EP_ID.findall(identity)
    if declaration is None or (
        "-DECLARED_PACKAGE--" in path.name and len(ids) != 1
    ):
        raise ValueError(
            "expected one literal Endpoint identity and required EP ID"
        )
    return owner[0], [
        literal_entry(
            provenance, declaration[1], ids[0] if len(ids) == 1 else None
        )
    ]


def active_endpoints(studio, repo, components):
    """Retain duplicate Active identities; include registered components outside Studio."""
    packages = [path for path in atoms(studio) if package_carrier(path)]
    component_paths = [
        (repo / c["path"], c["component_id"]) for c in components
    ]
    scope = {c["key"]: c["component_id"] for c in components}
    for path, component_id in component_paths + [
        (path, None) for path in packages
    ]:
        if not path.is_file():
            yield path, [], f"registered carrier missing: {path}"
            continue
        if (
            INACTIVE.intersection(path.relative_to(repo).parts)
            or status(path) != "active"
        ):
            continue
        source = path.read_text(encoding="utf-8")
        try:
            identity, _ = section(path, source, "Identity")
            if component_id is None:
                component_id, manifests = package_entry(
                    path, studio, source, identity
                )
            else:
                manifests = direct_entries(path, studio, identity)
                if manifests is None:
                    continue
            if any(scope.get(m.key[0]) != component_id for m in manifests):
                raise ValueError(
                    "literal provider does not match the registered carrier Component ID"
                )
        except ValueError as error:
            yield path, [], f"{path}: {error}"
        else:
            yield path, manifests, None


# Only recognize literal top-level list members. Never search for tuples inside
# a computed item or the ++ tail; preserve line offsets through comments.
LEX = re.compile(r'"(?:[^"\\]|\\.)*"|--[^\n]*|/-')
BLOCK = re.compile(r"/-|-\/")
PAIRS = {"[": "]", "(": ")", "{": "}", "⟨": "⟩"}


def without_comments(text):
    pieces, end = [], 0
    while token := LEX.search(text, end):
        pieces.append(text[end : token.start()])
        end = token.end()
        if token[0] == "/-":
            depth = 1
            for boundary in BLOCK.finditer(text, end):
                depth += 1 if boundary[0] == "/-" else -1
                if depth == 0:
                    end = boundary.end()
                    break
            else:
                end = len(text)
            pieces.append(re.sub(r"[^\n]", " ", text[token.start() : end]))
        elif token[0].startswith("--"):
            pieces.append(" " * len(token[0]))
        else:
            pieces.append(token[0])
    return "".join(pieces) + text[end:]


def list_suffix(text, members):
    if text.lstrip().startswith("++"):
        return members, True
    if text.strip() and not re.match(
        r"[^\S\n]*\n(?:[ \t]*\n)*(?:def |private def |end |example\b|#|theorem |@\[)",
        text,
    ):
        return None, False
    return members, False


def literal_list(source, definition, type_pattern):
    """Return (top-level list members and source lines, unparsed ++ tail)."""
    text = without_comments(source)
    matches = list(
        re.finditer(
            rf"^def {definition}\s*:\s*{type_pattern}\s*:=\s*", text, re.M
        )
    )
    if (
        len(matches) != 1
        or text[matches[0].end() : matches[0].end() + 1] != "["
    ):
        return None, False
    start = matches[0].end()
    stack, members, item_start = [], [], start + 1
    for token in re.finditer(r'"(?:[^"\\]|\\.)*"|[\[\](){}⟨⟩,]', text[start:]):
        char = token[0]
        if char in PAIRS:
            stack.append(PAIRS[char])
        elif char in PAIRS.values() and (not stack or char != stack.pop()):
            break
        if (char == "," and stack == ["]"]) or not stack:
            pos = start + token.start()
            item = text[item_start:pos]
            if item.strip():
                item_line = (
                    text.count(
                        "\n", 0, item_start + len(item) - len(item.lstrip())
                    )
                    + 1
                )
                members.append((item.strip(), item_line))
            elif stack:
                return None, False
            item_start = pos + 1
            if not stack:
                return list_suffix(text[item_start:], members)
    return None, False


def guarded_atoms(shell):
    """Read the visible check_entry_manifest enrollment, not arbitrary shell control flow."""
    decision = re.search(
        r'if \[ "\$entry_kind" = (\w+) \] \|\| \[ -n "\$solution_type" \]; then\n'
        r"        check_component_imports ",
        shell,
    )
    choices = re.search(
        r'case "\$entry_kind" in\n(.*?)\n    esac', shell, re.S
    )
    if not decision or not choices:
        raise ValueError(
            "check_entry_manifest import guard shape not recognized"
        )
    kinds = {decision[1]}
    for patterns in re.findall(
        r"^        ([\w|]+)\)\n(?:(?!        ;;).)*?^            solution_type=\S+",
        choices[1],
        re.M | re.S,
    ):
        kinds.update(patterns.split("|"))
    beta_atom = r"\$\(beta_atom (AN-S-[0-9]+)\)"
    bindings, guarded = {}, set()
    for line in re.sub(r"\\\n[ \t]*", " ", shell).splitlines():
        if assignment := re.fullmatch(rf'(\w+)="{beta_atom}"', line):
            bindings[assignment[1]] = assignment[2]
        if line.startswith("check_entry_manifest "):
            args = shlex.split(line)
            if len(args) < 4 or args[3] not in kinds:
                continue
            if call := re.fullmatch(beta_atom, args[1]):
                guarded.add(call[1])
            elif atom := bindings.get(args[1].removeprefix("$")):
                guarded.add(atom)
    if not guarded:
        raise ValueError(
            "no literal import-guarded endpoint enrollments recognized"
        )
    return guarded


def import_findings(path, endpoints, guarded):
    # This scope is only check_entry_manifest's enrolled packages, not all formal imports.
    if (
        not endpoints
        or endpoints[0].provenance[1] not in guarded
        or not package_carrier(path)
    ):
        return
    endpoint = endpoints[0]
    source = path.read_text(encoding="utf-8")
    for heading in ("Identity", "Access", "Contract", "Solution"):
        if heading == "Access" and "-DECLARED_PACKAGE--" not in path.name:
            continue
        try:
            code, first = section(path, source, heading)
        except ValueError:
            yield Finding(
                "unknown",
                "import-scope",
                f"{endpoint.label()}: cannot extract Formal {heading}",
            )
            continue
        for line, text in enumerate(code.split("\n"), first):
            if IMPORT.search(text) and not COMP_IMPORT.fullmatch(text):
                yield Finding(
                    "confirmed",
                    "component-id-import",
                    f"{endpoint.label()}:{line} (Formal {heading}): {text.strip()!r}; expected import Cddd",
                )


def endpoint_keys(endpoints, findings):
    by_key, by_id = defaultdict(list), defaultdict(list)
    for endpoint in endpoints:
        by_key[endpoint.key].append(endpoint)
        if endpoint.endpoint_id:
            by_id[endpoint.endpoint_id].append(endpoint)
    for code, groups in (
        ("duplicate-endpoint-id", by_id),
        ("duplicate-provider-name", by_key),
    ):
        for matches in groups.values():
            if len(matches) > 1:
                findings.append(
                    Finding(
                        "confirmed",
                        code,
                        "; ".join(m.label() for m in matches),
                    )
                )
    return by_key.keys()


def deferred_endpoint_keys(admission):
    deferred, tail = literal_list(
        admission, "deferredEndpoints", r"List \(Component × String\)"
    )
    if tail:
        return set()
    return {
        match.groups()
        for value, _ in deferred or []
        if (match := DEFERRED.fullmatch(value))
    }


def compare(endpoints, wiring, admission):
    findings = []
    keys = endpoint_keys(endpoints, findings)
    edges, tail = literal_list(wiring, "requiredCalls", "List RequiredCall")
    if edges is None:
        findings.append(
            Finding(
                "unknown",
                "wiring-shape",
                "ComponentWiring.lean: requiredCalls has no recognized literal list",
            )
        )
        return findings, 0, 0
    if tail:
        findings.append(
            Finding(
                "unknown",
                "computed-wiring",
                "ComponentWiring.lean: requiredCalls ++ tail not evaluated",
            )
        )
    deferred_keys = deferred_endpoint_keys(admission)
    inbound = set()
    literal_count = 0
    for value, line in edges:
        if (edge := EDGE.fullmatch(value)) is None:
            findings.append(
                Finding(
                    "unknown",
                    "nonliteral-edge",
                    f"ComponentWiring.lean:{line}: requiredCalls member not evaluated",
                )
            )
            continue
        literal_count += 1
        caller, provider, name = edge.groups()
        key = provider, name
        detail = (
            f"ComponentWiring.lean:{line}: .{caller} -> .{provider}/{name}"
        )
        if key in deferred_keys:
            findings.append(
                Finding(
                    "unresolved",
                    "deferred-target",
                    f"{detail}: explicitly deferred in EndpointAdmission.lean",
                )
            )
        elif key not in keys:
            findings.append(
                Finding(
                    "unresolved",
                    "unmatched-target",
                    f"{detail}: no literal Active carrier match; pilot scope and formal target unknown",
                )
            )
        else:
            inbound.add(key)
    for endpoint in endpoints:
        if endpoint.key not in inbound:
            findings.append(
                Finding(
                    "hint",
                    "no-literal-inbound",
                    f"{endpoint.label()} [{endpoint.flow}]",
                )
            )
    return findings, literal_count, len(inbound)


def main():
    try:
        report_tree()
    except (OSError, ValueError, KeyError) as error:
        print(
            f"Could not read Studio advisory inputs: {error}", file=sys.stderr
        )
        return 2
    return 0


def report_tree():
    repo = STUDIO.parents[1]
    registration = ROOT.parent / "REGISTRATION.json"
    try:
        components = json.loads(registration.read_text(encoding="utf-8"))[
            "components"
        ]
    except (OSError, ValueError, KeyError) as error:
        raise ValueError(
            f"Invalid Component registration: {registration}"
        ) from error
    findings, endpoints = [], []
    try:
        guarded = guarded_atoms(
            (ROOT / "verify.sh").read_text(encoding="utf-8")
        )
    except ValueError as error:
        guarded = set()
        findings.append(Finding("unknown", "import-scope", str(error)))
    for path, rows, unknown in active_endpoints(STUDIO, repo, components):
        if unknown:
            findings.append(Finding("unknown", "carrier-shape", unknown))
        endpoints.extend(rows)
        findings.extend(import_findings(path, rows, guarded))
    compared, literals, inbound = compare(
        endpoints,
        (ROOT / "ComponentWiring.lean").read_text(encoding="utf-8"),
        (ROOT / "EndpointAdmission.lean").read_text(encoding="utf-8"),
    )
    findings.extend(compared)
    for finding in findings:
        print(f"{finding.level} [{finding.code}] {finding.detail}")
    summary = ", ".join(
        f"{sum(f.level == level for f in findings)} {level}"
        for level in ("confirmed", "unresolved", "unknown", "hint")
    )
    print(
        f"Advisory only: {len(endpoints)} literal Active Endpoint/Seed identities, {literals} literal requiredCalls, "
        f"{inbound} distinct matched targets; {summary}."
    )
    print(
        "Coverage is not reachability: APC, local, public tool, Seed and computed calls may have no literal inbound edge."
    )


if __name__ == "__main__":
    sys.exit(main())

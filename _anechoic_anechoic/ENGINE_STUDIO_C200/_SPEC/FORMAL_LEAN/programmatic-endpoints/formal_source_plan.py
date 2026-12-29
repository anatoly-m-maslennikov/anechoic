"""Internal no-Lean source-plan recorder for verify.sh (no .olean inputs)."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from stage1_lean_parallel import GROUP
from static_endpoint_integrity import EP_ID, ROOT, without_comments

SCHEMA = "studio-formal-source-plan/v1"
PARSER_SCHEMA = "studio-formal-parser-inputs/v1"
PARSER_RECEIPT = "parser-inputs.json"
MODULE = r"[A-Za-z_][A-Za-z_0-9']*(?:\.[A-Za-z_][A-Za-z_0-9']*)*"
IMPORT = re.compile(rf"(?:(?:public|meta)[ \t]+)*import[ \t]+({MODULE})[ \t]*")
IMPORT_START = re.compile(r"(?:(?:public|meta)\s+)*import\b")
# Exact pinned-toolchain interface used by this plan, not a namespace wildcard.
STDLIB = frozenset({"Init", "Lean", "Lean.Data.Json.Basic", "Lean.Data.Json.FromToJson",
                    "Lean.Data.Json.Parser", "Lean.Data.Json.Printer", "Std"})
EVENTS = "source-plan.events"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def normalize(arg, repo, scratch):
    return str(arg).replace(str(scratch), "$SCRATCH").replace(str(repo), "$REPO")


def json_file(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def import_lines(text):
    """Only recognize the current literal header forms; do not elaborate Lean."""
    imports, unknown, late = [], [], []
    in_header = True
    for line, raw in enumerate(without_comments(text).split("\n"), 1):
        value = raw.strip()
        if not value or (in_header and value in {"module", "prelude"}):
            continue
        if IMPORT_START.match(value):
            match = IMPORT.fullmatch(value)
            if not match:
                unknown.append(line)
            elif not in_header:
                late.append((match[1], line))
            else:
                imports.append((match[1], line))
        else:
            in_header = False
    return imports, unknown, late


def rule_imports(_unused_lean, libraries):
    """Replace only the Lean-backed header parser used by the policy emitter."""
    result = {}
    for module, text in libraries.items():
        imports, unknown, late = import_lines(text)
        if unknown or late:
            raise ValueError(f"Policy {module}: unsupported no-Lean import shape: {unknown or late}")
        result[module] = [target for target, _ in imports]
    return result


def append_event(scratch, cwd, search, phase, *args):
    fields = (str(len(args) + 1), str(cwd), str(search), phase, *map(str, args))
    with (scratch / EVENTS).open("ab") as log:
        log.write(("\0".join(fields) + "\0").encode())


def read_events(scratch):
    fields = (scratch / EVENTS).read_text(encoding="utf-8").split("\0")
    i = 0
    while i < len(fields) - 1:
        count = int(fields[i])
        if count < 2 or i + count + 3 >= len(fields):
            raise ValueError("truncated source-plan event")
        yield fields[i + 1:i + count + 3]
        i += count + 3


def record_bootstrap(scratch, base):
    for module in GROUP:
        append_event(scratch, base, scratch, "bootstrap", "-o", scratch / f"{module}.olean", f"{module}.lean")


def record_policy(scratch):
    import verify as policy

    destination = scratch / "contract-check"
    destination.mkdir()
    # prepare_baseline is also invoked by --sources-only and full verification;
    # preserve the returned order used by elaborate_case, not directory order.
    policy.rule_imports = rule_imports
    sources = policy.prepare_baseline(None, destination)
    baseline = destination / "runs/baseline"
    for module in sources:
        append_event(scratch, baseline, baseline, "policy", "-DwarningAsError=true", "-o",
                     f"{module}.olean", f"{module}.lean")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate carrier pin: {key}")
        result[key] = value
    return result


def validate_pins(repo, path, actual):
    raw = path.read_bytes()
    try:
        pins = json.loads(raw, object_pairs_hook=unique_object)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Malformed Active carrier pins: {path}") from error
    if not isinstance(pins, dict) or not pins or any(
        not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest) for digest in pins.values()
    ):
        raise ValueError("Expected the release Static Active carrier SHA-256 map")
    for name in pins:
        relative = Path(name)
        if (not name or relative.is_absolute() or relative.as_posix() != name or ".." in relative.parts
                or {"01_draft", "02_ready", "09_archived"}.intersection(relative.parts)):
            raise ValueError(f"Not a current checkout-relative carrier: {name}")
    inventory = actual(repo)
    if pins != inventory:
        drift = sorted(name for name in pins.keys() | inventory.keys() if pins.get(name) != inventory.get(name))
        raise ValueError(f"Frozen Active carrier inventory differs: {', '.join(drift)}")
    return raw, pins


def carrier_capture(repo):
    # Same import roots and authority as build_studio_candidate.sh's capture.
    sys.path[:0] = [str(repo), str(repo / "LAYER_5_QUALITY_ASSURANCE_C223"),
                   str(repo / "ENGINE_STUDIO_C200/PROCESSORS_C204")]
    from LAYER_5_QUALITY_ASSURANCE_C223.LAYER_1_TEST_GATES_C96.studio_boundary_inputs import (
        capture_carrier_digests,
    )

    return capture_carrier_digests(repo)


def begin(repo, scratch, output, path):
    raw, _ = validate_pins(repo, path, carrier_capture)
    if output.resolve().is_relative_to(repo):
        raise ValueError("Source-plan evidence must be outside the checkout")
    output.mkdir()
    (output / "active-pins.json").write_bytes(raw)
    (scratch / EVENTS).touch()


def record_import_failures(scratch, carrier, *paths):
    # The verifier's exact awk predicate already ran; attach origin and statement.
    files = {str(path): Path(path) for path in paths}
    result = (scratch / "import-rule.result").read_text(encoding="utf-8")
    with (scratch / "import-findings.jsonl").open("a", encoding="utf-8") as log:
        for failure in result.splitlines():
            match = re.fullmatch(r"(.+):([0-9]+): expected a component ID import", failure)
            if match is None or match[1] not in files:
                raise ValueError(f"Unexpected component import check diagnostic: {failure}")
            path, line = files[match[1]], int(match[2])
            fragment = path.read_text(encoding="utf-8")
            source = Path(carrier).read_text(encoding="utf-8")
            ids = EP_ID.findall(source)
            position = source.find(fragment)
            carrier_line = (source.count("\n", 0, position) + line
                            if position >= 0 and source.count(fragment) == 1 else None)
            log.write(json.dumps({"level": "error", "code": "component-id-import", "carrier": carrier,
                                  "endpoint_id": ids[0] if len(ids) == 1 else None, "carrier_line": carrier_line,
                                  "section_source": path.name, "line": line, "statement": fragment.split("\n")[line - 1]}) + "\n")


def c213_boundary(repo):
    # Use the Canon compiler's exact source manifest; never accept arbitrary
    # LAYER_* names or inspect a local package's stale .olean files.
    from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.linux_canon.prepare_container_canon__shared import (
        BLUEPRINT,
    )
    from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.lean_engine.verify import (
        canonical_source_receipt,
    )

    raw = canonical_source_receipt(repo / BLUEPRINT)
    try:
        names = json.loads(raw)["compiler_sources"]
    except (ValueError, KeyError) as error:
        raise ValueError("Malformed C213 canonical source receipt") from error
    return {".".join(Path(name).with_suffix("").parts) for name in names}, sha(raw)


def lean_invocation(cwd, args):
    output = None
    kind = "check"
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "-o" and i + 1 < len(args):
            output = (cwd / args[i + 1]).resolve()
            kind = "compile"
            i += 2
        elif arg == "--run":
            kind = "run"
            i += 1
        elif arg.startswith(("--root=", "-D")):
            i += 1
        elif arg.endswith(".lean") and (kind == "run" or i == len(args) - 1):
            return kind, (cwd / arg).resolve(), output
        else:
            break
    raise ValueError(f"Unrecognized Lean invocation: {args}")


def resolution(module, step, producers, external, source_roots):
    candidates = producers.get(module, ())
    prior = [row for row in candidates if row["index"] < step["index"] and row["output_root"] in step["search"]
             and not (step["phase"] == row["phase"] == "bootstrap")]
    if prior:
        earliest_root = next(root for root in step["search"] if any(row["output_root"] == root for row in prior))
        return "producer", next(row["index"] for row in reversed(prior) if row["output_root"] == earliest_root)
    future = [row for row in candidates if row["output_root"] in step["search"]]
    if future:
        return "out-of-order", future[0]["index"]
    if module in STDLIB:
        return "stdlib", None
    if step["phase"] != "policy" and module in external:
        return "c213", None
    if any((root / Path(*module.split(".")).with_suffix(".lean")).is_file() for root in source_roots):
        return "unscheduled-local", None
    if module.split(".", 1)[0] in {"Lean", "Init", "Std", "Lake"}:
        return "unknown", None
    return "missing", None


def source_snapshot(output, name, raw):
    path = output / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return name.as_posix()


def get_steps(repo, scratch, output):
    steps, findings, special = [], [], {}
    source_roots = {ROOT, ROOT.parent / "policy-library", (ROOT.parent / "programmatic-spec").resolve()}
    for work, search, phase, *args in read_events(scratch):
        cwd = Path(work).resolve()
        search_roots = [Path(root).resolve() for root in search.split(":") if root]
        if phase == "parser-cap":
            special[phase] = parser_roster(repo, scratch, cwd, args, deferred=deferred_parser_inputs(steps))
            continue
        if phase == "exporter":
            special[phase] = {"cwd": normalize(cwd, repo, scratch), "argv": [normalize(a, repo, scratch) for a in args]}
            continue
        index = len(steps)
        emitter = args.pop(0) if phase == "deferred" else None
        kind, source, olean = lean_invocation(cwd, args)
        source_roots.add(source.parent)
        module_path = None
        if olean is not None:
            output_root = (scratch / "contract-check/runs/baseline") if phase == "policy" else scratch
            module_path = olean.relative_to(output_root).with_suffix("")
            module = ".".join(module_path.parts)
        else:
            output_root, module = None, None
        origin = ("generated:" + source.relative_to(scratch).as_posix() if source.is_relative_to(scratch)
                  else "repo:" + source.relative_to(repo).as_posix())
        row = {"index": index, "phase": "verifier" if emitter else phase, "kind": kind, "module": module, "origin": origin,
               "source": None, "sha256": None, "cwd": normalize(cwd, repo, scratch),
               "argv": [normalize(a, repo, scratch) for a in args], "imports": [],
               "output_root": output_root, "search": search_roots}
        steps.append(row)
        if emitter:
            row["deferred_emitter"] = normalize(emitter, repo, scratch)
            findings.append({"level": "unknown", "code": "deferred-emission", "step": index, "origin": origin})
            continue
        try:
            raw = source.read_bytes()
        except FileNotFoundError:
            findings.append({"level": "error", "code": "missing-source", "step": index, "origin": origin})
            continue
        leaf = Path(*module_path.parts).with_suffix(".lean") if module_path else Path(source.name)
        row["source"] = source_snapshot(output, Path("sources") / f"{index:03}" / leaf, raw)
        row["sha256"] = sha(raw)
        row["imports"], unknown, late = import_lines(raw.decode("utf-8"))
        findings.extend({"level": "unknown", "code": "import-shape", "step": index, "line": line} for line in unknown)
        findings.extend({"level": "error", "code": "late-import", "step": index, "line": line, "module": name}
                        for name, line in late)
    return steps, findings, special, source_roots


def check_schedule(steps, source_roots, external):
    producers = defaultdict(list)
    for row in steps:
        if row["module"] and row["source"]:
            producers[row["module"]].append(row)
    findings = []
    for row in steps:
        imports = []
        for module, line in row["imports"]:
            result, index = resolution(module, row, producers, external, source_roots)
            imports.append({"module": module, "line": line, "resolution": result, "producer": index})
            if result not in {"producer", "stdlib", "c213"}:
                findings.append({"level": "unknown" if result == "unknown" else "error", "code": result,
                                 "step": row["index"], "module": module, "line": line, "producer": index})
        row["imports"] = imports
    return findings


def parser_input_path(repo, scratch, cwd, arg):
    path = (cwd / arg).resolve()
    if path.is_relative_to(scratch):
        return path, "$SCRATCH/" + path.relative_to(scratch).as_posix()
    if path.is_relative_to(repo):
        return path, "$REPO/" + path.relative_to(repo).as_posix()
    raise ValueError(f"Unexpected parser input outside the checkout or verifier scratch: {path}")


def roster_digest(inputs):
    return sha(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode())


def parser_roster(repo, scratch, cwd, args, *, deferred=()):
    if len(args) < 4 or not args[0].startswith("--root=") or args[1] != "--run":
        raise ValueError("Expected the verifier's statement cap command and input roster")

    def record(arg, *, allow_deferred=False):
        path, name = parser_input_path(repo, scratch, cwd, arg)
        if not path.is_file():
            if allow_deferred and name in deferred and not path.exists():
                return {"path": name, "sha256": None}
            raise ValueError(f"Missing parser input: {name}")
        return {"path": name, "sha256": sha(path.read_bytes())}

    inputs = [record(arg, allow_deferred=True) for arg in args[3:]]
    return {"cwd": normalize(cwd, repo, scratch), "argv": [normalize(a, repo, scratch) for a in args],
            "driver": record(args[2]), "inputs": inputs, "inputs_sha256": roster_digest(inputs)}


def deferred_parser_inputs(steps):
    return {"$SCRATCH/" + step["origin"].removeprefix("generated:") for step in steps
            if step.get("deferred_emitter") and step["origin"].startswith("generated:")}


def verify_parser_roster(planned, emitted, deferred):
    expected, actual = planned["inputs"], emitted["inputs"]
    if planned["inputs_sha256"] != roster_digest(expected):
        raise ValueError("Source plan parser roster digest does not match its ordered inputs")
    if len(expected) != len(actual):
        raise ValueError(f"Parser roster size changed: planned {len(expected)}, emitted {len(actual)}")
    for index, (pin, current) in enumerate(zip(expected, actual, strict=True), 1):
        if pin["path"] != current["path"]:
            raise ValueError(f"Parser input {index} changed: planned {pin['path']}, emitted {current['path']}")
        if pin["sha256"] is None:
            if pin["path"] not in deferred:
                raise ValueError(f"Parser input {index} has no planned digest or declared deferred emitter: {pin['path']}")
        elif pin["sha256"] != current["sha256"]:
            raise ValueError(f"Parser input {index} bytes changed: {pin['path']}")
    if any(planned[key] != emitted[key] for key in ("driver", "cwd", "argv")):
        raise ValueError("Statement cap driver or invocation changed since the source plan")


def review_parser(repo, scratch, path, lean, *args):
    receipt = path.with_name(PARSER_RECEIPT)
    if os.path.lexists(receipt):
        raise ValueError(f"Expected a fresh parser receipt: {receipt}")
    raw = path.read_bytes()
    try:
        plan = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Malformed no-Lean source plan: {path}") from error
    if plan["schema"] != SCHEMA or plan["lean_executed"] is not False or any(
        f["level"] == "error" for f in plan["findings"]
    ):
        raise ValueError("Parser review requires a passing no-Lean source plan")
    pins_path = path.with_name("active-pins.json")
    pin_bytes, pins = validate_pins(repo, pins_path, carrier_capture)
    if sha(pin_bytes) != plan["carrier_pins_sha256"]:
        raise ValueError("Exact Active pins do not match the source plan")
    cwd = Path.cwd()
    emitted = parser_roster(repo, scratch, cwd, args)
    verify_parser_roster(plan["parser_cap"], emitted, deferred_parser_inputs(plan["steps"]))
    result = subprocess.run([str(lean), *args], check=False)
    if result.returncode:
        return result.returncode if result.returncode > 0 else 128 - result.returncode
    if parser_roster(repo, scratch, cwd, args) != emitted:
        raise ValueError("Statement cap inputs changed during parsing")
    after, _ = validate_pins(repo, pins_path, carrier_capture)
    if path.read_bytes() != raw or after != pin_bytes:
        raise ValueError("Source plan or Active pins changed during parsing")
    payload = {"schema": PARSER_SCHEMA, "plan_sha256": sha(raw), "carrier_pins_sha256": sha(pin_bytes),
               "active_carriers": pins, **emitted}
    # Publish a complete receipt atomically, without replacing existing evidence.
    with tempfile.NamedTemporaryFile(dir=receipt.parent) as pending:
        pending.write((json.dumps(payload, indent=2) + "\n").encode())
        pending.flush()
        os.link(pending.name, receipt)
    print(f"Bound parser inputs: {len(emitted['inputs'])}; {emitted['inputs_sha256']}; {receipt}")
    return 0


def finish(repo, scratch, output, path):
    raw, pins = validate_pins(repo, path, carrier_capture)
    if raw != (output / "active-pins.json").read_bytes():
        raise ValueError("Active pin file changed during source emission")
    external, external_sha = c213_boundary(repo)
    steps, findings, special, source_roots = get_steps(repo, scratch, output)
    findings.extend(check_schedule(steps, source_roots, external))
    for row in steps:
        row["search"] = [normalize(root, repo, scratch) for root in row["search"]]
        if row["output_root"] is not None:
            row["output_root"] = normalize(row["output_root"], repo, scratch)
    log = scratch / "import-findings.jsonl"
    if log.exists():
        for line in log.read_text(encoding="utf-8").splitlines():
            try:
                finding = json.loads(line)
            except ValueError as error:
                raise ValueError("Malformed captured component-ID import diagnostic") from error
            if finding["carrier"]:
                carrier = Path(finding["carrier"]).relative_to(repo).as_posix()
                finding["carrier"] = carrier
                finding["carrier_sha256"] = pins.get(carrier)
            findings.append(finding)
    report = {"schema": SCHEMA, "lean_executed": False, "carrier_pins_sha256": sha(raw),
              "c213_source_receipt_sha256": external_sha, "steps": steps, "findings": findings,
              "parser_cap": special.get("parser-cap"), "exporter": special.get("exporter")}
    json_file(output / "plan.json", report)
    errors = sum(finding["level"] == "error" for finding in findings)
    print(f"Studio no-Lean source plan: {len(steps)} inputs, {errors} errors; {output / 'plan.json'}")
    for finding in findings:
        print(json.dumps(finding, sort_keys=True))
    return int(bool(errors))


def main():
    actions = {"begin": begin, "bootstrap": record_bootstrap, "policy": record_policy,
               "import-failures": record_import_failures, "finish": finish, "review-parser": review_parser}
    action, *args = sys.argv[1:]
    if action == "import-failures":
        call_args = (Path(args[0]), args[1], *map(Path, args[2:]))
    elif action == "review-parser":
        call_args = (*map(Path, args[:3]), *args[3:])
    else:
        call_args = tuple(map(Path, args))
    try:
        return actions[action](*call_args) or 0
    except (OSError, ValueError, ImportError, KeyError, TypeError) as error:
        print(f"Cannot emit Studio source plan: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

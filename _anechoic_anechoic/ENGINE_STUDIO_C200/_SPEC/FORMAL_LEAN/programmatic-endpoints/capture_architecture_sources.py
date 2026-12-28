"""Internal scratch ledger for the release verifier's checked Lean outputs."""

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

_CAPTURE = ".architecture-source-capture"
_BOOTSTRAP = ("DatabaseFailure", "anechoic_model_types")
_COMPONENT = re.compile(r"[A-Za-z_][A-Za-z_0-9']*")


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _regular(path):
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError(f"Expected a canonical checked Architecture file: {path}")
    return path


def _snapshot(source):
    stat = _regular(source).stat()
    return (stat.st_ino, stat.st_dev, stat.st_mtime_ns, stat.st_ctime_ns, source.read_bytes())


def _run(command):
    result = subprocess.run(command, check=False)
    if result.returncode:
        code = result.returncode
        raise SystemExit(code if code > 0 else 128 - code)


def _record(scratch, relative, source, before, bootstrap_row=None):
    if _snapshot(source) != before:
        raise ValueError(f"Architecture source changed during Lean compilation: {source}")
    raw = before[-1]
    source_digest = _digest(raw)
    olean_digest = _file_digest(_regular(scratch / relative))
    if bootstrap_row is not None and (
        source_digest != bootstrap_row.get("source_sha256")
        or olean_digest != bootstrap_row.get("olean_sha256")
    ):
        raise ValueError(f"Bootstrap report does not bind the checked source and output: {relative}")
    capture = scratch / _CAPTURE
    saved = capture / relative.with_suffix(".lean")
    saved.parent.mkdir(parents=True, exist_ok=True)
    with saved.open("xb") as stream:
        stream.write(raw)
    with (capture / "compile-order.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"output": relative.as_posix(), "source_sha256": source_digest,
                                 "olean_sha256": olean_digest}) + "\n")


def _compile(scratch, command):
    # Accept exactly the verifier's -o call shapes. Do not infer sources from
    # the filesystem or run Lean with changed arguments, cwd or search paths.
    _, *options, source_arg = command
    root = Path.cwd()
    if options and options[0].startswith("--root="):
        root = Path(os.path.abspath(options.pop(0).split("=", 1)[1]))
    if options[:1] == ["-DwarningAsError=true"]:
        options.pop(0)
    if len(options) != 2 or options[0] != "-o":
        raise ValueError("Unexpected checked Lean -o invocation")
    output = Path(options[1])
    output = output.parent.resolve(strict=True) / output.name
    relative = output.relative_to(scratch)
    if relative.suffix != ".olean" or not all(
        _COMPONENT.fullmatch(part) for part in relative.with_suffix("").parts
    ):
        raise ValueError(f"Expected an output path matching a Lean module: {output}")
    relative_source = relative.with_suffix(".lean")
    source = root.resolve(strict=True) / relative_source
    if Path(os.path.abspath(source_arg)) != root / relative_source:
        raise ValueError(f"Checked Lean source path does not match its output module: {source_arg}")
    if output.exists() or output.is_symlink():
        raise ValueError(f"Expected a fresh checked Lean output: {output}")
    before = _snapshot(source)
    _run(command)
    _record(scratch, relative, source, before)


def _bootstrap(scratch, command):
    # The coordinator admits both independent outputs at a barrier in GROUP
    # order. Use that admission order, not process duration or filesystem order.
    source_root = Path(command[command.index("--source-root") + 1]).resolve(strict=True)
    sources = [source_root / f"{name}.lean" for name in _BOOTSTRAP]
    before = [_snapshot(source) for source in sources]
    capture = scratch / _CAPTURE
    capture.mkdir()
    report = capture / "bootstrap.json"
    _run([*command, "--report", str(report)])
    try:
        payload = json.loads(report.read_bytes())
    except (OSError, ValueError) as error:
        raise ValueError("Malformed Stage 1 Lean bootstrap evidence") from error
    if not isinstance(payload, dict):
        raise ValueError("Unexpected Stage 1 Lean bootstrap evidence")
    rows = payload.get("records")
    if (payload.get("group") != list(_BOOTSTRAP) or payload.get("mode") != "parallel"
            or not isinstance(rows, list) or len(rows) != len(_BOOTSTRAP)
            or any(not isinstance(row, dict) or row.get("module") != name or row.get("exit_code") != 0
                   for name, row in zip(_BOOTSTRAP, rows, strict=True))):
        raise ValueError("Unexpected Stage 1 Lean bootstrap evidence")
    for name, row, source, prior in zip(_BOOTSTRAP, rows, sources, before, strict=True):
        _record(scratch, Path(f"{name}.olean"), source, prior, row)


def closure_sources(scratch, paths):
    """Select snapshots by resolved closure origin, retaining host admission order."""
    expected = {relative.as_posix(): origin for relative, origin in paths.items()
                if relative.suffix == ".olean" and origin == scratch / relative}
    capture = scratch / _CAPTURE
    ordered = []
    seen = set()
    with (capture / "compile-order.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except ValueError as error:
                raise ValueError("Malformed Architecture compile-order ledger") from error
            output = row["output"]
            if output not in expected:
                continue
            if output in seen or _file_digest(expected[output]) != row["olean_sha256"]:
                raise ValueError(f"Architecture closure output differs from checked compilation: {output}")
            seen.add(output)
            relative = Path(output).with_suffix(".lean")
            raw = _regular(capture / relative).read_bytes()
            if _digest(raw) != row["source_sha256"]:
                raise ValueError(f"Architecture source snapshot changed: {relative}")
            ordered.append((relative, raw, row["source_sha256"]))
    if missing := expected.keys() - seen:
        raise ValueError(f"Missing checked Architecture source for {', '.join(sorted(missing))}")
    return ordered


def main():
    action, directory, *command = sys.argv[1:]
    scratch = Path(directory).resolve(strict=True)
    {"compile": _compile, "bootstrap": _bootstrap}[action](scratch, command)


if __name__ == "__main__":
    main()

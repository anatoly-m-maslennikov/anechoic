"""Compare emitted Active EP23 vectors with the C211 atomic entry and its C209 calls."""

import json
import re
import sys
from hashlib import sha256
from pathlib import Path

from c211_generated import (
    HERE,
    Recorder,
    _Writer,
    c211,
    capture,
    normalize,
    request,
)

from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._types import (
    AtomicLoadReceipt,
    ProjectionBasis,
)

_CARRIER = (
    "SOURCE_LOADERS_C203/ANECHOIC_LOADER_C211/_SWE/"
    "AN-S-5352-SWE-DECLARED_PACKAGE--load-anechoic.md"
)
_CASE_IDS = ("initial", "incremental_move_malformed", "capture_reordered")
_COVERAGE = ["attempt", "generation", "model", "artifact", "coverage_ok"]


def _authority(plan):
    source = (
        HERE.parents[3] / "_anechoic_anechoic/ENGINE_STUDIO_C200" / _CARRIER
    )
    raw = source.read_bytes()
    header = raw.decode().split("\n---\n", 1)[0].splitlines()
    assert {
        "atom_id: AN-S-5352",
        "  component: C211",
        "  status: active",
        "  version: 5",
    }.issubset(header), "EP23 source is not Active AN-S-5352@5"
    assert plan["schema"] == "c211-atomic-load-cases/v1"
    assert plan["authority"] == {
        "component": "C211",
        "endpoint": "load_anechoic",
        "endpoint_id": "EP23",
        "path": _CARRIER,
        "atom_id": "AN-S-5352",
        "revision": "5",
        "sha256": sha256(raw).hexdigest(),
    }, "Atomic EP23 cases do not match the Active source"
    pins = plan.get("model"), plan.get("artifact")
    assert pins[0] != pins[1] and all(
        isinstance(pin, str) and re.fullmatch(r"[0-9a-f]{64}", pin)
        for pin in pins
    ), "Atomic EP23 requires distinct lowercase SHA-256 fixture pins"
    assert tuple(case["name"] for case in plan["cases"]) == _CASE_IDS


class _AtomicRecorder:
    def __init__(self, basis, expected):
        self.recorder = Recorder()
        self.calls = self.recorder.calls
        self.basis = basis
        self.expected = expected

    def write_sql(self, writer, invocation, tx, *args, **kwargs):
        reply: dict[str, object] = {
            **self.recorder.write_sql(writer, invocation, tx, *args, **kwargs)
        }
        if tx.endswith("/stage"):
            expected = self.expected
            assert tx == expected["transaction_id"]
            basis = self.basis
            coverage = {
                "column_names": _COVERAGE,
                "rows": [
                    [
                        basis.attempt,
                        basis.generation,
                        basis.model,
                        basis.artifact,
                        True,
                    ]
                ],
            }
            reply.update(
                invocation_id=invocation,
                results=[
                    coverage if i == expected["coverage_index"] else None
                    for i, _ in enumerate(expected["statements"])
                ],
            )
            outcome = reply["outcome"]
            assert isinstance(outcome, dict)
            outcome.update(settlement="committed", transaction_id=tx)
        return reply


def _execute(plan, case):
    req, captured = request(case["request"]), capture(case["capture"])
    identity = dict(
        **vars(req.scope),
        database=plan["database_id"],
        storage_id=plan["storage_id"],
    )
    writer = _Writer(
        **identity,
        original_component="C211",
        mode="RW",
        connection_id="writer",
    )
    context = dict(
        **identity,
        original_component="C211",
        target="fixture-db",
        operation="load_anechoic",
    )
    basis = ProjectionBasis(
        req.scope,
        writer.database,
        writer.storage_id,
        plan["server_instance"],
        req.attempt_id,
        req.generation,
        plan["model"],
        plan["artifact"],
    )
    adapter = _AtomicRecorder(basis, case["atomic_outcome"])

    def read(received):
        assert received == req
        adapter.calls.append(("capture",))
        return captured

    try:
        result = c211._load_anechoic_atomic(
            adapter,
            writer,
            c211.WatcherAdmission(
                req.scope, req.watcher_id, req.covered_paths
            ),
            req,
            read,
            statement_grant=c211.AdmissionContext(
                **context, authority_ref="statements"
            ),
            batch_grant=c211.BatchAdmissionContext(
                **context, authority_ref="batch"
            ),
            server_instance=basis.server_instance,
            projection_basis=basis,
            checked_projection=tuple(
                (step["sql"], tuple(step["params"]))
                for step in plan["projection"]
            ),
            startup_id=case["startup_id"],
        )
    except c211.LoadError as error:
        result = error
    return result, adapter.calls, basis


def _statements(steps):
    return normalize([(step["sql"], step["params"]) for step in steps])


def _check(plan, case):
    result, calls, basis = _execute(plan, case)
    expected = case["atomic_outcome"]
    start, capture_event, terminal = calls
    attempt = basis.attempt
    assert start[:3] == ("write", attempt + "/start", attempt + "/start")
    assert start[4] == terminal[4] == "load_anechoic"
    assert normalize(
        [(sql, list(params)) for sql, params in start[3]]
    ) == _statements([case["start"]])
    assert capture_event == ("capture",)
    assert [
        [e.transaction_id, e.commit_id] for e in result.confirmed_effects
    ] == case["effects"]
    assert all(e.connection_id == "writer" for e in result.confirmed_effects)
    actual = normalize([(sql, list(params)) for sql, params in terminal[3]])
    if expected["status"] == "ok":
        assert isinstance(result, AtomicLoadReceipt) and result.basis == basis
        assert list(result.format_issues) == expected["issues"]
        tx = expected["transaction_id"]
        assert terminal[:3] == ("batch", tx, tx)
        assert actual == _statements(expected["statements"])
    else:
        assert (
            isinstance(result, c211.LoadError)
            and result.code == expected["status"]
        )
        assert not result.is_unknown and not result.additional_errors
        assert terminal[:3] == (
            "write",
            attempt + "/failed",
            attempt + "/failed",
        )
        assert actual == _statements([case["fail"]])


def main():
    if sys.flags.optimize:
        sys.exit("Atomic EP23 parity requires assertions enabled")
    if len(sys.argv) != 2:
        sys.exit("Usage: c211_atomic_generated.py ACTIVE_ATOMIC_CASES.json")
    plan = json.loads(Path(sys.argv[1]).read_bytes())
    _authority(plan)
    for case in plan["cases"]:
        _check(plan, case)
        print(
            f"PASS Active EP23: {case['name']} (ordered C209 calls and exact settlement)"
        )


if __name__ == "__main__":
    main()

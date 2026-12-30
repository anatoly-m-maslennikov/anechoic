"""C211 EP23. The Runtime supplies the admitted watcher, capture and C209 writer."""

from dataclasses import replace

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    DatabaseCallError,
    DatabaseNotDispatched,
    DatabaseOutcomeUnknown,
)

from ._atomic_receipt import (
    confirm_atomic_load,
    issue_atomic_load,
    require_projection_basis,
)
from ._diagnostics import batch_event, issue_code
from ._staging import (
    FAIL_ATTEMPT,
    START_ATTEMPT,
    stage_transaction,
)
from ._types import (
    Capture,
    CapturedChange,
    CommitReceipt,
    IngestionIssue,
    LoadError,
    PipelineReply,
    Removed,
    RetainedCarrier,
    Scope,
    StagedAtom,
    StagingCommit,
)
from ._types import (
    Change as Change,
)
from ._types import (
    LoadRequest as LoadRequest,
)
from ._types import (
    WatcherAdmission as WatcherAdmission,
)


def _within_roots(roots, path):
    return any(
        path == root or path.startswith(root if root == "/" else root + "/")
        for root in roots
    )


def _admitted(scope, watcher, request, *, checkpointed=False):
    if (
        not request.attempt_id.strip()
        or not request.generation.strip()
        or request.previous_generation == request.generation
        or request.basis is not None
        or request.phase not in ("foreground", "continuous")
        or (request.reconcile and request.phase != "continuous")
        or (request.checkpoint_inventory and not checkpointed)
        or (
            request.phase == "continuous"
            and request.previous_generation is None
        )
        or (
            request.phase == "foreground"
            and request.previous_generation is not None
            and not checkpointed
        )
        or request.scope != scope
        or request.scope != watcher.scope
        or request.watcher_id != watcher.watcher_id
    ):
        return False
    exact = watcher.project_declaration
    if request.full_inventory:
        if request.covered_paths != watcher.coverage:
            return False
    elif not all(
        path == exact or _within_roots(watcher.roots, path)
        for path in request.covered_paths
    ):
        return False
    directories = tuple(
        path for path in request.covered_paths if path != exact
    )
    return all(
        change.kind in ("created", "changed", "removed", "renamed")
        and (change.to_path is not None) == (change.kind == "renamed")
        and all(
            (path == exact and exact in request.covered_paths)
            or _within_roots(directories, path)
            for path in change.paths
        )
        for change in request.changes
    )


def _carrier_matches(item, *, raw_markdown, may_reuse):
    change, carrier = item.change, item.carrier
    if change.kind == "removed":
        return isinstance(carrier, Removed) and carrier.filepath == change.path
    expected = change.to_path if change.kind == "renamed" else change.path
    if (
        expected is None
        or not isinstance(
            carrier, (StagedAtom, IngestionIssue, RetainedCarrier)
        )
        or carrier.filepath != expected
        or carrier.filename != expected.rsplit("/", 1)[-1]
    ):
        return False
    if isinstance(carrier, RetainedCarrier):
        return may_reuse
    if isinstance(carrier, IngestionIssue):
        return bool(carrier.code.strip() and carrier.message.strip())
    return not raw_markdown or isinstance(carrier.content, str)


def _capture_matches(request, captured):
    if (
        not isinstance(captured, Capture)
        or any(
            not isinstance(item, CapturedChange) for item in captured.changes
        )
        or (
            request.full_inventory
            and captured.enumerated_roots != request.covered_paths
        )
        or tuple(item.change for item in captured.changes) != request.changes
    ):
        return False
    may_reuse = (
        captured.raw_markdown
        and request.full_inventory
        and captured.checkpoint is not None
    )
    return all(
        _carrier_matches(
            item, raw_markdown=captured.raw_markdown, may_reuse=may_reuse
        )
        for item in captured.changes
    )


def _writer_admitted(writer, statement_grant, batch_grant, scope):
    if (
        type(statement_grant) is not AdmissionContext
        or type(batch_grant) is not BatchAdmissionContext
    ):
        return False
    return (
        writer.mode == "RW"
        and Scope(writer.project, writer.runtime, writer.instance_id) == scope
        and writer.original_component == "C211"
        and statement_grant.operation
        == batch_grant.operation
        == "load_anechoic"
        and statement_grant.authority_ref != batch_grant.authority_ref
        and all(
            getattr(writer, key) == getattr(grant, key)
            for grant in (statement_grant, batch_grant)
            for key in (
                "project",
                "runtime",
                "instance_id",
                "database",
                "storage_id",
                "original_component",
            )
        )
        and statement_grant.target == batch_grant.target
    )


def _write_reply(operation):
    try:
        return operation()
    except DatabaseOutcomeUnknown as err:
        raise LoadError("commit_outcome_unknown", cause=err) from err
    except DatabaseNotDispatched as err:
        raise LoadError("server_unavailable", cause=err) from err
    except DatabaseCallError as err:
        code = (
            "required_request_refused"
            if err.code == "invalid_input"
            else err.code
        )
        raise LoadError(code, cause=err) from err
    except ValueError as err:
        raise LoadError("wrong_database_request", cause=err) from err


def _commit(transaction_id, operation):
    outcome = _write_reply(operation)["outcome"]
    return CommitReceipt(
        outcome["connection_id"], transaction_id, outcome["commit_id"]
    )


def _capture_exact(watcher, request, capture):
    from ._file_capture import CaptureSuperseded, FileCapture

    if capture is None:
        capture = FileCapture(watcher)
    try:
        captured = capture(request)
    except CaptureSuperseded as err:
        raise LoadError("capture_superseded", cause=err) from err
    except OSError as err:
        raise LoadError("read_source", cause=err) from err
    if not _capture_matches(request, captured):
        raise LoadError("invalid_capture")
    for change in captured.changes:
        if isinstance(carrier := change.carrier, IngestionIssue):
            batch_event(
                request,
                "path_issue",
                error=True,
                path=carrier.filepath,
                code=issue_code(carrier.code),
                disposition="observed",
            )
    return captured


def _attempt_write(adapter, writer, statement_grant, request, suffix, sql):
    transaction = f"{request.attempt_id}/{suffix}"
    return _commit(
        transaction,
        lambda: adapter.write_sql(
            writer,
            transaction,
            transaction,
            sql,
            [request.attempt_id],
            context=statement_grant,
        ),
    )


class _AtomicStageNotDispatched(LoadError):
    """The atomic stage was not sent after this attempt's confirmed start."""

    def __init__(self, cause: DatabaseNotDispatched, started: CommitReceipt):
        super().__init__(
            "server_unavailable", cause=cause, confirmed_effects=(started,)
        )


def _atomic_failure(started, error, fail_attempt):
    confirmed = (started, *error.confirmed_effects)
    additional = error.additional_errors
    if (
        fail_attempt is not None
        and not error.is_unknown
        and not error.confirmed_effects
    ):
        try:
            confirmed += (fail_attempt(),)
        except LoadError as marker_error:
            additional += (marker_error,)
    return LoadError(
        error.code,
        cause=error.cause,
        confirmed_effects=confirmed,
        additional_errors=additional,
    )


def _load_anechoic_atomic(
    adapter,
    writer,
    watcher,
    request,
    capture=None,
    *,
    statement_grant,
    batch_grant,
    server_instance,
    projection_basis,
    checked_projection,
    startup_id: str | None = None,
):
    """Run the reviewed atomic load with its exact pre-bound C217 program."""
    if not _admitted(watcher.scope, watcher, request) or not _writer_admitted(
        writer,
        statement_grant,
        batch_grant,
        request.scope,
    ):
        raise LoadError("invalid_input")
    require_projection_basis(
        request,
        writer,
        server_instance,
        projection_basis,
        checked_projection,
        startup_id=startup_id,
    )
    started = _attempt_write(
        adapter, writer, statement_grant, request, "start", START_ATTEMPT
    )

    def fail_attempt():
        return _attempt_write(
            adapter, writer, statement_grant, request, "failed", FAIL_ATTEMPT
        )

    try:
        captured = _capture_exact(watcher, request, capture)
    except LoadError as error:
        raise _atomic_failure(started, error, fail_attempt) from error
    if captured.raw_markdown:
        error = LoadError("invalid_capture")
        raise _atomic_failure(started, error, fail_attempt)
    try:
        issued = issue_atomic_load(
            request,
            captured.changes,
            writer,
            server_instance,
            projection_basis,
            checked_projection,
            startup_id=startup_id,
            checkpoint=captured.checkpoint,
        )
    except LoadError as error:
        raise _atomic_failure(started, error, None) from error
    except (ValueError, TypeError) as error:
        raise _atomic_failure(
            started, LoadError("invalid_capture", cause=error), fail_attempt
        ) from error
    try:
        reply = _write_reply(
            lambda: adapter.write_sql(
                writer,
                issued.transaction_id,
                issued.transaction_id,
                statements=issued.statements,
                batch_context=batch_grant,
            )
        )
        committed = confirm_atomic_load(issued, reply)
    except LoadError as error:
        if isinstance(error.cause, DatabaseNotDispatched):
            raise _AtomicStageNotDispatched(error.cause, started) from error
        marker = fail_attempt if error.code == "transaction_aborted" else None
        raise _atomic_failure(started, error, marker) from error
    return replace(
        committed, confirmed_effects=(started, *committed.confirmed_effects)
    )


def _load_anechoic(
    adapter,
    writer,
    watcher,
    request,
    capture=None,
    *,
    statement_grant,
    batch_grant,
):
    """Exception-based internal implementation of one admitted watcher batch."""
    from ._file_capture import FileCapture

    checkpointed = (
        isinstance(capture, FileCapture) and capture.checkpoint is not None
    )
    if not _admitted(
        watcher.scope, watcher, request, checkpointed=checkpointed
    ) or not _writer_admitted(
        writer, statement_grant, batch_grant, request.scope
    ):
        raise LoadError("invalid_input")
    if capture is None:
        capture = FileCapture(watcher)

    initial = (
        _capture_exact(watcher, request, capture) if checkpointed else None
    )
    started = _attempt_write(
        adapter, writer, statement_grant, request, "start", START_ATTEMPT
    )
    try:
        captured = (
            initial
            if initial is not None
            else _capture_exact(watcher, request, capture)
        )
        if checkpointed and not capture.is_current():
            raise LoadError("capture_superseded")
        transaction = f"{request.attempt_id}/stage"
        try:
            statements = stage_transaction(
                request,
                captured.changes,
                checkpoint=captured.checkpoint,
                raw_markdown=captured.raw_markdown,
            )
        except (ValueError, TypeError) as err:
            raise LoadError("invalid_capture", cause=err) from err
        staged = _commit(
            transaction,
            lambda: adapter.write_sql(
                writer,
                transaction,
                transaction,
                statements=statements,
                batch_context=batch_grant,
            ),
        )
    except LoadError as err:
        confirmed = (started,)
        additional = ()
        if not err.is_unknown:
            try:
                confirmed += (
                    _attempt_write(
                        adapter,
                        writer,
                        statement_grant,
                        request,
                        "failed",
                        FAIL_ATTEMPT,
                    ),
                )
            except LoadError as marker_error:
                additional = (marker_error,)
        raise LoadError(
            err.code,
            cause=err.cause,
            confirmed_effects=confirmed,
            additional_errors=additional,
        ) from err
    issues = {
        item.carrier.filepath: item.carrier.code
        for item in captured.changes
        if isinstance(item.carrier, IngestionIssue)
    }
    for path, code in issues.items():
        batch_event(
            request,
            "path_issue",
            error=True,
            path=path,
            code=issue_code(code),
            disposition="committed",
            generation=request.generation,
            commit=staged.commit_id,
        )
    return StagingCommit(request, staged, tuple(issues), (started, staged))


def load_anechoic(
    adapter,
    writer,
    watcher,
    request,
    capture=None,
    *,
    statement_grant,
    batch_grant,
    trace="",
) -> PipelineReply:
    """Return the EP23 pipeline observation, including typed failures and confirmed effects.

    Only domain LoadError is converted; unexpected Python defects must remain visible.
    """
    try:
        committed = _load_anechoic(
            adapter,
            writer,
            watcher,
            request,
            capture,
            statement_grant=statement_grant,
            batch_grant=batch_grant,
        )
    except LoadError as error:
        if error.code != "invalid_input":
            error.trace = error.trace if error.trace is not None else trace
        for additional in error.additional_errors:
            additional.trace = (
                additional.trace if additional.trace is not None else trace
            )
        return PipelineReply(
            error=error, confirmed_effects=error.confirmed_effects
        )
    return PipelineReply(
        result=committed, confirmed_effects=committed.confirmed_effects
    )

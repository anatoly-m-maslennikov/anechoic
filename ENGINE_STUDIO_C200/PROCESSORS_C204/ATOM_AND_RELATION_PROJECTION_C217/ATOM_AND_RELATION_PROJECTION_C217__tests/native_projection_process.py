"""C211 retained rows to C217 publication through the real C202 process."""

import argparse
from dataclasses import replace
from functools import partial
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from bootstrap_validation_process import INERT, populate

from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.test_support.project_staging_runtime__shared import (
    ProjectStagingRuntime,
)
from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.test_support.staging_binding.staging_binding__shared import (
    ProjectStagingBinding,
)
from ENGINE_STUDIO_C200.LIBRARIES.schema_setup.declarations import (
    owner_catalog,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217 import (
    publish_atoms_and_relations__shared as endpoint,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._compiler import (
    compile_publication,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._snapshot import (
    read_snapshot,
    verify_staging_evidence,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217.ATOM_AND_RELATION_PROJECTION_C217__tests.native_projection_fixture import (
    SPEC,
    native_projection_project,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217.publish_atoms_and_relations__shared import (
    ImageBasis,
    IssuedStageWriter,
    ProjectionBinding,
    ProjectionJob,
    StagingSelection,
    WireProjectionBinding,
    _compile_args,
    _guarded_publication_statements,
    publish_atoms_and_relations,
    publish_atoms_and_relations_from_evidence,
    verify_retained_projection_layout,
)
from LAYER_4_ENGINE_STUDIO_C14.FEATURE_PROGRAMMATIC.test_support.native_commit_relay__pub import (
    drop_relay,
)
from LAYER_4_ENGINE_STUDIO_C14.FEATURE_PROGRAMMATIC.test_support.native_source_watcher__pub import (
    ObservedWatcher,
    await_batch,
)


def stage(root, scope, grants, adapter):
    project = root / "project"
    atoms = project / "_anechoic"
    atoms.mkdir(parents=True)
    populate(atoms)
    rw = adapter(grants.writer)
    binding = ProjectStagingBinding(
        project,
        atoms,
        scope,
        rw,
        rw.open_write("loader"),
        grants.statement,
        grants.batch,
    )
    return (
        ProjectStagingRuntime(binding, _watcher_factory=ObservedWatcher),
        binding,
        atoms,
    )


def projection_binding(
    database, admitted_stage, grants, adapter, endpoint=None
):
    staging, confirmed = admitted_stage
    ro = adapter(grants.projection_ro)
    rw = adapter(grants.projection_rw, endpoint)
    reader, writer = (
        ro.open_read("projection-reader"),
        rw.open_write("projection-writer"),
    )
    return ProjectionBinding(
        database,
        staging.adapter,
        staging.writer,
        confirmed,
        ro,
        reader,
        rw,
        writer,
        grants.projection_read,
        grants.projection_batch,
        "C1",
    )


def wire_binding(database, grants, adapter, endpoint=None):
    ro = adapter(grants.projection_ro)
    rw = adapter(grants.projection_rw, endpoint)
    return WireProjectionBinding(
        database,
        ro,
        ro.open_read("wire-reader"),
        rw,
        rw.open_write("wire-writer"),
        grants.projection_read,
        grants.projection_batch,
        "C1",
    )


def wire_evidence(database, staging, staged):
    request = staged.request
    return StagingSelection(
        request.scope.project,
        request.scope.runtime,
        request.scope.instance_id,
        request.attempt_id,
        request.generation,
    ), {
        "issued_writer": IssuedStageWriter(
            staging.writer.connection_id,
            database,
            staging.writer.storage_id,
            staging.adapter._server_instance,
        ),
        "database_commit": dict(vars(staged.database_commit)),
        "confirmed_effects": tuple(
            dict(vars(effect)) for effect in staged.confirmed_effects
        ),
    }


def read(binding, sql, parameters=()):
    reply = binding.reader_adapter.read_sql(
        binding.reader,
        f"verify-{uuid4().hex}",
        sql,
        parameters,
        context=binding.read_context,
    )
    return reply["data"]["rows"]


def read_publication(binding):
    atoms = read(
        binding,
        'SELECT "Header.Identity.ID", "Content.Formal Declaration", '
        '"Content.Decision" FROM atom_processor.mrt_atoms ORDER BY 1',
    )
    assert len(atoms) == 2 and [r[0] for r in atoms] == [
        "AN-S-100",
        "AN-S-101",
    ], atoms
    assert atoms[0][2] == "Use the resolver" and INERT in atoms[1][1], atoms
    links = read(
        binding,
        "SELECT source,source_version,relation,target FROM atom_processor.int_parsed_atom_relations ORDER BY 1",
    )
    assert links == [
        ["AN-S-100", 1, "IS_CONTAINED_BY", "C1"],
        ["AN-S-101", 1, "IS_CONTAINED_BY", "C1"],
    ], links
    issues = read(
        binding,
        "SELECT code,message FROM atom_processor.ops_parse_atom_issues ORDER BY path",
    )
    assert len(issues) == 4 and all(
        item[0] == "instance_invalid" for item in issues
    ), issues
    assert ["instance_invalid", "Extra: Undeclared section"] in issues, issues
    hashes = read(
        binding,
        "SELECT id,section,length(hash) FROM atom_processor.mrt_current_hashes",
    )
    assert hashes == [["AN-S-101", "formal_claim", 64]], hashes


def preflight_controls(binding, job, staged, image):
    forged = replace(
        staged.database_commit, commit_id="different-nonempty-commit"
    )
    cases = (
        (replace(job, model_basis="foreign"), staged, "verified image"),
        (
            job,
            replace(
                staged,
                database_commit=replace(
                    staged.database_commit, connection_id="foreign"
                ),
            ),
            "foreground C211 receipt",
        ),
        (
            job,
            replace(
                staged,
                database_commit=forged,
                confirmed_effects=(staged.confirmed_effects[0], forged),
            ),
            "owner-held foreground C211 receipt",
        ),
    )
    for rejected_job, rejected_stage, diagnostic in cases:
        result = publish_atoms_and_relations(
            binding, rejected_job, rejected_stage, image
        )
        assert (
            result.result is None
            and not result.is_unknown
            and result.error is not None
        ), result
        assert diagnostic in result.error, result
    assert read(
        binding,
        "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'atom_processor' "
        "AND table_name IN ('mrt_atoms', 'mrt_current_hashes')",
    ) == [[0]]


def receiver_controls(binding, selection, image, writer_id, commit, effects):
    """Check retained rows and staging evidence separately.

    Exact DB rows cannot validate the writer, settlement or commit ID.
    """
    receive = partial(
        read_snapshot,
        binding.reader_adapter,
        binding.reader,
        binding.read_context,
    )
    verified = image.verify()
    retained = receive("receiver/exact", selection, verified)
    newer = receive(
        "receiver/newer",
        replace(selection, attempt_id="later", generation="g2"),
        verified,
    )
    assert any("Use the resolver" in str(row) for row in retained.candidates)
    assert not any(
        "Newer, not selected" in str(row) for row in retained.candidates
    )
    assert any("Newer, not selected" in str(row) for row in newer.candidates)

    for label, wrong, diagnostic in (
        ("attempt", replace(selection, attempt_id="later"), "not retained"),
        ("generation", replace(selection, generation="g2"), "not retained"),
        (
            "scope",
            replace(selection, instance_id="foreign"),
            "scoped C217 reader",
        ),
    ):
        try:
            receive(f"receiver/wrong-{label}", wrong, verified)
        except ValueError as error:
            assert diagnostic in str(error), error
        else:
            raise AssertionError(f"Receiver accepted a wrong {label}")

    def verify(writer, receipt, confirmed):
        verify_staging_evidence(
            selection.attempt_id,
            issued_writer_id=writer,
            database_commit=receipt,
            confirmed_effects=confirmed,
        )

    verify(writer_id, commit, effects)
    for writer, receipt, confirmed in (
        ("foreign", commit, effects),
        (writer_id, {**commit, "commit_id": "wrong-nonempty"}, effects),
        (writer_id, commit, ()),
    ):
        try:
            verify(writer, receipt, confirmed)
        except ValueError as error:
            assert "exact foreground C211 receipt" in str(error), error
        else:
            raise AssertionError(
                "Receiver accepted uncorrelated staging evidence"
            )


def wire_refusals(binding, job, selection, image, evidence):
    pin, commit, effects = (
        evidence["issued_writer"],
        evidence["database_commit"],
        evidence["confirmed_effects"],
    )
    cases = (
        (
            selection,
            {"issued_writer": replace(pin, connection_id="foreign")},
            "foreground C211 receipt",
        ),
        (
            selection,
            {"issued_writer": replace(pin, storage_id="foreign")},
            "independently admitted database",
        ),
        (
            selection,
            {
                "issued_writer": replace(
                    pin, connection_id=binding.writer.connection_id
                )
            },
            "distinct",
        ),
        (
            selection,
            {"database_commit": {**commit, "commit_id": "different-nonempty"}},
            "foreground C211 receipt",
        ),
        (selection, {"confirmed_effects": ()}, "foreground C211 receipt"),
        (
            selection,
            {"confirmed_effects": tuple(reversed(effects))},
            "foreground C211 receipt",
        ),
        (
            replace(selection, attempt_id="later"),
            {},
            "foreground C211 receipt",
        ),
        (
            replace(selection, instance_id="foreign"),
            {},
            "same scoped database",
        ),
        (replace(selection, generation="g2"), {}, "not retained"),
    )
    for selector, changes, diagnostic in cases:
        reply = publish_atoms_and_relations_from_evidence(
            binding, job, selector, image, **{**evidence, **changes}
        )
        assert not reply.is_unknown and reply.result is None, reply
        assert reply.error is not None and diagnostic in reply.error, reply
    assert read(
        binding,
        "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'atom_processor' "
        "AND table_name IN ('mrt_atoms', 'mrt_current_hashes')",
    ) == [[0]]


def check_publish(binary, image):
    with native_projection_project(binary, image.model) as (
        root,
        scope,
        _,
        grants,
        adapter,
    ):
        owner, staging, atoms = stage(root, scope, grants, adapter)
        try:
            staged = owner.start("initial", "g1").result
            assert staged is not None
            binding = projection_binding(
                root / "project.duckdb", (staging, staged), grants, adapter
            )
            path = atoms / "decision.md"
            path.write_text(
                path.read_text().replace(
                    "Use the resolver", "Newer, not selected"
                )
            )
            assert await_batch(owner, "later", "g2").result is not None
            job = ProjectionJob(
                "first", "fixture", "image-1", image.verify().basis
            )
            receiver_controls(
                binding,
                StagingSelection(
                    scope.project,
                    scope.runtime,
                    scope.instance_id,
                    "initial",
                    "g1",
                ),
                image,
                staging.writer.connection_id,
                vars(staged.database_commit),
                tuple(vars(effect) for effect in staged.confirmed_effects),
            )
            preflight_controls(binding, job, staged, image)
            database = root / "project.duckdb"
            wire = wire_binding(database, grants, adapter)
            selection, evidence = wire_evidence(database, staging, staged)
            wire_refusals(wire, job, selection, image, evidence)
            published = publish_atoms_and_relations_from_evidence(
                wire,
                job,
                selection,
                image,
                **evidence,
            )
            assert published.result is not None, published
            assert published.result.selection == selection
            assert (
                vars(published.result.staging_commit)
                == evidence["database_commit"]
            )
            assert (
                published.result.database_commit.transaction_id
                == "first/projection"
            )
            assert (
                published.result.database_commit.connection_id
                == wire.writer.connection_id
            )
            read_publication(wire)
            catalog = owner_catalog(SPEC.parent, "C217")
            read_catalog = partial(
                binding.reader_adapter.read_sql,
                binding.reader,
                context=binding.read_context,
            )
            layout = verify_retained_projection_layout(
                read_catalog,
                "published",
                image,
                catalog,
                catalog.basis,
                project_config=False,
            )
            assert layout == published.result.layout
            check_reconcile_plan(binding, job, staged, image, layout)

            reconcile = replace(job, job_id="retained-initial")
            refused = publish_atoms_and_relations_from_evidence(
                wire,
                reconcile,
                selection,
                image,
                **evidence,
            )
            assert refused.result is None and not refused.is_unknown, refused
            assert (
                refused.error and "verified retained layout" in refused.error
            ), refused
            refused = publish_atoms_and_relations_from_evidence(
                wire,
                reconcile,
                selection,
                image,
                **evidence,
                retained_layout=replace(layout, view_sql="different layout"),
            )
            assert refused.result is None and not refused.is_unknown, refused
            assert refused.error and "layout differs" in refused.error, refused
            result = publish_atoms_and_relations_from_evidence(
                wire,
                reconcile,
                selection,
                image,
                **evidence,
                retained_layout=layout,
            )
            assert result.result is not None, result
            assert result.result.layout == layout
            assert result.result.generation == "retained-initial/atoms"
            assert (
                result.result.database_commit.transaction_id
                == "retained-initial/projection"
            )
            read_publication(wire)
        finally:
            owner.stop()


def check_reconcile_plan(binding, job, staged, image, layout):
    """Reuse the verified definition and native guard in a plan-only check.

    No C217 predecessor receipt is required and no write is dispatched.
    """
    job = replace(job, job_id="reconcile-plan")
    request = staged.request
    snapshot = read_snapshot(
        binding.reader_adapter,
        binding.reader,
        binding.read_context,
        f"{job.job_id}/basis",
        StagingSelection(
            request.scope.project,
            request.scope.runtime,
            request.scope.instance_id,
            request.attempt_id,
            request.generation,
        ),
        image.verify(),
    )
    plan = compile_publication(
        image,
        _compile_args(
            binding,
            job,
            staged,
            snapshot,
            layout=layout,
            changed_basis=False,
        ),
    )
    statements = _guarded_publication_statements(plan, layout)
    assert statements[0][1] == [layout.table_sql, layout.view_sql]
    sql = [statement for statement, _ in statements]
    assert "DELETE FROM atom_processor.mrt_atoms;" in sql
    assert not any(
        statement.startswith(
            (
                "CREATE TABLE atom_processor.",
                "CREATE VIEW atom_processor.",
                "DROP TABLE atom_processor.",
                "DROP VIEW atom_processor.",
            )
        )
        for statement in sql
    )


def check_changed_snapshot_rolls_back(binary, image):
    with native_projection_project(binary, image.model) as (
        root,
        scope,
        _,
        grants,
        adapter,
    ):
        owner, staging, _ = stage(root, scope, grants, adapter)
        try:
            staged = owner.start("initial", "g1").result
            assert staged is not None
            database = root / "project.duckdb"
            binding = wire_binding(database, grants, adapter)
            selection, evidence = wire_evidence(database, staging, staged)
            job = ProjectionJob(
                "changed", "fixture", "image-1", image.verify().basis
            )

            def compile_and_change(image, arguments):
                """Leave the selected attempt retained and committed after drift.

                Only the C217 transaction's exact row guard detects the change.
                """
                plan = compile_publication(image, arguments)
                staging.adapter.write_sql(
                    staging.writer,
                    "test-drift",
                    "test-drift",
                    statements=[
                        (
                            "UPDATE anechoic_loader.stg_atoms SET filename = 'drift.md'",
                            [],
                        )
                    ],
                    batch_context=grants.batch,
                )
                return plan

            with patch.object(
                endpoint, "compile_publication", side_effect=compile_and_change
            ):
                reply = publish_atoms_and_relations_from_evidence(
                    binding,
                    job,
                    selection,
                    image,
                    **evidence,
                )
            assert reply.result is None and not reply.is_unknown, reply
            assert reply.failed_statement is not None, reply
            assert read(
                binding, "SELECT count(*) FROM atom_processor.int_parsed_atoms"
            ) == [[0]]
            assert read(
                binding,
                "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'atom_processor' "
                "AND table_name IN ('mrt_atoms', 'mrt_current_hashes')",
            ) == [[0]]
        finally:
            owner.stop()


def check_lost_reply(binary, image):
    with native_projection_project(binary, image.model) as (
        root,
        scope,
        sock,
        grants,
        adapter,
    ):
        owner, staging, _ = stage(root, scope, grants, adapter)
        try:
            staged = owner.start("initial", "g1").result
            assert staged is not None
            with drop_relay(
                root / "relay.sock", sock, "uncertain/projection"
            ) as relay:
                database = root / "project.duckdb"
                binding = wire_binding(
                    database, grants, adapter, root / "relay.sock"
                )
                selection, evidence = wire_evidence(database, staging, staged)
                job = ProjectionJob(
                    "uncertain", "fixture", "image-1", image.verify().basis
                )
                reply = publish_atoms_and_relations_from_evidence(
                    binding,
                    job,
                    selection,
                    image,
                    **evidence,
                )
                assert reply.is_unknown and reply.result is None, reply
                assert (
                    relay.settled
                    and relay.forwards == 1
                    and not relay.failures
                )
                read_publication(binding)
        finally:
            owner.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in (
        "binary",
        "model",
        "package",
        "lean",
        "formal_package",
        "rule_package",
    ):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    if (Path(__file__).resolve().parents[4] / ".git").exists():
        parser.error("Run only from an isolated Git archive")
    image = ImageBasis(
        *(
            getattr(args, field).resolve(strict=True)
            for field in (
                "model",
                "package",
                "lean",
                "formal_package",
                "rule_package",
            )
        )
    )
    for test in (
        check_publish,
        check_changed_snapshot_rolls_back,
        check_lost_reply,
    ):
        test(args.binary.resolve(strict=True), image)
        print(f"PASS {test.__name__}", flush=True)


if __name__ == "__main__":
    main()

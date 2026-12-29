"""Assert release Atom effects through the launched Studio MCP boundary."""

from contextlib import nullcontext
from functools import partial
from itertools import count
from pathlib import Path
from uuid import uuid4

import yaml

from .orbstack_mcp_smoke import CREATE, STATUS, rpc_result

DISPOSABLE_OWNER = Path("_anechoic_anechoic/LAYER_4_ENGINE_STUDIO_C14")


def source_file(root, result):
    source = result["source"]
    relative = Path(source["path"])
    if relative.is_absolute():
        raise RuntimeError("Expected a Project-relative Atom source")
    path = root / relative
    if (
        path.resolve(strict=True) != path
        or path.parent != root / DISPOSABLE_OWNER / "01_draft"
        or not path.is_file()
    ):
        raise RuntimeError(
            "Atom source is outside the exact disposable Draft directory"
        )
    return source, path


def carrier(path):
    raw = path.read_bytes()
    first, header, body = raw.decode("utf-8").split("---\n", 2)
    if first:
        raise RuntimeError("Expected an Atom front matter block")
    return raw, yaml.safe_load(header), body


def draft(root, result, marker, *, version, live_files=None, component=None):
    if live_files is None:
        source, path = source_file(root, result)
    else:
        source = result["source"]
        path = live_files.expected_path(source["atom_id"], version, "draft")
        if source["path"] != str(path.relative_to(root)):
            raise RuntimeError(
                "Draft reply did not name the exact canary carrier"
            )
    raw, header, body = carrier(path)
    atom_id = source["atom_id"]
    if (source["status"], source["version"], source["ref_id"]) != (
        "draft",
        version,
        f"{atom_id}@{version}-draft",
    ):
        raise RuntimeError("Unexpected Draft identity in owner reply")
    if (
        header["atom_id"],
        header["state"]["status"],
        header["state"]["version"],
    ) != (atom_id, "draft", version):
        raise RuntimeError("Retained Atom file does not match the Draft reply")
    if marker not in body:
        raise RuntimeError("New Draft does not contain the requested content")
    if header["container"] != {"component": component}:
        raise RuntimeError("Draft file is not in the selected Component")
    if live_files is not None:
        live_files.confirm(atom_id, path, raw)
    return source, path


def _effect_context(live_files, operation):
    return (
        live_files.effect(operation)
        if live_files is not None
        else nullcontext()
    )


def _call(
    request,
    sequence,
    stage1_cases,
    name,
    arguments,
):
    if stage1_cases is not None:
        case = stage1_cases.next_case()
        if case is None or case["endpoint_binding"]["public_tool"] != name:
            raise RuntimeError(
                "Generated Stage 1 route does not match its lifecycle oracle"
            )
        stage1_cases.dispatch(case, arguments)
    result = rpc_result(
        request(
            "tools/call",
            number=next(sequence),
            params={"name": name, "arguments": arguments},
        ),
        name,
    )
    payload = result.get("structuredContent")
    if result.get("isError", False) or not isinstance(payload, dict):
        raise RuntimeError(f"{name} did not settle successfully")
    return payload


def _change_status(
    root,
    call,
    effect,
    atom_id,
    old_path,
    marker,
    *,
    component,
    live_files,
):
    with effect("status"):
        ready = call(
            STATUS,
            {"atom_id": atom_id, "version": 1, "target_status": "ready"},
        )
        if (
            ready != {"ref_id": f"{atom_id}@1"}
            or old_path.exists()
            or old_path.is_symlink()
        ):
            raise RuntimeError(
                "Status change did not settle the expected move"
            )
        if live_files is None:
            (ready_path,) = (root / DISPOSABLE_OWNER / "02_ready").glob(
                f"{atom_id}-*.md"
            )
            if ready_path.resolve(strict=True) != ready_path:
                raise RuntimeError(
                    "Status change did not write the exact disposable carrier"
                )
        else:
            ready_path = live_files.expected_path(atom_id, 1, "ready")
        ready_bytes, ready_header, ready_body = carrier(ready_path)
        if (
            ready_header["atom_id"],
            ready_header["state"]["status"],
            ready_header["state"]["version"],
        ) != (atom_id, "ready", 1):
            raise RuntimeError("Moved carrier does not match the Ready reply")
        if marker not in ready_body:
            raise RuntimeError("Status change lost the authored content")
        if ready_header["container"] != {"component": component}:
            raise RuntimeError("Ready file is not in the selected Component")
        if live_files is not None:
            live_files.confirm(atom_id, ready_path, ready_bytes)
    return ready, ready_path, ready_bytes


def _revise_atom(
    root,
    call,
    effect,
    atom_id,
    ready,
    ready_path,
    ready_bytes,
    marker,
    *,
    component,
    live_files,
):
    with effect("revise"):
        revised, revised_path = draft(
            root,
            call(
                CREATE,
                {"atom_id": ready["ref_id"]},
            ),
            marker,
            version=2,
            live_files=live_files,
            component=component,
        )
        if (
            revised["atom_id"] != atom_id
            or revised_path == ready_path
            or ready_path.read_bytes() != ready_bytes
        ):
            raise RuntimeError(
                "Revision did not preserve the exact source and Atom ID"
            )
    return revised_path


def _copy_atom(
    root,
    call,
    effect,
    atom_id,
    ready,
    ready_path,
    ready_bytes,
    revised_path,
    marker,
    *,
    component,
    live_files,
):
    with effect("copy"):
        revised_bytes = revised_path.read_bytes()
        copied, copied_path = draft(
            root,
            call(
                CREATE,
                {"atom_id": ready["ref_id"], "copy": True},
            ),
            marker,
            version=1,
            live_files=live_files,
            component=component,
        )
        if (
            copied["atom_id"] == atom_id
            or copied_path in (ready_path, revised_path)
            or ready_path.read_bytes() != ready_bytes
            or revised_path.read_bytes() != revised_bytes
        ):
            raise RuntimeError(
                "Copy did not preserve its source and allocate a distinct Atom ID"
            )
    return copied


def _lifecycle_variants(stage1_cases):
    """Use the generated trace, or run receipt-free standalone diagnostics."""
    if stage1_cases is None:
        yield from (
            "authoring.create",
            "status.change",
            "authoring.derived_revision",
            "authoring.derived_copy",
        )
        return
    while (case := stage1_cases.next_case()) is not None:
        yield case["input_variant"]


def _run_lifecycle_effects(
    root, call, effect, marker, *, component, live_files, stage1_cases
):
    state = {}
    for variant in _lifecycle_variants(stage1_cases):
        if variant == "authoring.create":
            with effect("create"):
                created, old_path = draft(
                    root,
                    call(
                        CREATE,
                        {
                            "header": {
                                "atom_family": "SPEC",
                                "container": {"component": component},
                                "tier": 1,
                                "context": {
                                    "template": "decision",
                                    "viewpoint": "SPEC",
                                },
                            },
                            "summary": marker,
                            "content": f"## Decision\n\n{marker}\n\n## Details\n\nTemporary release probe.\n",
                        },
                    ),
                    marker,
                    version=1,
                    live_files=live_files,
                    component=component,
                )
            state.update(atom_id=created["atom_id"], old_path=old_path)
        elif variant == "status.change":
            state["ready"], state["ready_path"], state["ready_bytes"] = (
                _change_status(
                    root,
                    call,
                    effect,
                    state["atom_id"],
                    state["old_path"],
                    marker,
                    component=component,
                    live_files=live_files,
                )
            )
        elif variant == "authoring.derived_revision":
            state["revised_path"] = _revise_atom(
                root,
                call,
                effect,
                state["atom_id"],
                state["ready"],
                state["ready_path"],
                state["ready_bytes"],
                marker,
                component=component,
                live_files=live_files,
            )
        elif variant == "authoring.derived_copy":
            state["copied"] = _copy_atom(
                root,
                call,
                effect,
                state["atom_id"],
                state["ready"],
                state["ready_path"],
                state["ready_bytes"],
                state["revised_path"],
                marker,
                component=component,
                live_files=live_files,
            )
        else:
            raise RuntimeError(
                f"No lifecycle oracle for generated variant: {variant}"
            )
        if stage1_cases is not None:
            stage1_cases.verified_effect()
    return state


def check_atom_effects(
    root, request, *, component="C14", live_files=None, stage1_cases=None
):
    marker = (
        live_files.marker
        if live_files is not None
        else f"Studio local release probe {uuid4().hex}"
    )
    if live_files is not None and root != live_files.root:
        raise ValueError(
            "Live canary Project differs from the smoke session mount"
        )

    state = _run_lifecycle_effects(
        root,
        partial(_call, request, count(10), stage1_cases),
        partial(_effect_context, live_files),
        marker,
        component=component,
        live_files=live_files,
        stage1_cases=stage1_cases,
    )
    if "copied" not in state:
        raise RuntimeError(
            "Generated Stage 1 lifecycle trace omitted the copy effect"
        )
    if stage1_cases is not None:
        stage1_cases.complete()
    if live_files is not None:
        live_files.finish()
    print("PASS Studio MCP lifecycle effects verified on disk")
    return frozenset((state["atom_id"], state["copied"]["atom_id"]))

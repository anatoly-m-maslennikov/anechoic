# Local Studio Release

This procedure qualifies candidates for Studio (`ENGINE_STUDIO_C200`). It does not use the legacy image builder as a fallback. Qualification does not install an image.

## Build a candidate

Use a clean, committed source checkout. Prepare an equivalent host-native Lean/C202 package and supply the verified, extracted Linux ARM64 Lean toolchain. The builder prepares the Canon context after passing Static, not as a separate release invocation. See [the Studio runtime instructions](../ENGINE_STUDIO_C200/ENGINE_RUNTIME_C201/README.md).

```sh
STUDIO_RUNTIME=ENGINE_STUDIO_C200/ENGINE_RUNTIME_C201
sh "$STUDIO_RUNTIME/build_studio_candidate.sh" \
  "$HOST_PACKAGE" "$LINUX_LEAN" "$CANDIDATE_TAG" "$CANDIDATE_EVIDENCE"
```

Use the locked Engine Python environment. `ENGINE_PYTHON` overrides the default Studio environment. If the native macOS C202 binary needs a dynamic library path, set `STUDIO_HOST_DYLD_LIBRARY_PATH`.

The builder records the frozen revision and uses the same extracted archive for configured Static, the real launcher gate, and Docker. It stops if either pre-build gate fails or the source changes. The host gate runs the exact three MCP tools against two disposable Projects and verifies their effects and Project separation. After a successful build, pass the full ID from `image.id` to the packaged smoke:

```sh
sh "$STUDIO_RUNTIME/ENGINE_RUNTIME_C201__tests/run_orbstack_smoke.sh" \
  "$IMAGE_ID" "$SMOKE_EVIDENCE" "$SMOKE_PORT" --require-tools \
  --effect-cases "$CANDIDATE_EVIDENCE/stage1-effect-cases.json"
```

The smoke uses a non-production port, two disposable Projects, the exact image ID, and the same Spec-generated case plan as the host gate. Readiness alone does not pass. The smoke records the verified cases and requires clean container shutdown and removal before issuing the image receipt.

## Current release status

Studio v0.6 Stage 1 passed the local live-Project canary and was installed from the same tested image ID. That installation still serves `/mcp`. The source changes for `/anechoic/mcp` have been checked with disposable host runtimes and Linux source overlays, not with a new built image that passed both smoke and live canary. They have not replaced the installed release. See [the candidate connection instructions](../ENGINE_STUDIO_C200/ENGINE_RUNTIME_C201/README.md#connecting-pi-and-codex-to-the-candidate) for the separate Pi and Codex verification and its limits.

Stage 1 covers the Active Model, Active Studio declarations, and Templates used by at least one Active Atom in those scopes. It exposes `query_run`, `atom_lifecycle_create_update_atom`, and `atom_lifecycle_change_atom_status`. Queries accept one DuckDB-parsed `SELECT`, including CTEs, on the selected Project’s native RO connection. Saved SQL, retained Results, pagination, export, and the Console are out of scope. `query_run` returns the complete inline result without a fixed byte cap. Other public response bounds and private settlement correlation are unchanged. Archived migration and unused Templates are deferred.

[Static settings](../LAYER_5_QUALITY_ASSURANCE_C223/LAYER_1_TEST_GATES_C96/test_gates.toml) come from the frozen checkout. Red results fail the gate; configured yellow warnings do not. The builder records `static.log` and `static.exit`, and the suite report links detailed findings.

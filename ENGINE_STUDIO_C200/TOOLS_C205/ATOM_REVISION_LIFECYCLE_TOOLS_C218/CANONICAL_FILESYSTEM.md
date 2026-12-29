# Stage 1 C218 lifecycle binding

C201 calls `decision_files__shared.bind_canonical_tools(selection, owner, image)`.
It supplies the host-admitted `ProjectSelection`, the held owner, and the
shipped Canonical `ImageBasis`. The result exposes `.owner` and settles each
request through `.invoke(tool, arguments)`.

The port needs no DB, Ready, loader, or Structure evidence. It does not use an
effective Project Model. Success confirms file effects, not indexing or publication.

C00 maps to the admitted control directory. For other owners, C218 checks an
Active declaration in its parent's native Tier/Viewpoint bucket. C218 also
requires one matching direct `…_C<n>` directory. Drafts, Ready, archives and
non-regular entries cannot authorize placement.

A declaration slug can outlive its Summary. The writer derives carrier names and
revision buckets. It neither guesses a Component directory from a filename nor
creates one to complete placement.

Under the writer lock, C218 rechecks the Model, declarations, directories,
revisions and planned effects. Writer traversal rejects changed directory
identities. The existing writer handles collisions and transaction settlement.

The lock does not guarantee atomicity against independent filesystem writers.
C218 never retries a lifecycle request or recovers an earlier unknown effect.

Run the owner tests with an existing local Canonical host package (no build):

```sh
C218_CANONICAL_PACKAGE=/absolute/path/to/host-package \
  uv run --project LAYER_3_DEVOPS_C80/LAYER_1_ENVIRONMENTS_C72/engine \
  --locked --no-sync python -B -m unittest \
  ENGINE_STUDIO_C200.TOOLS_C205.ATOM_REVISION_LIFECYCLE_TOOLS_C218.test_canonical_filesystem \
  ENGINE_STUDIO_C200.TOOLS_C205.ATOM_REVISION_LIFECYCLE_TOOLS_C218.test_decision_requests
```

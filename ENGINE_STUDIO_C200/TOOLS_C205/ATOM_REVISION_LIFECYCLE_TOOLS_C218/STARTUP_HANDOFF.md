# EP11 post-Structure owner handoff

C218 and C221 each have a private `_startup_verification.py`. Each opens one
logical RO handle with its own issued C209 opening authority, re-reads the
issued `canon.ops_structure_attempts` row against the current Project
singleton and Model, and returns that same handle for owner-local retention.
No Atom or
query tool is called. The verifier checks the selected Project/control roots,
Runtime instance and selected DB/storage/server binding. The Project
singleton must name the admitted declaration, and the row must match the
foreground attempt, generation, Canonical and effective Model/artifact,
publication, identity basis and Structure pin. No C214 reply or commit ID is
used. The distinct owner authority references are not the C209 transport bearer.

## Missing internal boundary

1. C201 must first observe the exact committed C214 attempt and matching
   singleton on its already admitted reader, at its existing observation
   cadence. No owner opening on missing or invalid settlement.
2. Adopt one private handoff from that observation to the designated tool
   host(s). Carry the exact evidence above, including the issued C214
   attempt, matching Project admission (roots, declaration, Runtime, DB
   path/identity, storage and server) and each owner's already issued RO
   opening/read pair **only to that owner**. Give the host no DB authority.
3. Each owner retains its own verified handle and returns only correlated
   binding evidence (owner, scoped authority reference, RO handle ID and
   matched publication/Structure basis). Require both successes on the same
   settled startup, with distinct authority references and handle IDs, before
   publishing Ready/tool binding. Stop on refusal or unknown; no replay or
   fallback.

`AN-S-5308@10` excludes concrete C218/C221 construction from Runtime and
requires adopted boundaries. `AN-S-5325@6` describes the in-process C218
handlers but declares only lifecycle invocations, not startup verification.
`AN-S-5328@5` declares only `queryOwner` (EP40) for C221. The callbacks in
`ReleaseToolStartup.bindTools` and observations in `DraftC201ReadyAfterStartup`
express intent, not adopted host/owner call authority. The current
`packaged_admission._bind_project_ports` opens both handles in C201; its
callers use the old Structure return or retained-settlement path. The old
native openings do not prove this chronology. Neither production path is
changed by these private owner verifiers.

## Backend (C206), separate

`AN-S-5313@7`, `Stage1BackendSolution.backend_access` and
`ReleaseBackendContracts.releaseBackendAccess` allow C201 `project_readiness`,
C218 lifecycle calls and C221 `query_run`; none can initiate owner verification.
`service__shared.py` only relays readiness/invocation to Runtime. If C206 is
adopted as the handoff host, its Access/endpoint declarations must first admit
that private handoff and the corresponding owner calls. C206 should route
only the matching verified binding and must not open handles or gain DB/file
imports. Do not reuse EP40, lifecycle calls, or a public readiness reply as the
handoff. No C206 change was made here.

The disposable native test directly plays the missing host boundary. It is not
production EP11, Backend/MCP, or release qualification.

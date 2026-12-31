---
atom_family: TKT
atom_id: AN-T-4521
container:
  component: C14
priority: 2
context:
  template: task
  label: Epic
relations:
  IS_BLOCKED_BY:
    - AN-T-4514
state:
  status: in_work
  version: 1
  updated_at: '2026-12-30T19:01:16Z'
---

## Summary

Consolidate Studio after the Stage 1 release

## Task

Consolidate the installed Studio release and shorten the release cycle. Close the MCP authoring
gaps exposed by the
[Stage 1 release](../done/AN-T-4514-EPIC--rebuild-engine-studio-for-v0-6.md).
Stop the separate import-repair effort. Preserve the verified fixes, baseline
and remaining-findings ledger without claiming the import target was met.
Keep the Realization Graph, Console, and other Stage 2 and Stage 3 features
in their existing Epics.

## Decomposition

**Implementation order:** Finish and verify Ticket/Epic and authored Project
Config lifecycle support, together with the required MCP connection changes
and related renames. Once that authoring works through MCP, run the local
release. Full legacy retirement is Stage 2 work in [AN-T-4517](../01_draft/AN-T-4517@1-draft-EPIC--deliver-the-v0-6-stage-2-realization-graph.md). Import repair is stopped; keep the configured gates unchanged.

1. **MCP authoring.** Extend the existing lifecycle tools to support Tickets,
   including Epics, and authored Project Config. Review supported operations,
   allowed transitions, and placement against the governing Model and Specs.
   Verify saved effects with MCP, including moving a temporary Epic to Done.
   Move Studio's public MCP endpoint from `/mcp` to
   `http://<ip>:<port>/anechoic/mcp?project_folder=<absolute-host-project-folder>&session_id=<client-session-id>`
   (percent-encode both values). Use the full Project folder path on the client
   host, with an explicit trusted mapping to the admitted Studio Project.
   Public clients do not provide a bearer token, container mount path or
   Runtime instance ID. Read `mcp_port` from Global Runtime settings before
   admission and start MCP on that listener port (default `7777`). A host
   publisher must forward to the chosen container listener and stay on
   trusted loopback.
   Keep the MCP transport and tool arguments unchanged, and preserve internal
   service and Runtime ownership. Update supported clients, documentation and
   release checks. Register `Anechoic` in Pi and verify a read-only selected
   Project `query_run` via Codemode. Editing Project Config does not by itself
   authorize applying it or switching a running Model.
2. **Run the local release.** After Ticket/Epic and authored Project Config
   lifecycle effects pass through MCP and the required MCP connection changes
   and related renames are ready, use one documented local qualification command.
   Give it explicit source and Project inputs. It should handle preflight,
   freeze verification, the configured build and host effects, same-IID smoke
   and live canary, verified cleanup, and the final image and timing receipts
   without manual handoffs. Refuse failed or mismatched steps, and leave the
   installed runtime unchanged until qualification succeeds and installation
   is authorized. Use the Stage 1 breakdown to eliminate repeated work and
   shorten the slowest steps. Measure the comparable end-to-end suite against
   15 minutes, with no loss of gate coverage, severity, or case provenance.
   Shorten the time from a fix to the verified replacement serving in production, and from a production issue to the next fix. Fail on cheap checks first, reuse exact verified Lean compilation and preparation artifacts, and run independent checks in parallel where safe. Report time to first failure, qualification and verified production cutover separately. Keep production installation separately authorized and preserve all configured gates and verified cleanup. Use a new Spec, independent Spec review, and Active promotion before implementation.
   Keep reusable `.olean` artifacts between releases under the explicitly selected and trusted host Project’s `.anechoic_tmp/cache/olean/`, or another Project-local location approved by the Operator. Never fall back to a global cache, a peer Project, or the frozen checkout. Rebuild on unknown, changed, or corrupt compiler inputs; keep mutable entries outside the source freeze, image, packaged evidence, and authored Project artifacts. Run admission and all configured gates fresh, and compare clean/warm results and fix-to-production timing. Mirror the Lean module tree in the cache: place a versioned `.olean.origin.json` sidecar next to each `.olean`, recording the original Lean source hash, a fingerprint of the complete compiler inputs for that specific object, and output digests including required companions. Unrelated files and the release commit are not cache keys. A missing or mismatched sidecar or artifact is a miss.
3. **Reuse unchanged generated release cases.** Regenerate only cases affected by changed inputs, assemble the complete current plan, and verify its full inventory and provenance before any runner uses it. Remove repeated work only when it proves the same obligation. Keep configured gate coverage, severity, and fresh runtime evidence; this does not move the Stage 2 Static case migration into Stage 1.5.
4. **Stop the import-repair slice.** Keep the baseline and recorded fixes and
   remaining findings. Do not claim a majority repair or suppress findings,
   narrow coverage, or otherwise change the configured checks.

## Execution Rules

- Run independent work in parallel. Keep dependent steps in order.
- Do not expand the tasks listed in this Epic.
- Below 95% confidence, reread the Operator's instructions from the last
  three days. The latest applicable instruction overrides earlier ones.
  If confidence is still below 95%, ask the Operator before proceeding with
  the uncertain step.
- Use ANECHOIC MCP for all operations on Specs.
- For each change, follow **Spec → Spec check → implementation**. Do not
  implement before the Spec check passes.
- When you find an issue or bug, create its Ticket before fixing it.
- Put all related findings and working files in
  `.anechoic_tmp/tickets/<epic id>/<task id>/`, using the actual Epic and Task IDs.
  Keep Tickets, Worklogs, and Spec files in their designated locations.
  Use an Atom Draft or an Asset with the Spec Proposal template for any Spec draft.
- Use **Sol** with medium reasoning and **Terra** with high reasoning.

## Definition of Done

- Verified MCP effects cover Ticket and Project Config authoring alongside
  existing Specification operations. Studio serves `http://<ip>:<port>/anechoic/mcp`;
  the supported `Anechoic` registration in Pi discovers Studio at that path
  using only `project_folder` (the full absolute host path) and `session_id`.
  Codemode executes a read-only query against that Project without a client bearer token or
  runtime instance ID, and another enabled Project remains separate.
- After Ticket/Epic and Config authoring are verified, one documented local
  command qualifies a clean frozen source and one
  immutable tested image through every configured gate, including host
  effects, same-IID smoke and live canary, and verified cleanup. Its evidence
  identifies the tested IID and reports comparable suite timing against the
  15-minute target without weakening case provenance, coverage or severity. Measure fix-to-verified-production latency and demonstrate faster iteration against matched evidence; a diagnostic pass alone is not a release.
- Verified Project-local `.olean` reuse and incremental release-case generation are wired into qualification. Clean, warm, and changed-input runs confirm exact case-plan bytes for each input state, equivalent checked outputs, and unchanged gate behavior. Report measured savings and distinguish isolated timings from full release timing.
- The installed Studio replacement preserves Project data, authored configuration, and history. Full legacy retirement is not a Stage 1.5 completion requirement.
- The import baseline, verified repairs, and remaining findings are retained
  as evidence. No majority-fix claim or import gate change is required.

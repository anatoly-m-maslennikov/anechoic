---
atom_family: SPEC
atom_id: AN-S-5929
container:
  component: C211
tier: 2
context:
  template: declared_package
  viewpoint: SWE
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5929@2
  - AN-S-5929@3
state:
  status: draft
  version: 4
  updated_at: '2026-12-29T23:17:41+00:00'
---
## Summary

start_loaders

## Purpose

Register Runtime's exact project, ANECHOIC folder, prefix and DB binding.
Watch only the supplied ANECHOIC folder. Select regular files by basename
prefix and `.md` suffix. No template or Project Declaration exception.

The watcher buffers events before inventory and owns all file reads.
Cold start reads all candidates. Warm start and detected loss, overflow,
restart or root replacement share one reconciliation against the committed
checkpoint. Reuse hashes on trusted unchanged file versions; read only
new, changed or uncertain files. Submit ordered captured bytes, removals
and unavailable paths to EP23, without mixing Projects. A path fault never
blocks unrelated captures.

Hash file bytes with SHA-256. Hash a folder from the sorted direct child
names, kinds and hashes, using folder hashes for subfolders. Advance the
checkpoint only on the matching STG commit. Full body rereads are fallback:
target fewer than 5% of warm starts, excluding cold or explicitly requested
full reads. Periodic reconciliation is deferred (`AN-T-4535`).

Return registration and STG settlement only. A confirmed load with path
issues keeps draining. Keep any known registration for EP39; do not replay
unknown settlement. The watcher does not call C217 or wait for MRT.

## Formal Identity

```lean
import C211

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint

def endpoint_identity : EndpointIdentity := ⟨.anechoicLoader, "start_loaders", some .runtime_start_stop⟩
def endpoint_id : String := "EP38"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := {}
```

## Formal Contract

```lean
open FormalSpec FormalSpec.Api

namespace C211WatchRegistration

structure Request where
  projectBinding : String
  projectFolder : String
  anechoicFolder : String
  prefixText : String
  databaseBinding : String
  attemptId : String

structure Commit where
  attemptId : String
  generation : Nat
  commitId : String

inductive Staging where
  | retained (commit : Commit)
  | refused (code : String)
  | unknown

structure Reply where
  registrationId : Option String
  staging : Staging

def mayDrain (reply : Reply) : Bool :=
  match reply.registrationId, reply.staging with
  | some _, .retained _ => true
  | _, _ => false

#guard mayDrain ⟨some "watch-A", .retained ⟨"attempt-A", 1, "commit-A"⟩⟩
#guard !mayDrain ⟨some "watch-A", .unknown⟩

end C211WatchRegistration

namespace C211Checkpoint

structure Child where
  name : String
  kind : String
  digest : String

def folderHashInput (children : List Child) : ByteArray :=
  let ordered := children.mergeSort (fun a b => compare a.name b.name != .gt)
  let rows := ordered.map fun x =>
    Lean.Json.arr #[.str x.name, .str x.kind, .str x.digest]
  ("anechoic-c211-folder-v1\n" ++ (Lean.Json.arr rows.toArray).compress).toUTF8

def canReuse (trustedBoundCheckpoint : Bool) (oldVersion newVersion : String) : Bool :=
  trustedBoundCheckpoint && !oldVersion.isEmpty && oldVersion == newVersion

#guard folderHashInput [⟨"b", "file", "x"⟩, ⟨"a", "file", "y"⟩] ==
  folderHashInput [⟨"a", "file", "y"⟩, ⟨"b", "file", "x"⟩]
#guard folderHashInput [⟨"a", "file", "x"⟩] != folderHashInput [⟨"b", "file", "x"⟩]
#guard canReuse true "token" "token" && !canReuse false "token" "token"

end C211Checkpoint

def start_loaders : RuntimeEndpoint.Contract access where
  binding := loader_ipc
  call_scope := .project_runtime_instance
  caller := .only [.component "Engine Runtime"]
  input := .call "start_loaders" C211WatchRegistration.Request
  output := RuntimeEndpoint.Reply C211WatchRegistration.Reply
  typed_errors := RuntimeEndpoint.typed_errors C211WatchRegistration.Reply
  side_effects := .none
  owner_effect := .start_source_loaders
```

## Formal Solution

The owner port admits the exact registration, starts buffering, then settles
the first STG load. The retained receipt is required to drain. Its existing
wire lowering must be reviewed before promotion.

```lean
@[endpoint]
def start_loaders
    (registerAndSettle : C211WatchRegistration.Request →
      IO (RuntimeEndpoint.Reply C211WatchRegistration.Reply))
    (request : C211WatchRegistration.Request) :
    IO (RuntimeEndpoint.Reply C211WatchRegistration.Reply) :=
  registerAndSettle request
```

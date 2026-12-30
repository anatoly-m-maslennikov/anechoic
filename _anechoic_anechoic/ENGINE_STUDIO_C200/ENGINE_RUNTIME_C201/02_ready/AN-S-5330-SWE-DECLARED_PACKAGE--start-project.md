---
atom_family: SPEC
atom_id: AN-S-5330
container:
  component: C201
tier: 2
context:
  template: declared_package
  viewpoint: SWE
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5330@6
state:
  status: ready
  version: 7
  updated_at: '2026-12-30T16:39:00Z'
---

## Summary

start_project

## Purpose

Start the exact admitted Project once. Keep the public start request, owner
and call scope. Admit the database and Canonical basis first. Read the literal
Project Declaration and bind its digest through C201 admission; do not stage
it as a special watcher path. Pass the admitted root and Declaration basis
directly to C217. Leave authored Project Config unchanged and unapplied.

Record the exact trusted STG issuance before dispatching EP38 once under the
private split wire layout. C211 returns staging only, never the expected
issuance used for verification. Verify the registration, database binding, retained
marker and authoritative native settlement before accepting that generation.
A known or unknown failure stops this invocation. Retain any independently
matched watcher registration for EP39.

Request C217 publication through the verified foreground generation. C217
opens the pinned generation if the projection is empty; otherwise it settles
pending retained generations in order through the pinned generation. Refuse
a different generation, basis, marker or native commit. No worker may prune
those retained intervals while the handoff is outstanding. The watcher does
not wait for the publisher. Only a confirmed matching C217 receipt authorizes
a successful Unit return and launch of dependent services. On abort, unknown,
mismatch or shutdown, do not mark the Project Ready or replay a possibly
committed write. Switch C201/C211/C217 private contracts and owned schema
catalogs together, without accepting the legacy combined receipt.

## Formal Identity

```lean
import C201
import C211ProjectionHandoff

open FormalSpec Anechoic.Programmatic
open Anechoic.Programmatic.Endpoint (EndpointIdentity)
open Anechoic.Programmatic.RuntimeStart (Request)

def endpoint_identity : EndpointIdentity := ⟨.engineRuntime, "start_project", some .runtime_start_stop⟩
def endpoint_id : String := "EP11"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := Anechoic.Programmatic.RuntimeEndpoint.access
```

## Formal Contract

```lean
open Anechoic.Programmatic.C211ProjectionHandoff

def start_project (binding : Api.IpcBinding) : RuntimeEndpoint.Contract access :=
  Anechoic.Programmatic.CanonicalStart.contract binding

structure ForegroundEvidence where
  retained : Option StageReceipt
  native : NativeOutcome StageRequest StageReceipt
  reported : Settlement StageReceipt

structure PublishedEvidence where
  retained : Option PublicationMarker
  native : Option PublicationReceipt

def matchesStartup (basis : DeclarationBasis) (issued : StageRequest) (foreground : ForegroundEvidence)
    (publishIssued : PublicationRequest) (publication : PublishedEvidence) : Bool :=
  publishIssued.basis == basis &&
    mayMarkReady issued foreground.retained foreground.native foreground.reported
      publishIssued publication.retained publication.native
```

## Formal Solution

```lean
open Anechoic.Programmatic.C211ProjectionHandoff

@[endpoint]
def start_project
    (prepare : Request → IO (RuntimeEndpoint.Reply DeclarationBasis))
    (issueStage : DeclarationBasis → IO (RuntimeEndpoint.Reply StageRequest))
    (stageOnce : StageRequest → IO (RuntimeEndpoint.Reply ForegroundEvidence))
    (preparePublication : DeclarationBasis → Nat → IO (RuntimeEndpoint.Reply PublicationRequest))
    (publishOnce : PublicationRequest → IO (RuntimeEndpoint.Reply PublishedEvidence))
    (notReady : String → RuntimeEndpoint.Reply Unit)
    (request : Request) : IO (RuntimeEndpoint.Reply Unit) := do
  match ← prepare request with
  | .error reason => pure (.error reason)
  | .ok basis =>
    match ← issueStage basis with
    | .error reason => pure (.error reason)
    | .ok issued =>
      if issued.scope != basis.scope || issued.version != wireVersion then
        pure (notReady "Mismatched foreground staging issuance")
      else
        match ← stageOnce issued with
        | .error reason => pure (.error reason)
        | .ok staged =>
          match startupCeiling issued staged.retained staged.native staged.reported with
          | none => pure (notReady "Unconfirmed foreground staging")
          | some generation =>
            match ← preparePublication basis generation with
            | .error reason => pure (.error reason)
            | .ok publishIssued =>
              if publishIssued.basis != basis || publishIssued.target != generation then
                pure (notReady "Mismatched foreground publication issuance")
              else
                match ← publishOnce publishIssued with
                | .error reason => pure (.error reason)
                | .ok published =>
                  pure (if matchesStartup basis issued staged publishIssued published then .ok ()
                        else notReady "Unconfirmed foreground publication")
```

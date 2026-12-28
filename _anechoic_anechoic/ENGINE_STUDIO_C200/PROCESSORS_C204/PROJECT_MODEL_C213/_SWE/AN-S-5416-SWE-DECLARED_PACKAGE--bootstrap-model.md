---
atom_family: SPEC
atom_id: AN-S-5416
container:
  component: C213
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: active
  version: 3
  updated_at: '2026-12-28T12:58:14Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5416@2
---

## Summary

bootstrap_model

## Purpose

Commit the shipped Model and its Templates to the opened Project database.

On a fresh startup, C213 consumes its separately settled schema preparation,
not an aggregate schema outcome. Require the exact C213 catalog, installed
version, Project, database, C202 instance, owner transaction and issued
writer. Publish the shipped Model and Templates through that same owner
writer only if the admitted request and bundle agree. Preserve the effect
of separately committed schema preparation if bootstrap fails. Unknown
settlement neither authorizes dependency startup nor another invocation.
A retained open does not dispatch bootstrap.

## Formal Identity

```lean
import C204

open FormalSpec Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Foreground
open Anechoic.BootstrapModel (BootstrapRequest InstalledModel)
open Anechoic.BootstrapModel.OwnedReview (OwnedBootstrapCommit publish_owned_bootstrap)
open Anechoic.SchemaInstallation.Owned (PreparedOwner)

def endpoint_identity : EndpointIdentity := ⟨.projectModel, "bootstrap_model", some .runtime_start_stop⟩
def endpoint_id : String := "EP37"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := Anechoic.BootstrapModel.access
```

## Formal Contract

```lean
def bootstrap_model (binding : Api.IpcBinding) : Api.IpcContract access :=
  Anechoic.BootstrapModel.OwnedReview.contract binding
```

## Formal Solution

```lean
@[endpoint]
def bootstrap_model (database : ProjectDatabase) (installed : InstalledFramework) (schema : PreparedOwner)
    (bundle : InstalledModel) (writer : WritePort InstalledModel) (trace : String)
    (request : BootstrapRequest) : PipelineReply OwnedBootstrapCommit :=
  publish_owned_bootstrap database installed schema bundle writer trace request
```

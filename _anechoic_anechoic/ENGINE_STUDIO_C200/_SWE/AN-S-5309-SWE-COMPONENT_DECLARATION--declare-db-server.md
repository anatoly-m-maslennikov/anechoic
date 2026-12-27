---
atom_family: SPEC
atom_id: AN-S-5309
container:
  component: C200
tier: 1
context:
  template: component_declaration
  viewpoint: SWE
state:
  status: active
  version: 7
  updated_at: '2026-12-27T09:03:22Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5309@6
---

## Summary

Declare DB Server

## Purpose

Create or open databases, execute SQL, and report server readiness.
One shared C202 DB Server runs per Studio instance and adopts the resident
request process trait. Engine Runtime starts it and checks its
private, server-scoped health endpoint. An individual SQL call runs within
that process and is not a separate role.

Each admitted Project uses its own distinct database and binding to the
shared server instance. Sharing the server does not share Project database
authority, owner connections, or receipts. Database create, open, and SQL
calls remain mediated by C209 under the existing native operation and
settlement contracts.

For the Stage 1 patch upgrade, pin the native C202 source and linked DuckDB
library to v2.0.1, upstream commit `8d78114e90a53823803660bf821f6073ac87da8c`.
Verify the exact identity before exposing an existing-file handle. Keep the
Engine Python diagnostic dependency on the same DuckDB patch. This changes
no database path, endpoint, writer profile or settlement rule.

Loss of the shared server affects every Project bound to that server instance,
not just the last caller. A lost reply or server exit does not settle a
dispatched write; preserve the existing unknown-outcome semantics.

## Formal Identity

```lean
import StudioComponentIdentity

open Anechoic.Programmatic

def componentIdentity : AuthoredComponentIdentity where
  component_id := "C202"
  parent := "C200"
  name := "DB Server"
  ordered := true
  layer := some 2
  viewpoint_whitelist := ["SWE"]
  order_number := some 2
  execution := some "Process"
```

## Formal Access

```lean
import LocalDatabase

open FormalSpec FormalSpec.Api Anechoic.LocalDatabase

namespace Anechoic.DbServer
def access : Api.Access where
  db.request_effects := [.create_database, .commit_transaction]
end Anechoic.DbServer
```

## Formal Contract

```lean
namespace Anechoic.DbServer

open FormalSpec FormalSpec.Api Anechoic.LocalDatabase

def process_lifecycle_role : String := "resident_request"

def health (binding : LocalBinding) : IpcContract access :=
  ipc_endpoint access binding (.only [.component "Engine Runtime"]) "health" Unit StartupHealth

def create_database (binding : LocalBinding) : IpcContract access :=
  ipc_endpoint access binding (.only [.component "DB Adapter"]) "create_database" DatabasePath CreatedDatabase
    (.database_request .create_database)

def open_database (binding : LocalBinding) (mode : AccessMode) : IpcContract access :=
  ipc_endpoint access binding (.only [.component "DB Adapter"]) "open_database" DatabasePath (Connection mode)

def execute_query (binding : LocalBinding) (mode : AccessMode) : IpcContract access :=
  let (request, reply) := sql_signature mode
  ipc_endpoint access binding (.only [.component "DB Adapter"]) "execute_query" request reply
    (match mode with | .ro => .none | .rw => .database_request .commit_transaction)

end Anechoic.DbServer
```

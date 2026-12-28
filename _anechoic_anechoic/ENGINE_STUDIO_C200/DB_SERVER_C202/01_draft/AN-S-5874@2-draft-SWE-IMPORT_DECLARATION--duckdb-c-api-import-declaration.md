---
atom_family: SPEC
atom_id: AN-S-5874
container:
  component: C202
tier: 2
context:
  template: import_declaration
  viewpoint: SWE
state:
  status: draft
  version: 2
  updated_at: '2026-12-27T17:00:49Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5874@1
---

## Summary

DuckDB C API Import Declaration

## Purpose

Bind DuckDB connection and query operations for the DB Server. This
successor uses the current Import Declaration Template without changing the
registered package, module name, symbol list, or DB Server call contracts.

## Formal Identity

```lean
import ImportManifest

open FormalSpec

namespace MainImports.duckdb

def identity : ImportIdentity where
  registry := .cratesIo
  package := "libduckdb-sys"
  moduleName := "libduckdb_sys"

end MainImports.duckdb
```

## Formal Access

```lean
namespace MainImports.duckdb

def access : Api.Access where
  imports := [.module identity.moduleName]

end MainImports.duckdb
```

## Formal Contract

```lean
namespace MainImports.duckdb

def manifest : ImportManifest := ⟨identity, ["duckdb_open_ext", "duckdb_connect", "duckdb_extract_statements",
    "duckdb_prepare_extracted_statement", "duckdb_execute_prepared",
    "duckdb_execute_prepared_streaming", "duckdb_fetch_chunk", "duckdb_disconnect",
    "duckdb_close"]⟩

end MainImports.duckdb
```

## Formal Solution

```lean
namespace MainImports.duckdb

def solution : ImportBinding manifest := ⟨identity.moduleName, manifest.exports, rfl, rfl⟩

end MainImports.duckdb
```

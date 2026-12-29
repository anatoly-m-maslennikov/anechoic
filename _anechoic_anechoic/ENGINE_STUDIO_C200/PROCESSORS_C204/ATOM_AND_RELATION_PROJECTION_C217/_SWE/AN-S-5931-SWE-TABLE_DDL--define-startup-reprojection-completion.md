---
atom_family: SPEC
atom_id: AN-S-5931
container:
  component: C217
tier: 2
context:
  template: table_ddl
  viewpoint: SWE
state:
  status: active
  version: 1
  updated_at: '2026-12-28T21:14:22Z'
---

## Summary

Define startup reprojection completion

## Purpose

Record the exact C217 refresh for the original C211 foreground attempt on the same retained generation. Install this fixed C217-owned table only during fresh schema setup; retained startup verifies it without a migration. Only a changed-Model startup writes its row, as the final result of the checked native projection transaction. Unchanged and continuous intake write none. The original foreground stays unchanged. The row is not the C211 program-activation receipt or overall Ready.

## Formal Identity

```lean
import C213

def schemaIdentity : Anechoic.Model.SchemaIdentity := ⟨"C217", "atom_processor.ops_startup_reprojection"⟩
```

## Formal DDL

```sql
CREATE TABLE atom_processor.ops_startup_reprojection (foreground_attempt_id VARCHAR PRIMARY KEY CHECK (length(trim(foreground_attempt_id))>0), projection_job VARCHAR NOT NULL UNIQUE CHECK (length(trim(projection_job))>0), model_sha256 VARCHAR NOT NULL CHECK (regexp_full_match(model_sha256,'[0-9a-f]{64}')), artifact_sha256 VARCHAR NOT NULL CHECK (regexp_full_match(artifact_sha256,'[0-9a-f]{64}')))
```

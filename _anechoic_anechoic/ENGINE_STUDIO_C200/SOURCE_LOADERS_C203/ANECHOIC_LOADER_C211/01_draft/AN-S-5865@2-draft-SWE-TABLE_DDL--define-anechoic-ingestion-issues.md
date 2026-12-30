---
atom_family: SPEC
atom_id: AN-S-5865
container:
  component: C211
tier: 2
context:
  template: table_ddl
  viewpoint: SWE
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5865@1
state:
  status: draft
  version: 2
  updated_at: '2026-12-29T19:18:02+00:00'
---
## Summary

Define ANECHOIC ingestion issues

## Purpose

Record one row for each rejected carrier or unavailable admitted path in a
retained load attempt. Identify the issue by attempt ID, basename and full
path. Preserve its diagnostic code and message. An unavailable directory
gets an issue for that directory; do not invent rows for unknown descendants.
A reported carrier has no new staged Atom row in that attempt.

Publish the issue rows with successful carrier rows in the same staging
transaction, including staging-only retention when the loader cannot attest complete
projection. A bad path is not grounds to abort a batch or freeze the watcher.
These rows report file or carrier-format failures, not template validation.
An uncommitted batch does not publish issue rows.

## Formal Identity

```lean
import C213

def schemaIdentity : Anechoic.Model.SchemaIdentity := ⟨"C211", "anechoic_loader.stg_ops_ingestion_issues_atoms"⟩
```

## Formal DDL

```sql
CREATE TABLE IF NOT EXISTS anechoic_loader.stg_ops_ingestion_issues_atoms (
    attempt_id VARCHAR NOT NULL,
    filename VARCHAR NOT NULL,
    filepath VARCHAR NOT NULL,
    code VARCHAR NOT NULL,
    message VARCHAR NOT NULL
);
```
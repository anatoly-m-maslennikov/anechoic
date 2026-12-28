---
atom_family: SPEC
atom_id: AN-S-5855
container:
  component: C211
tier: 2
context:
  template: table_ddl
  viewpoint: SWE
state:
  status: active
  version: 2
  updated_at: '2026-12-28T12:11:06Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5855@1
---

## Summary

Define ANECHOIC load attempts

## Purpose

Record load attempts and their committed generations. Keep the attempt to
generation binding after release. A retained generation remains readable
by C217.

An initial foreground load records its startup binding on the same attempt
row, in the transaction that stages and publishes its generation. Write the
complete binding only after the exact projection coverage check succeeds.
Background changes do not write a startup binding. A `done` row without the
complete matching binding is not startup evidence.

For the Stage 1 release rebuild, install this definition in a fresh derived
database. Do not upgrade the previous database in place or carry its attempt
rows into the rebuild. Preserve the authored Project carriers, Atom history,
and settings; load the complete admitted input. A retained reopen verifies the
installed definition without changing it.

## Formal Identity

```lean
import C213

def schemaIdentity : Anechoic.Model.SchemaIdentity := ⟨"C211", "anechoic_loader.stg_ops_load_attempts"⟩
```

## Formal DDL

```sql
CREATE TABLE IF NOT EXISTS anechoic_loader.stg_ops_load_attempts (
    attempt_id VARCHAR PRIMARY KEY,
    status VARCHAR NOT NULL CHECK (status IN ('started', 'done', 'failed')),
    generation VARCHAR UNIQUE,
    generation_no UBIGINT UNIQUE CHECK (generation_no > 0),
    retained BOOLEAN NOT NULL DEFAULT false,
    startup_id VARCHAR,
    project_id VARCHAR,
    runtime_id VARCHAR,
    instance_id VARCHAR,
    database_id VARCHAR,
    storage_id VARCHAR,
    server_instance VARCHAR,
    model_sha256 VARCHAR,
    artifact_sha256 VARCHAR,
    stage_transaction_id VARCHAR,
    CHECK ((status = 'done') = (generation IS NOT NULL)),
    CHECK ((generation IS NULL) = (generation_no IS NULL)),
    CHECK (NOT retained OR status = 'done'),
    CHECK ((startup_id IS NULL AND project_id IS NULL AND runtime_id IS NULL
        AND instance_id IS NULL AND database_id IS NULL AND storage_id IS NULL
        AND server_instance IS NULL AND model_sha256 IS NULL AND artifact_sha256 IS NULL
        AND stage_transaction_id IS NULL)
      OR (status = 'done'
        AND coalesce(length(trim(startup_id)), 0) > 0
        AND coalesce(length(trim(project_id)), 0) > 0
        AND coalesce(length(trim(runtime_id)), 0) > 0
        AND coalesce(length(trim(instance_id)), 0) > 0
        AND coalesce(length(trim(database_id)), 0) > 0
        AND coalesce(length(trim(storage_id)), 0) > 0
        AND coalesce(length(trim(server_instance)), 0) > 0
        AND coalesce(regexp_full_match(model_sha256, '[0-9a-f]{64}'), false)
        AND coalesce(regexp_full_match(artifact_sha256, '[0-9a-f]{64}'), false)
        AND coalesce(stage_transaction_id = attempt_id || '/stage', false)))
);
```

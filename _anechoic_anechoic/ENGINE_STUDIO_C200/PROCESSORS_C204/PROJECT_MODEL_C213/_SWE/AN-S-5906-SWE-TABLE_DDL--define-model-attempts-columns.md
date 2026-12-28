---
atom_family: SPEC
atom_id: AN-S-5906
container:
  component: C213
tier: 2
context:
  template: table_ddl
  viewpoint: SWE
state:
  status: active
  version: 2
  updated_at: '2026-12-28T14:34:38Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5906@1
---
## Summary

Define model attempts columns

## Purpose

Only C213 may create or alter this table or write its rows. Keep one row per Runtime instance and attempt, recording the exact input basis and known or unknown settlement.

For the initial Stage 1 Model build, record the resulting Model and its
checked projection artifact on the existing attempt row, in the same
transaction that settles it. If unchanged, the result is the original
Canonical Model and artifact. Do not write a result for a pending, failed
or unknown attempt. Rows not used for this initial startup can omit the pair;
a committed row without the pair does not prove a startup Model result.
Use this definition in a fresh rebuild; do not alter a previous database.

## Formal Identity

```lean
import C213

def schemaIdentity : Anechoic.Model.SchemaIdentity := ⟨"C213", "canon.ops_model_attempts"⟩
```

## Formal DDL

```sql
CREATE TABLE IF NOT EXISTS canon.ops_model_attempts (
    instance_id VARCHAR NOT NULL,
    attempt_id VARCHAR NOT NULL,
    processor VARCHAR NOT NULL CHECK (processor = 'model'),
    input_basis JSON NOT NULL,
    status VARCHAR NOT NULL CHECK (status IN ('pending', 'committed', 'failed', 'unknown')),
    started_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    result_model_sha256 VARCHAR,
    result_artifact_sha256 VARCHAR,
    CHECK ((result_model_sha256 IS NULL AND result_artifact_sha256 IS NULL)
        OR (status = 'committed'
            AND coalesce(regexp_full_match(result_model_sha256, '[0-9a-f]{64}'), false)
            AND coalesce(regexp_full_match(result_artifact_sha256, '[0-9a-f]{64}'), false))),
    PRIMARY KEY (instance_id, attempt_id)
);
```

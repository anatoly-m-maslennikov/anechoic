---
atom_family: SPEC
atom_id: AN-S-5931
container:
  component: C217
tier: 2
context:
  template: table_ddl
  viewpoint: SWE
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5931@1
state:
  status: ready
  version: 2
  updated_at: '2026-12-30T16:22:46Z'
---

## Summary

Define publication commit markers

## Purpose

C217 persists an issued intent before dispatch. Admit only one unresolved
intent per Project/database/basis, checking this in the intent transaction.
Only the just-confirmed, serialized issued-to-dispatching compare-and-set
authorizes native dispatch. The INT/MRT transaction verifies the predecessor
and transitions dispatching to committed with publication and findings. The
cursor is the highest committed generation. An existing dispatching row
blocks redispatch after restart; retain it until authoritative C209
settlement. Mark aborted only with proven non-dispatch or correlated native
abort. Reading an existing row does not mint dispatch authorization.
An approved new invocation may proceed after confirmed abort.
The publication basis binds the canonical root, admitted Declaration digest,
Model digest and projection layout. A Runtime restart does not change this
basis. Each marker also binds the Runtime, instance, writer, invocation, and
native transaction used for that particular commit. C201 confirms Ready only
using the matching marker and native commit receipt. A marker for another
request or generation, or an absent marker, is not confirmation of abort.

This table does not replace the old table in a running database or delete
historical startup markers. An incompatible retained layout is refused until
an explicitly approved storage transition. Ordinary startup, catch-up, and an
authorized rebuild all use the new settlement contract.

## Formal Identity

```lean
import C213

def schemaIdentity : Anechoic.Model.SchemaIdentity := ⟨"C217", "atom_processor.ops_publication_commits"⟩
```

## Formal DDL

```sql
CREATE TABLE atom_processor.ops_publication_commits (
    project_id VARCHAR NOT NULL CHECK (length(trim(project_id)) > 0),
    database_id VARCHAR NOT NULL CHECK (length(trim(database_id)) > 0),
    publication_basis_sha256 VARCHAR NOT NULL
        CHECK (regexp_full_match(publication_basis_sha256, '[0-9a-f]{64}')),
    generation_no UBIGINT NOT NULL CHECK (generation_no > 0),
    predecessor_no UBIGINT CHECK (predecessor_no < generation_no),
    runtime_id VARCHAR NOT NULL CHECK (length(trim(runtime_id)) > 0),
    instance_id VARCHAR NOT NULL CHECK (length(trim(instance_id)) > 0),
    writer_binding VARCHAR NOT NULL CHECK (length(trim(writer_binding)) > 0),
    invocation_id VARCHAR NOT NULL CHECK (length(trim(invocation_id)) > 0),
    transaction_id VARCHAR NOT NULL CHECK (length(trim(transaction_id)) > 0),
    settlement VARCHAR NOT NULL CHECK (settlement IN ('issued', 'dispatching', 'committed', 'aborted')),
    PRIMARY KEY (database_id, invocation_id),
    UNIQUE (database_id, transaction_id)
);
```

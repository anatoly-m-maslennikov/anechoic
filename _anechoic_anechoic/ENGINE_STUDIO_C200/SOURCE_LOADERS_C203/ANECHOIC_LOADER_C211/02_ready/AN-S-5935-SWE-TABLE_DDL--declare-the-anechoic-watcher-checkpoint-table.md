---
atom_family: SPEC
atom_id: AN-S-5935
container:
  component: C211
tier: 2
context:
  template: table_ddl
  viewpoint: SWE
state:
  status: ready
  version: 1
  updated_at: '2026-12-29T23:16:47+00:00'
---
## Summary

Declare the ANECHOIC watcher checkpoint table

## Purpose

Store a committed hash and checkpoint basis per control-relative path in
the selected Project DB. The basis binds the Project, control scope, prefix
and capture format across restarts. File rows also store a trusted version
token and the prior carrier outcome; rejected readable files do not imply
current Atom rows. Folder rows hash their sorted direct children.

The root row `.` stamps the checkpoint's STG generation. EP23 updates it,
affected file and ancestor rows, and STG effects in one transaction. Remove
lost entries; do not reuse a missing or foreign root checkpoint. An empty
readable folder has a hash; an unavailable root has no reusable checkpoint.

## Formal Identity

```lean
import C213

def schemaIdentity : Anechoic.Model.SchemaIdentity := ⟨"C211", "anechoic_loader.stg_watch_checkpoint"⟩
```

## Formal DDL

```sql
CREATE TABLE IF NOT EXISTS anechoic_loader.stg_watch_checkpoint (
    path VARCHAR PRIMARY KEY,
    parent_path VARCHAR,
    entry_kind VARCHAR NOT NULL CHECK (entry_kind IN ('file', 'folder')),
    sha256 VARCHAR NOT NULL CHECK (regexp_full_match(sha256, '[0-9a-f]{64}')),
    file_version VARCHAR,
    carrier_outcome VARCHAR,
    checkpoint_basis VARCHAR NOT NULL,
    changed_generation UBIGINT NOT NULL CHECK (changed_generation > 0),
    CHECK ((path = '.' AND parent_path IS NULL AND entry_kind = 'folder')
        OR (path <> '.' AND parent_path IS NOT NULL)),
    CHECK ((entry_kind = 'file' AND file_version IS NOT NULL AND carrier_outcome IS NOT NULL
            AND carrier_outcome IN ('staged', 'rejected'))
        OR (entry_kind = 'folder' AND file_version IS NULL AND carrier_outcome IS NULL))
);
```
---
atom_family: SPEC
atom_id: AN-S-5853
container:
  component: C211
tier: 2
context:
  template: table_ddl
  viewpoint: SWE
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5853@1
state:
  status: ready
  version: 2
  updated_at: '2026-12-29T18:57:24+00:00'
---
## Summary

Define staged Atom columns

## Purpose

Store filepath, filename, decoded YAML header, and the complete decoded Markdown body per staged carrier version. `header` is a JSON mapping with no Atom-field validation. `content` is the text after the closing YAML delimiter, not a JSON section map. Preserve repeated headings, pre-heading text, whitespace, and line endings. This table stores only successful carrier reads and envelope decodes; ingestion issues are recorded separately. Each version is visible from `valid_from` until the exclusive `valid_until`. C211 owns these rows. Template interpretation belongs downstream.

## Formal Identity

```lean
import C213

def schemaIdentity : Anechoic.Model.SchemaIdentity := ⟨"C211", "anechoic_loader.stg_atoms"⟩
```

## Formal DDL

```sql
CREATE TABLE IF NOT EXISTS anechoic_loader.stg_atoms (
    filepath VARCHAR NOT NULL,
    valid_from UBIGINT NOT NULL CHECK (valid_from > 0),
    valid_until UBIGINT CHECK (valid_until > valid_from),
    filename VARCHAR NOT NULL,
    header JSON NOT NULL CHECK (json_type(header) = 'OBJECT'),
    content VARCHAR NOT NULL CHECK (length(content) > 0),
    PRIMARY KEY (filepath, valid_from)
);
```
---
atom_family: SPEC
atom_id: AN-S-4837
concern:
  subject: Implementation Package
  path: "Model/Graph/Node//Artifact//SSOT//Realization/Structure/Package//Executable Package"
  relation: is_narrower_than
container:
  component: C9
tier: 2
context:
  template: manifest_node
  viewpoint: DOM/CONT
state:
  status: active
  version: 7
  updated_at: '2026-12-27T19:23:57Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-4837@6
---

## Summary

Declare Implementation Package

## Semantics

An Implementation Package is an Executable Package with no folder whose
name ends in `__tests` in its Project-relative folder path.

Each Implementation Package has exactly one direct executable entry file.
Its stem ends in `__shared` or `__public`.

For the Stage 1 local release, only the declared Studio root `C200`, Tools
`C205`, and Source Loaders `C203` can group child Components without an
executable entry, provided each owns neither direct executable files nor
direct endpoints. Source Loaders does not own the loader start/stop
contracts; the ANECHOIC Loader owns those contracts and their implementation.
Do not add wrappers, re-exports, or placeholders. The container starts
Engine Runtime `C201` directly; its entry is not an entry of the Studio root.
Child implementation Packages still require their own defining entries;
keep their ownership, visibility, and layer checks. If any grouping folder
owns a direct executable file or endpoint, the direct-entry rule applies to
that folder. This exception grants no import or export and covers no other
folder.

By default, a `__shared` entry is available to the parent and siblings of
its Package. An ordered sibling may import it from a lower-layer provider.
Apply explicit overrides from the applicable Manifests.

A `__public` entry is available to any importer.

## Formal Manifest

```python anechoic-edsl
# Anechoic Python eDSL

node(ImplementationPackage, ExecutablePackage)
```

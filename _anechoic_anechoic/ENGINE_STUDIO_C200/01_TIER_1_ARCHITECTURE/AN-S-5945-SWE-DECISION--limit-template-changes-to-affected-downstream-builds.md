---
atom_family: SPEC
atom_id: AN-S-5945
container:
  component: C200
tier: 1
context:
  template: decision
  viewpoint: SWE
state:
  status: active
  version: 1
  updated_at: '2026-12-30T23:28:44+00:00'
---
## Summary

Limit template changes to affected downstream builds

## Decision

Admit and publish changed Project Model and required C217 reprojection fresh. Determine downstream impact independently from each consumer's actual inputs on that committed basis, not a template name or whole Model digest alone.
For C214 bind selected Identity and revisions, applicable templates and candidate resolutions, rules, parameters, and producer settings. Do not repeat Structure calculation for a template-only change when the complete validated inputs and checked output still match.

## Details

Reuse only the Structure calculation. Bind complete inputs and checked rows to the exact Identity source paths, revisions and checked section hashes; under existing owner guards, C214 must publish and settle them on the current Model and projection basis wherever required, including the matching final projection and exact current attempt on an admitted startup path. If current publication or settlement cannot be proved, take the normal checked path; never offer old-basis Structure, an old commit or an old verdict to C215 as current evidence.
Independently bind C215 to its actual Model and Structure inputs, checked Policy/Trait and declaration inputs, and resolved imports; C214 equivalence never skips C215 checks or configured gates. Test both an unused added template and one that changes an existing resolution.
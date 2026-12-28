import LocalDatabaseTypes
import stage2_model
import model_ownership_checks

namespace Anechoic.Model.ProjectionTemplateSql
open Lean Anechoic.LocalDatabase Anechoic.Model.Stage2 Anechoic.ManifestChecks

private def catalogRow (family : String) (template : Template) : Json :=
  let scope := if template.scope == .project then "project" else "model"
  let endpoint := template_in_branch (some ⟨template.address⟩) declared_package_template.ref &&
    !template_in_branch (some ⟨template.address⟩) declared_schema_template.ref
  let formal := Json.mkObj ((template.all_sections.filter (·.startsWith "Formal ")).map fun heading =>
    let language := template.language_for heading
    (heading, Json.mkObj [("tag",toJson language.fence_tag),("name",toJson language.display_name)]))
  Json.mkObj [("family",toJson family),("token",toJson template.id),("scope",toJson scope),
    ("address",toJson template.address),("sections",toJson template.sections),("alternatives",toJson template.section_alternatives),
    ("endpoint",toJson endpoint),("fence_tag",toJson template.formal_language.fence_tag),
    ("fence_name",toJson template.formal_language.display_name),("formal",formal)]

private def currentCatalog (additions : List AtomTemplate) : List Json :=
  (templates_for .spec .project additions ++ templates_for .spec .model additions).map (catalogRow "SPEC") ++
  (templates_for .project_config .model additions).map (catalogRow "PROJECT_CONFIG")

private def specificationDefault (additions : List AtomTemplate) : Option String := do
  let selected ← default_atom_template .spec (compiled_project_config_templates ++ additions)
  return (← (templates_for .spec .project additions).find? (·.address == selected.ref.name)).id

/-- Build the exact current-token selection query from the checked Model and
    its admitted additions. Read only current-format Specification/Project
    Config carriers; do not infer retired Template tokens or rewrite sources.
    Explicit malformed selection is terminal; an unadmitted current token or
    an untemplated Project Config Draft yields the declared path issue. -/
def selectCurrentTemplates (carriers : SqlStatement) (additions : List AtomTemplate) : SqlStatement :=
  let missingConfig := (default_atom_template .project_config (compiled_project_config_templates ++ additions)).isNone
  ⟨"WITH candidates AS MATERIALIZED (SELECT path,filename,header,content,header->>'$.atom_family' AS family FROM (" ++ carriers.sql ++
    ") staged), catalog AS MATERIALIZED (SELECT j.key::BIGINT AS ordinal,j.value AS entry FROM json_each(?::JSON) j), " ++
    "defaults AS (SELECT ?::VARCHAR AS spec_token,?::BOOLEAN AS config_default_absent), " ++
    "tagged AS MATERIALIZED (SELECT path,filename,header,content,family,CASE " ++
    "WHEN json_type(header,'$.context') IS DISTINCT FROM 'OBJECT' THEN error('Expected a current Template Context object') " ++
    "WHEN json_exists(header,'$.context.template') THEN CASE WHEN json_type(header,'$.context.template')='VARCHAR' " ++
    "THEN header->>'$.context.template' ELSE error('context.template: Expected a String') END " ++
    "WHEN family='SPEC' THEN coalesce(spec_token,error('context.template: no installed Specification default')) " ++
    "WHEN family='PROJECT_CONFIG' AND config_default_absent AND json_extract_string(header,'$.state.status')='draft' THEN NULL " ++
    "ELSE error('context.template: this family requires explicit retained Template selection') END AS token " ++
    "FROM candidates CROSS JOIN defaults) " ++
    "SELECT t.*,m.entry->>'$.token' AS template_id,m.entry->>'$.address' AS template_address,m.entry->>'$.scope' AS template_scope, " ++
    "m.entry->'$.sections' AS sections,m.entry->'$.alternatives' AS section_alternatives, " ++
    "(m.entry->'$.endpoint')::BOOLEAN AS endpoint,m.entry->>'$.fence_tag' AS fence_tag,m.entry->>'$.fence_name' AS fence_name,m.entry->'$.formal' AS formal, " ++
    "CASE WHEN t.token IS NULL THEN 'Template: Missing explicit Project Config Template' " ++
    "WHEN m.entry IS NULL THEN 'Template: Template is not admitted in this scope' END AS template_issue " ++
    "FROM tagged t LEFT JOIN LATERAL (SELECT entry FROM catalog c WHERE json_extract_string(c.entry,'$.family')=t.family AND json_extract_string(c.entry,'$.token')=t.token " ++
    "ORDER BY ordinal LIMIT 1) m ON true",
    carriers.parameters ++ [.str (toJson (currentCatalog additions)).compress, toJson (specificationDefault additions), toJson missingConfig]⟩

end Anechoic.Model.ProjectionTemplateSql

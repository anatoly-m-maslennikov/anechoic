-- This test tail is appended to C217's BuildNativeProjection.lean by the
-- disposable DB check, so the fixture uses the same Model-derived shape.
open Anechoic.C217.Stage1RetainedPublication
open Anechoic.Model.Stage1RetainedRefresh

def main : List String → IO Unit
  | [mode, request] => do
    let (columns, _, templates) ← IO.ofExcept (projectionShape true effective_project_templates)
    let input ← IO.ofExcept (Json.parse (← IO.FS.readFile request))
    let args ← IO.ofExcept (fromJson? (α := List String) input)
    let [oldTable, oldView, newTable, newView, viewDDL, templateRows, projectPath,
        canonical, canonicalArtifact, model, artifact, job] := args
      | throw (IO.userError "Expected exact fixture startup inputs")
    let scope : RuntimeScope := ⟨"project", "runtime", "instance"⟩
    let selected : Selection := ⟨scope, "foreground", "foreground-gen", "startup",
      "database", "storage", "server", canonical, canonicalArtifact, model⟩
    let checked : CheckedRefresh := ⟨⟨oldTable, oldView⟩, ⟨newTable, newView⟩, viewDDL,
      templateRows, projectPath, columns, (templates.flatMap (·.column_headings)).eraseDups,
      effective_project_templates⟩
    if mode == "lower" then
      let statements ← IO.ofExcept (publishStartupRefresh selected job artifact checked)
      let delta ← IO.ofExcept (Anechoic.C217.Stage1ProjectionPlan.artifactPayload
        columns templates effective_project_templates viewDDL)
      IO.println (Json.mkObj [("ddl", statementJson startupRefreshDDL),
        ("refresh", toJson (statements.map statementJson)), ("delta", delta)]).compress
    else
      if (publishStartupRefresh selected job artifact checked).isOk then
        throw (IO.userError "Malformed or unchanged startup was not refused")
  | _ => throw (IO.userError "Expected mode and fixture request")

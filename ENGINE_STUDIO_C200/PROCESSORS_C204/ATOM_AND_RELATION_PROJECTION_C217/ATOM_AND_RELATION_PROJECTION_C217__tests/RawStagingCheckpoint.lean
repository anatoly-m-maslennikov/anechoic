import Stage1ProjectionPlan
import Stage1RawPublicationPlan

open Lean Anechoic.LocalDatabase Anechoic.C217.Stage1ProjectionPlan

private def carriers : SqlStatement := ⟨"SELECT path,filename,header,content FROM staged", []⟩
private def root : SqlStatement := ⟨"SELECT path,id,parent FROM issued_root", []⟩
private def roster : SqlStatement := ⟨"SELECT path,id,parent FROM admitted_roster", []⟩

private def columns : List Anechoic.AtomPublication.Schema.Column :=
  [⟨["Header", "Identity", "ID"], .text, false, false⟩, ⟨["Header", "Revision", "version"], .version, false, false⟩,
   ⟨["Header", "Carrier", "File", "Path"], .text, false, false⟩, ⟨["Content", "Summary"], .text, false, false⟩]

private def encode (statement : SqlStatement) : Json :=
  Json.mkObj [("sql", .str statement.sql), ("parameters", toJson statement.parameters)]

private def plan (target : Nat) (prior : Option Nat) : IO Json := do
  let n := toString target
  let basis : Anechoic.C217.Stage1RawPublicationPlan.Claim :=
    ⟨"p", "db", String.ofList (List.replicate 64 'a'), "runtime", "instance", "writer",
      "publish-" ++ n, "tx-" ++ n, target, prior⟩
  let issued : Anechoic.C217.Stage1RawPublicationPlan.Target :=
    ⟨basis, "stage-" ++ n, "g" ++ n, "/project/project.md"⟩
  match Anechoic.C217.Stage1RawPublicationPlan.checkedProgram columns ["Summary"] [] issued with
  | .ok statements => pure (toJson (statements.map encode))
  | .error err => throw (IO.userError err)

def main : IO Unit := do
  let statements := [("roster", refreshRawRoster carriers root),
    ("verdicts", refreshVerdicts carriers roster [] true), ("legacy", refreshVerdicts carriers roster [])]
  let artifact ← IO.ofExcept (Anechoic.C217.Stage1RawPublicationPlan.artifactPayload columns ["Summary"] [])
  IO.println <| (Json.mkObj ((statements.map fun (name, statement) => (name, encode statement)) ++
    [("mrt_ddl", .str (Anechoic.AtomPublication.Schema.create_table columns)),
      ("first", ← plan 1 none), ("next", ← plan 2 (some 1)), ("skip", ← plan 3 (some 1)),
      ("migrated", ← plan 8 none), ("artifact", artifact)])).compress

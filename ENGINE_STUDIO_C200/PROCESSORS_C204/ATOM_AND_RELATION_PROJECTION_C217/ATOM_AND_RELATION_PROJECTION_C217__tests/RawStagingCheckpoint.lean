import Stage1ProjectionPlan

open Lean Anechoic.LocalDatabase Anechoic.C217.Stage1ProjectionPlan

private def carriers : SqlStatement := ⟨"SELECT path,filename,header,content FROM staged", []⟩
private def root : SqlStatement := ⟨"SELECT path,id,parent FROM issued_root", []⟩
private def roster : SqlStatement := ⟨"SELECT path,id,parent FROM admitted_roster", []⟩

def main : IO Unit := do
  let statements := [("roster", refreshRawRoster carriers root),
    ("verdicts", refreshVerdicts carriers roster [] true), ("legacy", refreshVerdicts carriers roster [])]
  IO.println <| (Json.mkObj (statements.map fun (name, statement) =>
    (name, Json.mkObj [("sql", .str statement.sql), ("parameters", toJson statement.parameters)]))).compress

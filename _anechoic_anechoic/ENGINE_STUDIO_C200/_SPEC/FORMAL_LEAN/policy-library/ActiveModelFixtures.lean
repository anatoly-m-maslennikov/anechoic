import ActiveModelPolicy

namespace ActiveModelFixtures

open Lean FormalSpec ActiveEP25 ActiveModelPolicy Anechoic.LocalDatabase

def previousModel := String.ofList (List.replicate 64 'a')
def previousArtifact := String.ofList (List.replicate 64 'b')
def replacementModel := String.ofList (List.replicate 64 'c')
def replacementArtifact := String.ofList (List.replicate 64 'd')

def database : DatabasePath := ⟨"/project.db"⟩
def writer : Connection .rw := ⟨database, "server", "writer"⟩
def prepared : PreparedModelAttempt :=
  ⟨writer, database, ⟨⟨"project", "runtime", "instance-7"⟩, "load-8", "generation-9", "startup",
    "db", "storage", "server", previousModel, previousArtifact⟩, "attempt-10",
    "{\"atom\":\"example@4\",\"module\":\"DeclaredModule\",\"template\":\"model\",\"formal\":\"def x := 1\"}",
    "canonical-layout", "[{}]", "resolved-templates"⟩

def pendingTx := "attempt-10/pending"
def finalTx := "attempt-10/model"

def applied : SqlStatement := ⟨"INSERT INTO canon.ops_model_applied VALUES (?)", [.str "applied"]⟩
def modelWrite : SqlStatement := ⟨"INSERT INTO canon.mrt_model VALUES (?)", [.str replacementModel]⟩
def templatesWrite : SqlStatement := ⟨"INSERT INTO canon.mrt_resolved_templates VALUES (?)", [.str "templates"]⟩

def candidate (changed : Bool) : CompiledStartupModel :=
  ⟨if changed then replacementModel else previousModel, [applied]⟩

def replacement : PreparedModelReplacement := ⟨replacementArtifact, [modelWrite, templatesWrite]⟩

def includes (value part : String) : Bool := (value.splitOn part).length > 1

def statementMatches (a b : SqlStatement) : Bool := a.sql == b.sql && a.parameters == b.parameters

def expectedBasis : String := (Json.mkObj [
  ("foreground_attempt", .str "load-8"), ("generation", .str "generation-9"),
  ("canonical_model", .str previousModel), ("canonical_artifact", .str previousArtifact),
  ("compiler", Json.mkObj [("atom", .str "example@4"), ("module", .str "DeclaredModule"),
    ("template", .str "model"), ("formal", .str "def x := 1")])]).compress

def attemptKey : List Json := [.str "instance-7", .str "attempt-10", .str expectedBasis]

def expectedGuard (request : TransactionRequest) : Bool :=
  request.connection == writer && statementMatches request.first (startupGuard prepared) &&
    includes request.first.sql "anechoic_loader.stg_ops_load_attempts" &&
    includes request.first.sql "generation_no=(SELECT max(generation_no)" &&
    includes request.first.sql "atom_processor.mrt_atoms" &&
    includes request.first.sql "atom_processor.ops_parse_atom_issues" &&
    includes request.first.sql "roster = ? AND templates = ?"

def checksPending (request : TransactionRequest) : Bool :=
  request.transaction_id == pendingTx && expectedGuard request && match request.rest with
  | [insert] => insert.sql.startsWith "INSERT INTO canon.ops_model_attempts(instance_id,attempt_id,processor,input_basis,status)" &&
    includes insert.sql "VALUES (?,?,'model',?::JSON,'pending')" && insert.parameters == attemptKey
  | _ => false

def checksSettlement (changed : Bool) (request : TransactionRequest) : Bool :=
  let writes := if changed then [modelWrite, templatesWrite, applied] else [applied]
  let model := if changed then replacementModel else previousModel
  let artifact := if changed then replacementArtifact else previousArtifact
  let exactPending := " WHERE instance_id=? AND attempt_id=? AND processor='model' AND status='pending' AND input_basis::VARCHAR=?"
  request.transaction_id == finalTx && expectedGuard request &&
    match request.rest.head?, request.rest.getLast? with
    | some check, some finish =>
      check.sql.endsWith ("FROM canon.ops_model_attempts" ++ exactPending) && check.parameters == attemptKey &&
      includes finish.sql "UPDATE canon.ops_model_attempts SET status='committed'" &&
      includes finish.sql ("result_model_sha256=?,result_artifact_sha256=?" ++ exactPending) &&
      includes finish.sql "RETURNING attempt_id" &&
      finish.parameters == ([.str model, .str artifact] ++ attemptKey) &&
      ((request.rest.drop 1).dropLast.zip writes).all (fun (a, b) => statementMatches a b) &&
      request.rest.length == writes.length + 2
    | _, _ => false

end ActiveModelFixtures

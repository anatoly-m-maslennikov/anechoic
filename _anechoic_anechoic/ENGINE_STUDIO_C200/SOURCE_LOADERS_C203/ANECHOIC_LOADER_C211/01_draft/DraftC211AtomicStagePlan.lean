import AnechoicLoadSolution
import DraftC211ForegroundCompletion

namespace Anechoic.AnechoicLoad.AtomicReview
open Lean LocalDatabase Foreground
open Anechoic.Programmatic (RuntimeScope WatcherAdmission ChangeEffect withinRoots)
open Anechoic.Programmatic.Endpoint (LoaderBatch)

/-- Owner-local observation basis of the resident C211 registration. -/
structure AtomicWatcherAdmission where
  watcher : WatcherAdmission
  projectDeclaration : Option String

def admitsAtomicLoad (database : ProjectDatabase) (admitted : AtomicWatcherAdmission) (request : LoadRequest) : Bool :=
  let watcher := admitted.watcher
  let roots := watcher.roots .anechoic
  let exact := admitted.projectDeclaration
  let batch := request.batch
  let directories := batch.coveredPaths.filter (fun path => some path != exact)
  let declared := batch.coveredPaths.any (fun path => exact == some path)
  !request.attempt_id.trimAscii.isEmpty && !batch.generation.trimAscii.isEmpty &&
    batch.previousGeneration != some batch.generation && batch.basis.isNone &&
    (batch.phase == .foreground || batch.phase == .continuous) &&
    ((batch.phase == .foreground) == batch.previousGeneration.isNone) &&
    batch.scope == database.scope && batch.scope == watcher.scope && batch.watcher == watcher.id &&
    (if batch.phase == .foreground then batch.coveredPaths == roots ++ exact.toList
      else batch.coveredPaths.all (fun path => exact == some path || withinRoots roots path)) &&
    (batch.observedEffects.flatMap ChangeEffect.paths).all (fun path =>
      (declared && exact == some path) || withinRoots directories path)

private def attempts := "anechoic_loader.stg_ops_load_attempts"
private def pin := "temp.main.c211_attempt_generation"
private def serial := "(SELECT number FROM " ++ pin ++ ")"

def allocate (attempt : String) (previous : Option String) (foreground : Bool) : SqlStatement :=
  ⟨"CREATE TEMP TABLE c211_attempt_generation AS " ++
    "SELECT CASE WHEN EXISTS (SELECT 1 FROM " ++ attempts ++ " WHERE attempt_id=? AND status='started') " ++
    "AND ((?::BOOLEAN AND ?::VARCHAR IS NULL) OR (NOT ?::BOOLEAN AND ?::VARCHAR = " ++
    "(SELECT generation FROM " ++ attempts ++ " WHERE status='done' ORDER BY generation_no DESC LIMIT 1))) " ++
    "THEN (SELECT coalesce(max(generation_no),0)+1 FROM " ++ attempts ++ ") " ++
    "ELSE error('Invalid staged generation or predecessor') END AS number;",
    [toJson attempt, toJson foreground, toJson previous, toJson foreground, toJson previous]⟩

def finish (attempt generation : String) : SqlStatement :=
  ⟨"WITH completed AS (UPDATE " ++ attempts ++ " SET status='done',generation=?,generation_no=" ++ serial ++
    ",retained=true WHERE status='started' AND attempt_id=? RETURNING attempt_id) " ++
    "SELECT CASE WHEN count(*)=1 THEN true ELSE error('Invalid staged attempt completion') END FROM completed;",
    [toJson generation, toJson attempt]⟩

def dropPin : SqlStatement := ⟨"DROP TABLE " ++ pin ++ ";", []⟩

def versionWrites (foreground : Bool) (rows : Json) : List SqlStatement :=
  [⟨"CREATE TEMP TABLE c211_capture AS SELECT filepath, filename, " ++
      "coalesce(header, 'null'::JSON) AS header, coalesce(content, 'null'::JSON) AS content FROM " ++
      "(SELECT unnest(carrier) FROM (SELECT unnest(json_transform_strict(?::JSON, " ++
      "'[{\"filepath\":\"VARCHAR\",\"filename\":\"VARCHAR\",\"header\":\"JSON\",\"content\":\"JSON\"}]')) AS carrier));",
      [toJson rows.compress]⟩,
   ⟨"UPDATE anechoic_loader.stg_atoms AS old SET valid_until = " ++ serial ++
      " WHERE old.valid_until IS NULL AND (EXISTS " ++
      "(SELECT 1 FROM temp.main.c211_capture AS captured WHERE captured.filepath = old.filepath " ++
      "AND (captured.filename IS DISTINCT FROM old.filename OR captured.header IS DISTINCT FROM old.header " ++
      "OR captured.content IS DISTINCT FROM old.content)) OR " ++
      "(?::BOOLEAN AND NOT EXISTS (SELECT 1 FROM temp.main.c211_capture AS captured WHERE captured.filepath = old.filepath)));",
      [toJson foreground]⟩,
   ⟨"INSERT INTO anechoic_loader.stg_atoms (filepath, valid_from, filename, header, content) " ++
      "SELECT captured.filepath, " ++ serial ++ ", captured.filename, captured.header, captured.content " ++
      "FROM temp.main.c211_capture AS captured WHERE captured.filename IS NOT NULL AND NOT EXISTS (" ++
      "SELECT 1 FROM anechoic_loader.stg_atoms AS prior WHERE prior.filepath = captured.filepath AND prior.valid_until IS NULL);", []⟩,
   ⟨"DROP TABLE temp.main.c211_capture;", []⟩]

structure ProjectionStatements where
  body : List SqlStatement
  result : SqlStatement

private def plan (writer : Connection .rw) (attempt generation model artifact : String)
    (previous : Option String) (startup : Option StartupBinding) (rows : Json)
    (issues : List SqlStatement) (projection : ProjectionStatements) : TransactionRequest :=
  let completion := match startup with
    | some marker => [guardedFinish marker attempt generation model artifact projection.result]
    | none => [projection.result, finish attempt generation]
  ⟨writer, attempt ++ "/stage", allocate attempt previous startup.isSome,
    versionWrites startup.isSome rows ++ issues ++ projection.body ++ completion ++ [dropPin]⟩

theorem completion_after_projection (writer : Connection .rw) (attempt generation model artifact : String)
    (startup : StartupBinding) (rows : Json) (issues : List SqlStatement) (projection : ProjectionStatements) :
    let tx := plan writer attempt generation model artifact none (some startup) rows issues projection
    tx.first = allocate attempt none true ∧
    tx.rest = versionWrites true rows ++ issues ++ projection.body ++
      [guardedFinish startup attempt generation model artifact projection.result, dropPin] := by
  simp [plan, List.append_assoc]

private def stage_carriers (changes : List CapturedChange) : Json :=
  let captures := changes.foldl (init := ({} : Std.HashMap String CarrierCapture)) fun rows item =>
    let rows := match item.change with
      | .renamed from_path _ => rows.insert from_path (.removed from_path)
      | _ => rows
    let path := match item.carrier with
      | .parsed row => row.filepath
      | .malformed issue => issue.filepath
      | .removed path => path
    rows.insert path item.carrier
  toJson (captures.toList.map fun (path, capture) =>
    let staged := match capture with
      | .parsed row => [("filename", toJson row.filename), ("header", row.header), ("content", row.content)]
      | _ => [("filename", .null), ("header", .null), ("content", .null)]
    Json.mkObj (("filepath", toJson path) :: staged))

private def ingestion_statements (attempt_id : String) (changes : List CapturedChange) :
    List LocalDatabase.SqlStatement :=
  changes.filterMap fun change =>
    match change.carrier with
    | .malformed issue => some ⟨"INSERT INTO anechoic_loader.stg_ops_ingestion_issues_atoms " ++
        "(attempt_id, filename, filepath, code, message) VALUES (?, ?, ?, ?, ?);",
      [toJson attempt_id, toJson issue.filename, toJson issue.filepath, toJson issue.code, toJson issue.message]⟩
    | _ => none

structure CheckedProjectionBasis where
  scope : RuntimeScope
  database : DatabasePath
  attempt : String
  generation : String
  model : String
  artifact : String
  writes : ProjectionStatements
  startup : Option StartupBinding

def CheckedProjectionBasis.matches (projection : CheckedProjectionBasis) (database : ProjectDatabase)
    (request : LoadRequest) : Bool :=
  let batch := request.batch
  projection.scope == batch.scope && projection.scope == database.scope &&
    projection.database == database.writer.database && projection.attempt == request.attempt_id &&
    projection.generation == batch.generation && !projection.model.isEmpty && !projection.artifact.isEmpty &&
    (batch.phase == .foreground) == projection.startup.isSome &&
    (projection.startup.all (·.matches database))

def prepareCapture (database : ProjectDatabase) (request : LoadRequest)
    (changes : List CapturedChange) (projection : CheckedProjectionBasis) : Except String TransactionRequest := do
  let batch := request.batch
  unless projection.matches database request do
    throw "C217 projection basis does not match the admitted C211 attempt"
  return plan database.writer request.attempt_id batch.generation projection.model projection.artifact
    batch.previousGeneration projection.startup (stage_carriers changes)
    (ingestion_statements request.attempt_id changes) projection.writes

structure IssuedLoad where
  private mk ::
  projection : CheckedProjectionBasis
  transaction : TransactionRequest
  checkedIndex : Nat
  batch : LoaderBatch
  issue_paths : List String

structure AtomicLoadReceipt where
  private mk ::
  scope : RuntimeScope
  attempt : String
  generation : String
  model : String
  artifact : String
  commit : CommitReceipt
  batch : LoaderBatch
  issue_paths : List String

inductive AtomicLoadFailure where
  | database (error : FormalSpec.CallError Fault)
  | unmatched_settlement (transaction : String)
  | incomplete_projection (transaction : String)

def issueCapture (database : ProjectDatabase) (request : LoadRequest)
    (changes : List CapturedChange) (projection : CheckedProjectionBasis) : Except String IssuedLoad := do
  let tx ← prepareCapture database request changes projection
  let issues := (changes.filterMap fun entry => match entry.carrier with
    | .malformed issue => some issue.filepath
    | _ => none).eraseDups
  let checkedIndex := tx.rest.length - (if projection.startup.isSome then 1 else 2)
  return ⟨projection, tx, checkedIndex, request.batch, issues⟩

private def coverageMatches (p : CheckedProjectionBasis) (rows : QueryRows) : Bool :=
  rows.columns.map (·.name) == ["attempt", "generation", "model", "artifact", "coverage_ok"] &&
    rows.rows == [[toJson p.attempt, toJson p.generation, toJson p.model, toJson p.artifact, toJson true]]

def confirmCapture (issued : IssuedLoad) (observation : TransactionObservation) :
    Except AtomicLoadFailure AtomicLoadReceipt := do
  let transaction := issued.transaction.transaction_id
  let commit ← match classify_transaction issued.transaction observation with
    | some (.ok commit) =>
      if commit.commit_id.trimAscii.isEmpty then throw (.unmatched_settlement transaction) else pure commit
    | some (.error error) => throw (.database error)
    | none => throw (.unmatched_settlement transaction)
  let .committed _ results := observation | throw (.unmatched_settlement transaction)
  let p := issued.projection
  unless results.length == issued.transaction.rest.length + 1 do
    throw (.incomplete_projection transaction)
  match results[issued.checkedIndex]? with
  | some (some checked) =>
    if coverageMatches p checked then
      return ⟨p.scope, p.attempt, p.generation, p.model, p.artifact, commit, issued.batch, issued.issue_paths⟩
    else throw (.incomplete_projection transaction)
  | _ => throw (.incomplete_projection transaction)

structure AtomicLoadPorts where
  loader : LoadPorts
  observe : TransactionRequest → String × TransactionObservation

def solution_type (contract : FormalSpec.Api.ApcContract AnechoicLoad.access) : Type :=
  ProjectDatabase → AtomicWatcherAdmission → AtomicLoadPorts → CheckedProjectionBasis → String →
    contract.input.parameters → contract.output

end Anechoic.AnechoicLoad.AtomicReview

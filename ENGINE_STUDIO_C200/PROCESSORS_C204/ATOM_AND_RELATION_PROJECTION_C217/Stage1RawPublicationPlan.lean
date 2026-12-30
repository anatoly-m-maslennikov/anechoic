import Stage1ProjectionPlan

namespace Anechoic.C217.Stage1RawPublicationPlan

open Lean Anechoic.Model Anechoic.AtomPublication Anechoic.LocalDatabase
open Anechoic.Model.ProjectionMaintenanceSql Anechoic.Model.ProjectionContainmentSql
open Anechoic.C217.Stage1ProjectionPlan (refreshRawRoster refreshVerdicts)
open Anechoic.C217.Stage1PublicationSql

/-- Assembled by the publication owner from the admitted Project and the
    independently issued dispatch claim, not from carrier bytes. -/
structure Claim where
  project : String
  database : String
  publicationBasis : String
  runtime : String
  instanceId : String
  writer : String
  invocation : String
  transaction : String
  target : Nat
  predecessor : Option Nat

structure Target where
  claim : Claim
  stagedAttempt : String
  stagedGeneration : String
  declarationPath : String

private def claimed (claim : Claim) : List Json :=
  [toJson claim.project, toJson claim.database, toJson claim.publicationBasis,
   toJson claim.runtime, toJson claim.instanceId, toJson claim.writer,
   toJson claim.invocation, toJson claim.transaction, toJson claim.target, toJson claim.predecessor]

private def claimPredicate : String :=
  "project_id=? AND database_id=? AND publication_basis_sha256=? AND runtime_id=? AND instance_id=? " ++
  "AND writer_binding=? AND invocation_id=? AND transaction_id=? AND generation_no=? " ++
  "AND predecessor_no IS NOT DISTINCT FROM ?::UBIGINT AND settlement='dispatching'"

private structure Inputs where
  claim : List Json
  cursorBasis : List Json
  staged : List Json
  declarationPath : Json

private def pin (bound : Inputs) : SqlStatement :=
  ⟨"CREATE TEMP TABLE c217_raw_pin AS WITH claim AS MATERIALIZED (SELECT generation_no,predecessor_no " ++
    "FROM atom_processor.ops_publication_commits WHERE " ++ claimPredicate ++ "), " ++
    "staged AS MATERIALIZED (SELECT generation_no FROM anechoic_loader.stg_ops_load_attempts " ++
    "WHERE attempt_id=? AND generation=? AND generation_no=? AND status='done' AND retained), " ++
    "cursor AS (SELECT max(generation_no) FILTER (WHERE settlement='committed') AS prior, " ++
    "count(*) FILTER (WHERE settlement IN ('issued','dispatching')) AS unresolved FROM atom_processor.ops_publication_commits " ++
    "WHERE project_id=? AND database_id=? AND publication_basis_sha256=?), " ++
    "pending AS (SELECT min(s.generation_no) AS next FROM anechoic_loader.stg_ops_load_attempts s, cursor c " ++
    "WHERE s.status='done' AND s.retained AND s.generation_no>c.prior) " ++
    "SELECT CASE WHEN cursor.unresolved=1 AND (SELECT count(*) FROM claim)=1 AND (SELECT count(*) FROM staged)=1 AND " ++
    "(SELECT predecessor_no FROM claim) IS NOT DISTINCT FROM cursor.prior AND " ++
    "(CASE WHEN cursor.prior IS NULL THEN " ++
    "NOT EXISTS (SELECT 1 FROM atom_processor.int_parsed_atoms) AND " ++
    "NOT EXISTS (SELECT 1 FROM atom_processor.int_parsed_atom_relations) AND " ++
    "NOT EXISTS (SELECT 1 FROM atom_processor.ops_parse_atom_issues) AND " ++
    "NOT EXISTS (SELECT 1 FROM atom_processor.mrt_atoms) " ++
    "ELSE pending.next=cursor.prior+1 AND pending.next=(SELECT generation_no FROM staged) END) " ++
    "THEN (SELECT generation_no FROM staged) ELSE error('Invalid C217 publication claim or staged generation') END AS number, " ++
    "cursor.prior AS predecessor FROM cursor,pending;",
    bound.claim ++ bound.staged ++ bound.cursorBasis⟩

private def carriersAt (cursor : Bool) : SqlStatement :=
  let n := if cursor then "g.predecessor" else "g.number"
  ⟨"SELECT s.filepath AS path,s.filename,s.header,s.content FROM anechoic_loader.stg_atoms s " ++
    "JOIN temp.main.c217_raw_pin g ON s.valid_from <= " ++ n ++
    " AND (s.valid_until IS NULL OR s.valid_until > " ++ n ++ ")", []⟩

private def seed : SqlStatement :=
  ⟨"SELECT s.filepath AS path FROM anechoic_loader.stg_atoms s,temp.main.c217_raw_pin g WHERE " ++
    "(g.predecessor IS NULL AND s.valid_from<=g.number AND (s.valid_until IS NULL OR s.valid_until>g.number)) OR " ++
    "(g.predecessor IS NOT NULL AND (s.valid_from=g.number OR s.valid_until=g.number))", []⟩

private def finish (claim : List Json) : SqlStatement :=
  ⟨"WITH settled AS (UPDATE atom_processor.ops_publication_commits SET settlement='committed' WHERE " ++
    claimPredicate ++ " RETURNING generation_no) SELECT CASE WHEN count(*)=1 THEN true " ++
    "ELSE error('Expected one C217 publication commit marker') END AS published,first(generation_no) AS generation_no FROM settled;",
    claim⟩

private def temporary (name : String) (query : SqlStatement) : SqlStatement :=
  ⟨"CREATE TEMP TABLE " ++ name ++ " AS " ++ query.sql, query.parameters⟩

/-- The publication owner submits these statements as one native write.
    Every read uses the pinned generation. It never writes STG and only
    advances its journal after verdict and publication coverage checks. -/
private def lower (columns : List Schema.Column) (headings : List String)
    (additions : List AtomTemplate) (bound : Inputs) : Except String (List SqlStatement) := do
  let current := carriersAt false
  let prior := carriersAt true
  let root : SqlStatement := ⟨"SELECT ?::VARCHAR AS path,'C00'::VARCHAR AS id,NULL::VARCHAR AS parent", [bound.declarationPath]⟩
  let roster : SqlStatement := ⟨"SELECT * FROM temp.main.c217_raw_roster", []⟩
  let paths : SqlStatement := ⟨"SELECT path FROM temp.main.c217_raw_affected", []⟩
  let affected := expandAffectedPaths seed
    (containmentEdges (refreshRawRoster prior root) (normalizedContainmentReferences prior))
    (containmentEdges roster (normalizedContainmentReferences current))
  let candidates : SqlStatement := ⟨"SELECT s.* FROM (" ++ current.sql ++ ") s JOIN temp.main.c217_raw_affected p USING(path)", []⟩
  let verdicts : SqlStatement := ⟨"SELECT * FROM temp.main.c217_raw_verdicts", []⟩
  let outcomes : SqlStatement := ⟨"SELECT path,CASE WHEN family='TKT' THEN 'outside_projection' " ++
    "WHEN message IS NOT NULL THEN 'instance_invalid' END AS code,message FROM temp.main.c217_raw_verdicts", []⟩
  let mrt ← publishMrt columns verdicts
  return [pin bound, temporary "c217_raw_roster" (refreshRawRoster current root),
    requireRootedRoster roster bound.declarationPath "C00", temporary "c217_raw_affected" affected,
    removePriorProjection paths, temporary "c217_raw_verdicts" (refreshVerdicts candidates roster additions true),
    requireExactOutcomeCoverage ⟨"SELECT path FROM (" ++ candidates.sql ++ ") raw_affected", []⟩ outcomes,
    publishIntermediate verdicts headings, mrt,
    ⟨"DROP TABLE temp.main.c217_raw_verdicts;", []⟩, ⟨"DROP TABLE temp.main.c217_raw_affected;", []⟩,
    ⟨"DROP TABLE temp.main.c217_raw_roster;", []⟩, ⟨"DROP TABLE temp.main.c217_raw_pin;", []⟩, finish bound.claim]

def checkedProgram (columns : List Schema.Column) (headings : List String)
    (additions : List AtomTemplate) (target : Target) : Except String (List SqlStatement) :=
  let c := target.claim
  lower columns headings additions ⟨claimed c, [toJson c.project, toJson c.database, toJson c.publicationBasis],
    [toJson target.stagedAttempt, toJson target.stagedGeneration, toJson c.target], toJson target.declarationPath⟩

/-- Compile once against the checked layout and bind only values at dispatch. -/
def artifactPayload (columns : List Schema.Column) (headings : List String)
    (additions : List AtomTemplate) : Except String Json := do
  let bind := fun name => Json.mkObj [("bind", .str name)]
  let basis := ["project", "database", "publication_basis"].map bind
  let identity := ["runtime", "instance", "writer", "invocation", "transaction", "target", "predecessor"].map bind
  let plan ← lower columns headings additions ⟨basis ++ identity, basis,
    ["stage_attempt", "stage_generation", "target"].map bind, bind "declaration_path"⟩
  return Json.mkObj [("version", toJson (1 : Nat)), ("statements", toJson (plan.map fun row =>
    Json.mkObj [("sql", .str row.sql), ("parameters", toJson row.parameters)]))]

end Anechoic.C217.Stage1RawPublicationPlan

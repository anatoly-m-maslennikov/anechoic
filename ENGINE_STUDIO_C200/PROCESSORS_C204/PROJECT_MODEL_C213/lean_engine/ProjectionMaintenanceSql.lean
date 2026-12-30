import LocalDatabaseTypes

namespace Anechoic.Model.ProjectionMaintenanceSql
open Anechoic.LocalDatabase

/-- Both sides of the direct delta. Closed intervals contribute their old
    paths even when no current row exists. A move contributes both paths; an
    unchanged capture contributes neither. Dependency expansion consumes this
    seed along with the predecessor and current graph. -/
def directDeltaPaths : SqlStatement :=
  ⟨"SELECT s.filepath AS path FROM anechoic_loader.stg_atoms s " ++
    "JOIN temp.main.c211_attempt_generation g ON s.valid_from = g.number " ++
    "UNION SELECT s.filepath AS path FROM anechoic_loader.stg_atoms s " ++
    "JOIN temp.main.c211_attempt_generation g ON s.valid_until = g.number", []⟩

inductive StagedBasis where
  | predecessor
  | current

/-- Select raw carriers before any Template or Relation interpretation. The
    current interval is half-open; the prior view includes intervals that
    close at this generation, but excludes intervals that start here. -/
def stagedCarriers (basis : StagedBasis) : SqlStatement :=
  let interval := match basis with
    | .predecessor => "s.valid_from < g.number AND (s.valid_until IS NULL OR s.valid_until >= g.number)"
    | .current => "s.valid_from <= g.number AND (s.valid_until IS NULL OR s.valid_until > g.number)"
  ⟨"SELECT s.filepath AS path, s.filename, s.header, s.content FROM anechoic_loader.stg_atoms s " ++
    "JOIN temp.main.c211_attempt_generation g ON " ++ interval, []⟩

/-- Each checked graph emits `(prerequisite_path, dependent_path)` for the
    admitted Project. Walk each version without joining across versions,
    then combine affected paths. Set recursion terminates on repeated paths;
    it does not replace the validator's checks on the graphs themselves. -/
def expandAffectedPaths (seed predecessorEdges currentEdges : SqlStatement) : SqlStatement :=
  ⟨"WITH RECURSIVE seed AS MATERIALIZED (" ++ seed.sql ++ "), " ++
    "edges AS MATERIALIZED (SELECT 0 AS basis, prerequisite_path, dependent_path FROM (" ++
    predecessorEdges.sql ++ ") predecessor UNION ALL SELECT 1 AS basis, prerequisite_path, dependent_path FROM (" ++
    currentEdges.sql ++ ") current_edges), closure(basis, path) AS (" ++
    "SELECT b.basis, s.path FROM seed s CROSS JOIN (VALUES (0), (1)) b(basis) " ++
    "UNION SELECT c.basis, e.dependent_path FROM closure c JOIN edges e " ++
    "ON e.basis = c.basis AND e.prerequisite_path = c.path) SELECT DISTINCT path FROM closure",
    seed.parameters ++ predecessorEdges.parameters ++ currentEdges.parameters⟩

def affectedDeltaPaths (predecessorEdges currentEdges : SqlStatement) : SqlStatement :=
  expandAffectedPaths directDeltaPaths predecessorEdges currentEdges

/-- The build supplies the checked affected-path query, including retained
    dependents. It reads staging and its pinned basis, not the targets below.
    This step removes prior results; validation and new writes follow in the
    same native transaction. The path set is materialized once, not stored. -/
def removePriorProjection (affectedPaths : SqlStatement) : SqlStatement :=
  ⟨"WITH affected AS MATERIALIZED (" ++ affectedPaths.sql ++ "), " ++
    "checked AS MATERIALIZED (SELECT CASE WHEN count(*)=count(DISTINCT path) " ++
    "AND coalesce(bool_and(length(path)>0), true) THEN true " ++
    "ELSE error('Invalid C217 affected path set') END AS complete FROM affected), " ++
    "prior AS MATERIALIZED (SELECT a.id,a.version FROM atom_processor.int_parsed_atoms a " ++
    "JOIN affected p ON p.path=a.path), " ++
    "relations AS MATERIALIZED (DELETE FROM atom_processor.int_parsed_atom_relations r " ++
    "USING prior a WHERE r.source=a.id AND r.source_version=a.version RETURNING r.source), " ++
    "atoms AS MATERIALIZED (DELETE FROM atom_processor.int_parsed_atoms a " ++
    "USING prior p WHERE a.id=p.id AND a.version=p.version RETURNING a.id), " ++
    "issues AS MATERIALIZED (DELETE FROM atom_processor.ops_parse_atom_issues i " ++
    "USING affected p WHERE i.path=p.path RETURNING i.path), " ++
    "published AS MATERIALIZED (DELETE FROM atom_processor.mrt_atoms m " ++
    "USING affected p WHERE m.\"Header.Carrier.File.Path\"=p.path RETURNING 1) " ++
    "SELECT complete, (SELECT count(*) FROM relations) AS relations, " ++
    "(SELECT count(*) FROM atoms) AS atoms, (SELECT count(*) FROM issues) AS issues, " ++
    "(SELECT count(*) FROM published) AS published FROM checked;", affectedPaths.parameters⟩

/-- Guard the transaction-local materialized verdicts before publishing them.
    `candidatePaths` enumerates current affected carriers (not removed paths).
    `verdictRows` reads those verdicts as `(path, code, message)`: both
    diagnostic columns are null for acceptance, both populated for rejection.
    Check membership and multiplicity, not only total row count. -/
def requireExactOutcomeCoverage (candidatePaths verdictRows : SqlStatement) : SqlStatement :=
  ⟨"WITH candidates AS MATERIALIZED (" ++ candidatePaths.sql ++ "), verdicts AS MATERIALIZED (" ++ verdictRows.sql ++
    "), counts AS (SELECT path, sum(candidates) AS expected, sum(verdicts) AS actual, bool_and(well_formed) AS valid " ++
    "FROM (SELECT path, 1 AS candidates, 0 AS verdicts, true AS well_formed FROM candidates UNION ALL " ++
    "SELECT path, 0, 1, CASE WHEN code IS NULL THEN message IS NULL ELSE " ++
    "message IS NOT NULL AND length(trim(code))>0 AND length(trim(message))>0 END FROM verdicts) tally GROUP BY path) " ++
    "SELECT CASE WHEN EXISTS (SELECT 1 FROM counts WHERE path IS NULL OR path='' OR expected<>1 OR actual<>1 OR NOT valid) " ++
    "THEN error('Incomplete C217 projection outcome coverage') ELSE true END AS coverage_ok", candidatePaths.parameters ++ verdictRows.parameters⟩

end Anechoic.Model.ProjectionMaintenanceSql

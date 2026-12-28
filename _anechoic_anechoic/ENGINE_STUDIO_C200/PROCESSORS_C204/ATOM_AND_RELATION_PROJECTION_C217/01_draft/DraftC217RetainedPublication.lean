import DraftC217RetainedRefresh
import Stage1ProjectionPlan

namespace Anechoic.C217.Stage1RetainedPublication

open Lean (Json)
open Anechoic.AtomPublication Anechoic.LocalDatabase Anechoic.Model
open Anechoic.Model.Stage1RetainedRefresh
open Anechoic.Model.ProjectionContainmentSql (requireRootedRoster)
open Stage1ProjectionPlan (refreshRoster refreshVerdicts)
open Stage1PublicationSql (publishIntermediate publishMrt)

/-- Exact native definitions reflected from the verified paired artifacts (not
    catalog OIDs, a raw digest comparison, or a caller-selected SQL guard). -/
structure ReflectedLayout where
  atoms : String
  hashes : String
  deriving BEq

private def guardLayout (expected : ReflectedLayout) : SqlStatement :=
  ⟨"SELECT CASE WHEN (SELECT sql FROM duckdb_tables() WHERE database_name=current_database() " ++
    "AND schema_name='atom_processor' AND table_name='mrt_atoms')=? AND " ++
    "(SELECT sql FROM duckdb_views() WHERE database_name=current_database() " ++
    "AND schema_name='atom_processor' AND view_name='mrt_current_hashes')=? " ++
    "THEN true ELSE error('C217 startup table or hash view does not match') END",
    [expected.atoms, expected.hashes].map Json.str⟩

private def clearPublication (canonical effective : ReflectedLayout) (columns : List Schema.Column)
    (viewDDL : String) : List SqlStatement :=
  [guardLayout canonical] ++
    (if canonical == effective then [⟨"DELETE FROM atom_processor.mrt_atoms", []⟩] else
      [⟨"DROP VIEW atom_processor.mrt_current_hashes", []⟩,
       ⟨"DROP TABLE atom_processor.mrt_atoms", []⟩,
       ⟨Schema.create_table columns, []⟩, ⟨viewDDL, []⟩,
       guardLayout effective])

/-- Inert review inputs. The host must independently verify the effective
    compiler/package receipt, committed Template snapshot, and both paired
    artifacts before issuing these inputs; an arbitrary value is not admission. -/
structure CheckedRefresh where
  canonicalLayout : ReflectedLayout
  effectiveLayout : ReflectedLayout
  effectiveViewDDL : String
  templateRows : String
  projectPath : String
  columns : List Schema.Column
  headings : List String
  additions : List AtomTemplate

/-- Reuse C217's exact INT/MRT writer with the whole verified STG roster.
    The verdict lowering receives that roster, not the ordinary delta query.
    This composes SQL only; it is not a persisted completion or Ready result. -/
def rebuildRetained (selection : Selection) (input : CheckedRefresh) : Except String (List SqlStatement) := do
  let path := Json.str input.projectPath
  let roster := refreshRoster retainedCarriers path
  let checked := refreshVerdicts retainedCarriers roster input.additions
  let materialized : SqlStatement := ⟨"SELECT * FROM temp.main.c217_stage1_verdicts", []⟩
  let coverage : SqlStatement := ⟨"SELECT path,CASE WHEN family='TKT' THEN 'outside_projection' " ++
    "WHEN message IS NOT NULL THEN 'instance_invalid' END AS code,message FROM temp.main.c217_stage1_verdicts", []⟩
  let mrt ← publishMrt input.columns materialized
  return [pinRetainedGeneration selection input.templateRows, requireRootedRoster roster path "C00",
    ⟨"CREATE TEMP TABLE c217_stage1_verdicts AS " ++ checked.sql, checked.parameters⟩,
    requireFullCoverage coverage] ++
    clearPublication input.canonicalLayout input.effectiveLayout input.columns input.effectiveViewDDL ++
    [⟨"DELETE FROM atom_processor.int_parsed_atom_relations", []⟩,
     ⟨"DELETE FROM atom_processor.int_parsed_atoms", []⟩,
     ⟨"DELETE FROM atom_processor.ops_parse_atom_issues", []⟩,
     publishIntermediate materialized input.headings, mrt,
     ⟨"DROP TABLE temp.main.c217_stage1_verdicts", []⟩,
     ⟨"DROP TABLE temp.main.c217_refresh_generation", []⟩]

end Anechoic.C217.Stage1RetainedPublication

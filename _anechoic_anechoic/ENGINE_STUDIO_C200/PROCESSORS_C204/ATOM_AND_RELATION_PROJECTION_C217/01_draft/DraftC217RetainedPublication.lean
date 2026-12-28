import DraftC217RetainedRefresh
import Stage1PublicationSql

namespace Anechoic.C217.Stage1RetainedPublication

open Anechoic.AtomPublication Anechoic.LocalDatabase
open Anechoic.Model.Stage1RetainedRefresh
open Stage1PublicationSql (publishIntermediate publishMrt)

/-- The C217 owner supplies the checked layout guard and, only if its
    definition changed, the paired replacement DDL. -/
inductive CheckedLayout where
  | reuse (guard : SqlStatement)
  | replace (guard definition hashView : SqlStatement)

private def clearPublication : CheckedLayout → List SqlStatement
  | .reuse guard => [guard, ⟨"DELETE FROM atom_processor.mrt_atoms", []⟩]
  | .replace guard definition hashView => [guard,
      ⟨"DROP VIEW atom_processor.mrt_current_hashes", []⟩,
      ⟨"DROP TABLE atom_processor.mrt_atoms", []⟩, definition, hashView]

structure RetainedRules where
  rosterGuard : SqlStatement → SqlStatement
  verdicts : SqlStatement → SqlStatement

/-- Reuse C217's exact INT/MRT writer with the whole verified STG roster.
    The verdict lowering receives that roster, not the ordinary delta query.
    This composes SQL only; it is not a persisted completion or Ready result. -/
def rebuildRetained (selection : Selection) (layout : CheckedLayout) (columns : List Schema.Column)
    (headings : List String) (rules : RetainedRules) : Except String (List SqlStatement) := do
  let checked := rules.verdicts retainedCarriers
  let materialized : SqlStatement := ⟨"SELECT * FROM temp.main.c217_stage1_verdicts", []⟩
  let coverage : SqlStatement := ⟨"SELECT path,CASE WHEN family='TKT' THEN 'outside_projection' " ++
    "WHEN message IS NOT NULL THEN 'instance_invalid' END AS code,message FROM temp.main.c217_stage1_verdicts", []⟩
  let mrt ← publishMrt columns materialized
  return [pinRetainedGeneration selection, rules.rosterGuard retainedCarriers,
    ⟨"CREATE TEMP TABLE c217_stage1_verdicts AS " ++ checked.sql, checked.parameters⟩,
    requireFullCoverage coverage] ++ clearPublication layout ++
    [⟨"DELETE FROM atom_processor.int_parsed_atom_relations", []⟩,
     ⟨"DELETE FROM atom_processor.int_parsed_atoms", []⟩,
     ⟨"DELETE FROM atom_processor.ops_parse_atom_issues", []⟩,
     publishIntermediate materialized headings, mrt,
     ⟨"DROP TABLE temp.main.c217_stage1_verdicts", []⟩,
     ⟨"DROP TABLE temp.main.c217_refresh_generation", []⟩]

end Anechoic.C217.Stage1RetainedPublication

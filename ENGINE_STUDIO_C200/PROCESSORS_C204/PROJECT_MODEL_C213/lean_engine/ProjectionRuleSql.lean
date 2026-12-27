import C213

namespace Anechoic.Model.ProjectionRuleSql
open Lean

structure ScalarRule where
  property : List String
  expression : String
  parameters : List Json

private def closedStringExpression : String :=
  "CASE WHEN json_type(candidate.raw_value) IS DISTINCT FROM 'VARCHAR' THEN 'String expected' " ++
  "WHEN NOT EXISTS (SELECT 1 FROM json_each(?::JSON) allowed " ++
  "WHERE json_extract_string(allowed.value, '$') = json_extract_string(candidate.raw_value, '$')) " ++
  "THEN 'Value violates its Property rule' ELSE NULL END"

/-- Lower only the checked String closed-list form. Do not use encoded witnesses
    to stand in for checked predicates or unresolved family extensions. -/
def lowerClosedString (property : PropertyDeclaration) (isString : property.value.format = String) :
    Except String ScalarRule := do
  let some (.closed_list allowed) := property.value.rule |
    throw s!"Cannot lower {String.intercalate "." property.ref.path}: expected a closed-list String Property rule"
  let values : List String := cast (congrArg List isString) allowed
  return ⟨property.ref.path, closedStringExpression, [toJson (toJson values).compress]⟩

end Anechoic.Model.ProjectionRuleSql

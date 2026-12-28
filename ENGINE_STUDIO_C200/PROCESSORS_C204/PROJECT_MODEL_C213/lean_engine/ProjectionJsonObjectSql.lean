import ProjectionJsonStringSql

namespace Anechoic.Model.ProjectionJsonObjectSql
open Anechoic.Model.ProjectionJsonStringSql (stringSyntax decodeString)

private def numberSyntax : String := r"-?(0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?"

private def tokens : String := stringSyntax ++ "|" ++ numberSyntax ++ r"|true|false|null|[{}\[\],:]|[ \t\r\n]+|[\s\S]"

/-- Check the object grammar independently of decoding its scalar values.
    The JSON parser receives only punctuation, Boolean/null tokens, zeroes,
    and numbered strings. These preserve structure without passing original
    scalar spellings or Lean-specific surrogate semantics to DuckDB's parser.
    Retain the numbered String token positions for subsequent field lowering. -/
def normalizedObject (raw : String) : String :=
  "(WITH p AS (SELECT token,i FROM unnest(regexp_extract_all(" ++ raw ++ ", '" ++ tokens ++ "')) WITH ORDINALITY t(token,i)), " ++
  "pieces AS (SELECT i,CASE WHEN starts_with(token,chr(34)) AND regexp_full_match(token,'" ++ stringSyntax ++ "') THEN chr(34)||i::VARCHAR||chr(34) " ++
  "WHEN regexp_full_match(token,'" ++ numberSyntax ++ "') THEN CASE WHEN regexp_matches(token,'[eE]\\+?[0-9]+$') " ++
  "AND coalesce(try_cast(regexp_extract(token,'[eE]\\+?([0-9]+)$',1) AS UHUGEINT)>" ++ toString USize.size ++
  ",true) THEN error('JSON exponent exceeds the Model parser range') ELSE '0' END " ++
  "WHEN token IN ('{','}','[',']',',',':','true','false','null') THEN token " ++
  "WHEN regexp_full_match(token,'[ \\t\\r\\n]+') THEN NULL ELSE error('Invalid JSON object token') END AS piece FROM p), " ++
  "shape AS (SELECT string_agg(piece,' ' ORDER BY i) AS encoded FROM pieces) " ++
  "SELECT CASE WHEN starts_with(encoded,'{') AND NOT regexp_matches(encoded, ', [}\\]]') AND json_valid(encoded) THEN encoded " ++
  "ELSE error('Expected a JSON object') END FROM shape)"

/-- Read top-level members as already-decoded keys and optional String
    values. `value_type` distinguishes non-Strings (including JSON null).
    Lean's object parser keeps the last occurrence of each decoded key. -/
def objectStringMembers (raw : String) : String :=
  "WITH source_tokens AS MATERIALIZED (SELECT regexp_extract_all(" ++ raw ++ ", '" ++ tokens ++ "') AS fields), " ++
  "raw_members AS (SELECT j.key::BIGINT AS ordinal,j.type AS value_type, fields[j.key::BIGINT] AS key_text, " ++
  "CASE WHEN j.type='VARCHAR' THEN fields[json_extract_string(j.value,'$')::BIGINT] END AS value_text " ++
  "FROM source_tokens,json_each(" ++ normalizedObject raw ++ "::JSON) j), " ++
  "decoded AS (SELECT ordinal,value_type," ++ decodeString "key_text" ++ " AS field, " ++
  "CASE WHEN value_type='VARCHAR' THEN " ++ decodeString "coalesce(value_text, '\"\"')" ++ " END AS string_value FROM raw_members) " ++
  "SELECT field,value_type,string_value FROM decoded QUALIFY row_number() OVER (PARTITION BY field ORDER BY ordinal DESC)=1"

end Anechoic.Model.ProjectionJsonObjectSql

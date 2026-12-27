namespace Anechoic.Model.ProjectionJsonStringSql

private def whitespace : String := r"[ \t\r\n]*"

private def escaped : String := r#"\\(["\\/bfnrt]|u[0-9A-Fa-f]{4})"#

private def unescaped : String := r#"[^"\\\x00-\x1f]"#

def stringSyntax : String := "\"(" ++ unescaped ++ "|" ++ escaped ++ ")*\""

def stringListSyntax : String :=
  whitespace ++ "\\[" ++ whitespace ++ "(" ++ stringSyntax ++ whitespace ++
    "(," ++ whitespace ++ stringSyntax ++ whitespace ++ ")*)?\\]" ++ whitespace

private def pair : String := r"\\u[Dd][89ABab][0-9A-Fa-f]{2}\\u[Dd][C-Fc-f][0-9A-Fa-f]{2}"

/-- The input is a SQL expression producing the raw JSON String, including
    quotes. Follow Lean's String decoder: combine adjacent UTF-16 pairs and
    replace each lone surrogate with U+FFFD instead of rejecting the String. -/
def decodeString (raw : String) : String :=
  "(WITH input AS (SELECT trim(" ++ raw ++ ", ' '||chr(9)||chr(10)||chr(13)) AS text), " ++
  "tokens AS (SELECT token, sequence FROM input, unnest(regexp_extract_all(substr(text,2,length(text)-2), '" ++
  pair ++ "|" ++ escaped ++ "|" ++ unescaped ++ "+')) WITH ORDINALITY t(token,sequence)), " ++
  "pieces AS (SELECT token,sequence, CASE WHEN starts_with(token,chr(92)||'u') THEN ('0x'||substr(token,3,4))::INT END AS first, " ++
  "CASE WHEN starts_with(token,chr(92)||'u') AND length(token)=12 THEN ('0x'||substr(token,9,4))::INT END AS second FROM tokens) " ++
  "SELECT CASE WHEN regexp_full_match(text, '" ++ stringSyntax ++ "') THEN coalesce((SELECT string_agg(CASE " ++
  "WHEN second IS NOT NULL THEN chr(65536+(first-55296)*1024+second-56320) " ++
  "WHEN first BETWEEN 55296 AND 57343 THEN chr(65533) WHEN first IS NOT NULL THEN chr(first) " ++
  "WHEN starts_with(token,chr(92)) THEN json_extract_string(('\"'||token||'\"')::JSON, '$') ELSE token END, '' ORDER BY sequence) FROM pieces), '') " ++
  "ELSE error('Expected a JSON String') END FROM input)"

end Anechoic.Model.ProjectionJsonStringSql

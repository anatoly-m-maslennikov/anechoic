# Query result release trace: promotion checklist

Companion asset for `AN-S-5382@7-draft`.

When and only when this Draft is promoted, replace the one current query case
in `ReleaseEffectTrace` with the two slots defined by
`futureTraceCases`: the preserved `stage1-query-001` (`query.inline_read_only`) and
`stage1-query-001-csv` (`query.complete_csv`). Both have no predecessors and
preserve the current authoring slots `stage1-create-002` through
`stage1-copy-005`; coverage becomes six cases rather than five. The emitter
must record the shared fields `sql` and `result_format`, plus its chosen
branch evidence. The `query.complete_csv` case alone must carry a generated
`csv_fixture: {sql: string, columns: list[string], rows: list[list[string]]}`.
The release consumer must generate deterministic SQL whose compact UTF-8
`json_matrix` crosses 4096 bytes and must derive its exact columns and rows;
this Draft supplies no hand-authored acceptance fixture. Do not change the
existing Active trace output, its current case ID, or its five-case guard while
this Draft remains unpromoted.

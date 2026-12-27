"""Compare and pin C217's exact native table and view definitions."""

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

CATALOG = """
SELECT
  (SELECT sql FROM duckdb_tables()
   WHERE database_name = current_database() AND schema_name = 'atom_processor' AND table_name = 'mrt_atoms') AS atoms,
  (SELECT sql FROM duckdb_views()
   WHERE database_name = current_database() AND schema_name = 'atom_processor' AND view_name = 'mrt_current_hashes') AS hashes
"""
GUARD = (
    """
WITH installed AS (
"""
    + CATALOG
    + """
)
SELECT CASE WHEN atoms IS NOT DISTINCT FROM ?::VARCHAR AND hashes IS NOT DISTINCT FROM ?::VARCHAR
  THEN true ELSE error('Installed Atom table or hash view differs from the confirmed publication') END
FROM installed
"""
)


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class PublishedLayout:
    definition: str
    table_sql: str
    view_sql: str


def layout_guard(layout: PublishedLayout | None):
    return GUARD, [layout.table_sql, layout.view_sql] if layout else [
        None,
        None,
    ]


def reflect_layout(definition: str, view_ddl: str, parsed_atoms_ddl: str):
    """Get DuckDB's canonical SQL on a scratch connection, never the Project DB."""
    import duckdb

    with duckdb.connect(":memory:") as scratch:
        scratch.execute("CREATE SCHEMA atom_processor")
        scratch.execute(parsed_atoms_ddl)
        scratch.execute(definition)
        scratch.execute(view_ddl)
        rows = scratch.execute(CATALOG).fetchall()
    return observed_layout(definition, {"rows": rows})


def verify_layout(expected: PublishedLayout, result) -> None:
    ((table, view),) = result["rows"]
    for name, installed, reflection in (
        ("mrt_atoms", table, expected.table_sql),
        ("mrt_current_hashes", view, expected.view_sql),
    ):
        if installed is None:
            raise ValueError(
                f"Missing retained C217 output: atom_processor.{name}"
            )
        if installed != reflection:
            raise ValueError(
                f"Retained C217 layout differs: atom_processor.{name}"
            )


def observed_layout(definition: str, result) -> PublishedLayout:
    if not isinstance(result, dict):
        raise TypeError("Missing C217 installed-layout result")
    ((table, view),) = result.get("rows", ())
    if not all(
        isinstance(value, str) and value.strip()
        for value in (definition, table, view)
    ):
        raise ValueError("Missing C217 table or dependent view definition")
    return PublishedLayout(definition, table, view)

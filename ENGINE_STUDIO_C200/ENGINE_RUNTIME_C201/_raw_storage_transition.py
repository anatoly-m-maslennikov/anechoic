"""Plan the explicitly authorized offline transition to raw ANECHOIC storage.

The caller supplies a quiesced, independently admitted database and consumes
this plan as one transaction. This module never opens a database, migrates
ordinary startup, reconstructs Markdown, or publishes INT/MRT.
"""

import re
from dataclasses import dataclass
from hashlib import sha256


@dataclass(frozen=True, slots=True)
class Approval:
    database_name: str
    retained_generation: str
    retained_number: int
    legacy_layout_sha256: str
    target_ddl_sha256: str


@dataclass(frozen=True, slots=True)
class TargetDDL:
    staged_atoms: str
    checkpoint: str
    publication_commits: str

    def digest(self) -> str:
        # NUL is not legal in any declaration passed to DuckDB.
        joined = "\0".join(
            (self.staged_atoms, self.checkpoint, self.publication_commits)
        )
        return sha256(joined.encode()).hexdigest()


_TARGETS = (
    "anechoic_loader.stg_atoms",
    "anechoic_loader.stg_watch_checkpoint",
    "atom_processor.ops_publication_commits",
)
_LEGACY_LAYOUT = (
    "SELECT CASE WHEN count(*)=1 AND coalesce(bool_and(sha256(sql)=?),false) THEN true "
    "ELSE error('Unapproved legacy STG layout') END FROM duckdb_tables() "
    "WHERE database_name=current_database() AND schema_name='anechoic_loader' AND table_name='stg_atoms';"
)
_QUIESCENT = (
    "SELECT CASE WHEN current_database()=? AND "
    "(SELECT generation FROM anechoic_loader.stg_ops_load_attempts WHERE status='done' AND retained "
    "ORDER BY generation_no DESC LIMIT 1)=? AND "
    "(SELECT max(generation_no) FROM anechoic_loader.stg_ops_load_attempts WHERE status='done' AND retained)=? "
    "AND NOT EXISTS (SELECT 1 FROM anechoic_loader.stg_ops_load_attempts WHERE status='started') "
    "THEN true ELSE error('Wrong database, retained generation, or unsettled STG attempt') END;"
)
_LAYOUT_CHANGE = (
    "SELECT CASE WHEN typeof((SELECT first(content) FROM anechoic_loader.stg_atoms))='JSON' AND "
    "NOT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_catalog=current_database() AND "
    "(table_schema || '.' || table_name) IN ('anechoic_loader.stg_atoms_legacy_sections', "
    "'anechoic_loader.stg_watch_checkpoint','atom_processor.ops_publication_commits')) "
    "THEN true ELSE error('Expected the unchanged legacy STG layout and absent transition objects') END;"
)


def _checked_declarations(
    ddl: TargetDDL, approved_digest: str
) -> tuple[str, ...]:
    declarations = (ddl.staged_atoms, ddl.checkpoint, ddl.publication_commits)
    if ddl.digest() != approved_digest:
        raise ValueError("Unapproved raw STG declarations")
    for name, text in zip(_TARGETS, declarations, strict=True):
        if (
            not re.match(
                r"^CREATE TABLE (?:IF NOT EXISTS )?"
                + re.escape(name)
                + r"\s*\(",
                text,
            )
            or "\0" in text
            or ";" in text.strip().removesuffix(";")
            or not text.strip().removesuffix(";").endswith(")")
        ):
            raise ValueError(
                "Expected one checked table declaration per transition object"
            )
    return declarations


def plan(approval: Approval, ddl: TargetDDL) -> list[tuple[str, list]]:
    """Return ordered statements for a *single* maintenance write transaction.

    The archive is the retained historical section-map representation, not a
    copy or rollback recipe. Old projection rows are derived: clear them so
    readiness requires fresh capture and independent publication.
    """
    if (
        not approval.database_name.strip()
        or not approval.retained_generation.strip()
        or type(approval.retained_number) is not int
        or approval.retained_number <= 0
        or not re.fullmatch(r"[0-9a-f]{64}", approval.legacy_layout_sha256)
    ):
        raise ValueError(
            "Expected exact offline database and legacy-generation approval"
        )
    declarations = _checked_declarations(ddl, approval.target_ddl_sha256)
    return [
        (
            _QUIESCENT,
            [
                approval.database_name,
                approval.retained_generation,
                approval.retained_number,
            ],
        ),
        (_LEGACY_LAYOUT, [approval.legacy_layout_sha256]),
        (_LAYOUT_CHANGE, []),
        (
            "ALTER TABLE anechoic_loader.stg_atoms RENAME TO stg_atoms_legacy_sections;",
            [],
        ),
        *((sql, []) for sql in declarations),
        (
            "SELECT CASE WHEN typeof((SELECT first(content) FROM anechoic_loader.stg_atoms))='VARCHAR' "
            "THEN true ELSE error('Expected raw Markdown STG storage') END;",
            [],
        ),
        ("DELETE FROM atom_processor.int_parsed_atom_relations;", []),
        ("DELETE FROM atom_processor.int_parsed_atoms;", []),
        ("DELETE FROM atom_processor.ops_parse_atom_issues;", []),
        ("DELETE FROM atom_processor.mrt_atoms;", []),
    ]

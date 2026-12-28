"""C215 publication from the committed native Model, Structure and Atom sections."""

from pydantic import ConfigDict, InstanceOf
from pydantic.dataclasses import dataclass

from ENGINE_STUDIO_C200.LIBRARIES.DB_ADAPTER_C209.db_adapter__shared import (
    AdmissionContext,
    BatchAdmissionContext,
    C209Adapter,
    Connection,
)

from ..PROJECT_STRUCTURE_C214.regular_structure import (
    RetainedStructure,
    StructureCommit,
    decode,
    digest,
    document,
    identity_row,
)
from .formal_spec_engine__shared import compile_formal_specs

SNAPSHOT = """
WITH active_spec AS (
  SELECT "Header.Identity.ID" AS id, "Header.Revision.version" AS version,
         "Header.Carrier.File.path" AS source, "Header.Directive.Template" AS template,
         "Content.Formal Identity" AS formal_identity, "Content.Formal Endpoints" AS formal_endpoints,
         "Content.Formal Access" AS formal_access, "Content.Formal Contract" AS formal_contract,
         "Content.Formal Solution" AS formal_solution
  FROM atom_processor.mrt_atoms
  WHERE "Header.Revision.status" = 'active'
), sources AS (
  SELECT * FROM active_spec
  WHERE source IN (SELECT json_extract_string(identity, '$.source') FROM canon.mrt_endpoints)
), import_bindings AS (
  SELECT json_extract_string(binding.value, '$.source') AS path, binding.value AS identity
  FROM (SELECT identity FROM canon.mrt_project UNION ALL SELECT identity FROM canon.mrt_components) owners
  CROSS JOIN LATERAL json_each(owners.identity, '$.imports') binding
), owner_sources AS (
  SELECT id, version, source, template, formal_access, formal_contract, formal_solution,
         CASE WHEN template = 'import_declaration' THEN formal_identity END AS formal_identity,
         CASE WHEN template = 'import_declaration' THEN (
           SELECT identity FROM import_bindings WHERE path = source) END AS import_binding
  FROM active_spec
  WHERE (template = 'project_declaration' AND source IN (
      SELECT json_extract_string(identity, '$.source') FROM canon.mrt_project))
     OR (template = 'component_declaration' AND source IN (
      SELECT json_extract_string(identity, '$.source') FROM canon.mrt_components))
     OR (template = 'import_declaration' AND source IN (SELECT path FROM import_bindings))
), inputs AS (
  SELECT to_json(struct_pack(
    models := (SELECT list(m ORDER BY m.basis) FROM canon.mrt_model m),
    projects := (SELECT list(p ORDER BY p.basis) FROM canon.mrt_project p),
    components := (SELECT list(c ORDER BY c.id) FROM canon.mrt_components c),
    endpoints := (SELECT list(e ORDER BY e.id) FROM canon.mrt_endpoints e),
    sources := (SELECT list(s ORDER BY s.source, s.id, s.version) FROM sources s),
    owner_sources := (SELECT list(s ORDER BY s.source, s.id, s.version) FROM owner_sources s),
    hashes := (SELECT list(h ORDER BY h.id, h.section) FROM (
         SELECT v.id, v.version, v.section, v.hash FROM atom_processor.mrt_current_hashes v
         WHERE v.section IN ('access', 'contract', 'solution')
           AND EXISTS (SELECT 1 FROM sources s WHERE s.id = v.id AND s.version = v.version)) h),
    owner_hashes := (SELECT list(h ORDER BY h.id, h.section) FROM (
         SELECT v.id, v.version, v.section, v.hash FROM atom_processor.mrt_current_hashes v
         WHERE v.section IN ('access', 'contract', 'solution')
           AND EXISTS (SELECT 1 FROM owner_sources s WHERE s.id = v.id AND s.version = v.version)) h)
  ))::VARCHAR AS payload
), expected AS (SELECT ?::BOOLEAN AS guarded, ?::VARCHAR AS fingerprint)
SELECT CASE WHEN NOT guarded THEN payload ELSE NULL END,
       CASE WHEN NOT guarded OR sha256(payload) = fingerprint THEN true
            ELSE error('C215 Model, Structure, or Formal Spec inputs changed') END
FROM inputs CROSS JOIN expected
"""


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class FormalSpecStore:
    ro: InstanceOf[C209Adapter]
    reader: InstanceOf[Connection]
    read: InstanceOf[AdmissionContext]
    rw: InstanceOf[C209Adapter]
    writer: InstanceOf[Connection]
    publish: InstanceOf[BatchAdmissionContext]

    def verify(self):
        scope = (
            "project",
            "runtime",
            "instance_id",
            "database",
            "storage_id",
            "original_component",
        )
        if (
            self.reader.original_component != "C215"
            or self.publish.operation != "publishToBeGraph"
            or self.read.operation != "read_sql"
            or self.ro._server_instance != self.rw._server_instance
            or self.read.target != self.publish.target
            or any(
                getattr(self.reader, key) != getattr(member, key)
                for member in (self.writer, self.read, self.publish)
                for key in scope
            )
        ):
            raise ValueError(
                "C215 requires its own reader, writer and grant in one Project scope"
            )
        self.ro._check_handle(self.reader, "RO")
        self.rw._check_handle(self.writer, "RW")
        self.ro._execute_context(self.read)
        self.rw._execute_batch_context(self.publish)


@dataclass(frozen=True, config=ConfigDict(strict=True, extra="forbid"))
class FormalSpecCommit:
    model_basis: str
    structure_basis: str
    transaction: str
    connection_id: str
    commit_id: str


def lean_section(value):
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text.startswith("```lean\n") or not text.endswith("\n```"):
        raise ValueError(
            "C215 requires a single Lean fence in each Formal Spec section"
        )
    code = text[len("```lean\n") : -4]
    if "```" in code:
        raise ValueError("Unexpected nested Formal Spec code fence")
    return code


def declaration(source):
    row = identity_row(source)
    for name in ("formal_access", "formal_contract", "formal_solution"):
        row[name] = lean_section(source[name])
    return row


def _import_identity(row):
    binding = row["import_binding"]
    typed = identity_row(
        {
            **row,
            "formal_endpoints": None,
            "carrier_parent": binding["owner"],
        }
    )
    if {**typed["identity"], "source": row["source"]} != binding:
        raise ValueError(
            "C215 Import Identity differs from the committed C214 binding"
        )
    identity = lean_section(row["formal_identity"])
    if identity is None:
        raise ValueError(
            "C215 Import Declaration is missing its Formal Identity"
        )
    return identity


def check_owner_sources(inputs, compiler):
    expected = {}
    selected = []
    for row in inputs["owner_sources"] or []:
        sections = []
        for section in ("access", "contract", "solution"):
            raw = row[f"formal_{section}"]
            if raw is None:
                continue
            code = lean_section(raw)
            key = (row["id"], row["version"], section)
            if code is None or key in expected:
                raise ValueError("Invalid or duplicate C215 owner section")
            expected[key] = digest(raw)
            sections.append(code)
        if sections:
            if row["template"] == "import_declaration":
                sections.insert(0, _import_identity(row))
            selected.append((row["id"], sections))
    rows = inputs["owner_hashes"] or []
    observed = {
        (row["id"], row["version"], row["section"]): row["hash"]
        for row in rows
    }
    if observed != expected or len(rows) != len(observed):
        raise ValueError(
            "C215 owner sections do not match the published hashes"
        )
    for atom_id, sections in selected:
        compiler.check_owner_declaration(atom_id, sections)
    return rows


def structure(inputs, predecessor):
    models, projects = inputs["models"], inputs["projects"]
    if not models or not projects or len(models) != 1 or len(projects) != 1:
        raise ValueError(
            "C215 needs one committed Model and one committed Project"
        )
    model, project = models[0], projects[0]
    basis, model_basis = predecessor.structure_basis, predecessor.model_basis
    if (
        project["basis"],
        project["model_basis"],
        project["identity_basis"],
        model["basis"],
    ) != (basis, model_basis, predecessor.identity_basis, model_basis):
        raise ValueError(
            "C215 did not read the admitted Structure and Model bases"
        )
    groups = [inputs["components"] or [], inputs["endpoints"] or []]
    if any(row["basis"] != basis for group in groups for row in group):
        raise ValueError("C215 read mixed Structure bases")
    components, endpoints = (
        {row["id"]: row["identity"] for row in group} for group in groups
    )
    identity = project["identity"]
    if (
        digest(document([model_basis, identity, components, endpoints]))
        != basis
    ):
        raise ValueError(
            "C215 Structure basis does not describe the committed contents"
        )
    return model["model"], identity, components, endpoints


def statements(payload, predecessor, specs, hashes):
    writes = [
        (SNAPSHOT, [True, digest(payload)]),
        ("DELETE FROM canon.mrt_formal_spec", []),
        ("DELETE FROM canon.ops_formal_spec_applied", []),
    ]
    writes.extend(
        (
            "INSERT INTO canon.mrt_formal_spec VALUES (?, ?, ?, ?::JSON)",
            [
                key,
                predecessor.model_basis,
                predecessor.structure_basis,
                document(spec),
            ],
        )
        for key, spec in sorted(specs.items())
    )
    writes.extend(
        (
            "INSERT INTO canon.ops_formal_spec_applied (id,version,section,hash) VALUES (?,?,?,?)",
            [r["id"], r["version"], r["section"], r["hash"]],
        )
        for r in hashes
    )
    return writes


def verify_predecessor(
    store: FormalSpecStore, predecessor: StructureCommit | RetainedStructure
):
    if isinstance(predecessor, RetainedStructure):
        handle, mode = predecessor.reader, "RO"
    elif isinstance(predecessor, StructureCommit) and (
        predecessor.commit_id
        and predecessor.transaction.endswith("/structure")
    ):
        handle, mode = predecessor.writer, "RW"
    else:
        raise ValueError("C215 needs settled C214 Structure evidence")
    scope = ("project", "runtime", "instance_id", "database", "storage_id")
    if (
        predecessor.server_instance != store.ro._server_instance
        or handle.original_component != "C214"
        or handle.mode != mode
        or any(
            getattr(handle, key) != getattr(store.reader, key) for key in scope
        )
    ):
        raise ValueError(
            "C215 needs C214 Structure evidence on this Project DB"
        )


def publish_formal_spec(
    store: FormalSpecStore,
    invocation: str,
    predecessor: StructureCommit | RetainedStructure,
    compiler,
):
    """Dispatch once. Refusal and unknown settlement propagate without retry."""
    store.verify()
    verify_predecessor(store, predecessor)
    ((payload, verified),) = store.ro.read_sql(
        store.reader,
        f"{invocation}/inputs",
        SNAPSHOT,
        [False, None],
        context=store.read,
    )["data"]["rows"]
    if verified is not True:
        raise ValueError("Invalid C215 snapshot reply")
    inputs = decode(payload)
    model, project, components, endpoints = structure(inputs, predecessor)
    declarations = [declaration(row) for row in inputs["sources"] or []]
    specs, warnings = compile_formal_specs(
        model,
        project,
        components,
        endpoints,
        declarations,
        compiler.check_endpoint,
        compiler.check_call,
    )
    if warnings or specs.keys() != endpoints.keys():
        raise ValueError(
            f"C215 cannot publish incomplete Formal Specs: {warnings}"
        )
    owner_hashes = check_owner_sources(inputs, compiler)
    hashes = {
        (row["id"], row["version"], row["section"]): row
        for row in (*owner_hashes, *(inputs["hashes"] or []))
    }
    writes = statements(payload, predecessor, specs, hashes.values())
    transaction = f"{invocation}/formal-spec"
    reply = store.rw.write_sql(
        store.writer,
        transaction,
        transaction,
        statements=writes,
        batch_context=store.publish,
    )
    return FormalSpecCommit(
        predecessor.model_basis,
        predecessor.structure_basis,
        transaction,
        store.writer.connection_id,
        reply["outcome"]["commit_id"],
    )

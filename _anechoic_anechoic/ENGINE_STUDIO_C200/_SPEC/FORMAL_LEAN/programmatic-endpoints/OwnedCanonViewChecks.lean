import OwnedSchemaSolution
import ForegroundPipelineFixtures

open Anechoic.Foreground Anechoic.SchemaInstallation Anechoic.SchemaInstallation.Owned
open Anechoic.Programmatic.Endpoint (DataObject)
open ForegroundPipelineFixtures

private def mode := CatalogMode.regularTablesAndViews

private def rosters : List (String × List String) :=
  [("C213", ["v_resolved_relation_catalog", "v_resolved_template_identities", "v_resolved_template_sections"]),
   ("C214", ["v_component_ancestry", "v_structure_source_owners"]),
   ("C215", ["v_checked_endpoint_spec"])]

private def peer (owner : String) : String := if owner == "C213" then "C214" else "C213"

private def foreign (owner : String) : DataObject :=
  ⟨.canon, if owner == "C213" then "mrt_project" else "mrt_model", false⟩

private def create (object : DataObject) : String :=
  if object.isView then s!"CREATE VIEW {object.qualifiedName} AS SELECT 1;"
  else s!"CREATE TABLE {object.qualifiedName} (x INT);"

/-- Put views first and include peer objects (the peer table is upstream for C214/C215). -/
private def installed (owner : String) : InstalledCatalog :=
  let peerObjects := regularViews (peer owner) ++ [foreign owner]
  ⟨"stage-one", "view-image",
    (regularViews owner ++ peerObjects ++ requiredRegularCanonObjects owner).map fun object =>
      ⟨object, create object, create object⟩⟩

private def trusted (owner : String) : TrustedCaller :=
  ⟨owner, fixture_database.scope.project, fixture_database.writer.connection_id⟩

private def request (owner : String) (objects : List DataObject) : PrepareOwned :=
  let caller := trusted owner
  let bundle := installed owner
  ⟨⟨fixture_database.scope, "view-setup", bundle.schema_version, bundle.basis⟩,
   ⟨owner, caller.projectId, ⟨caller.issuedWriterId, owner, caller.projectId⟩,
     objects.map fun object => ⟨object, owner⟩⟩⟩

#guard rosters.all fun (owner, names) =>
  let views : List DataObject := names.map fun name => ⟨.canon, name, true⟩
  objectsFor mode owner == requiredRegularCanonObjects owner ++ views
#guard ["C201", "C204", "C211", "C217", "c213"].all fun owner => (objectsFor mode owner).isEmpty

#guard rosters.all fun (owner, _) =>
  let tables := requiredRegularCanonObjects owner
  let views := regularViews owner
  let admitted := (request owner (views ++ tables)).ownership
  admitsFor mode (trusted owner) admitted &&
    admitsFor .regularTables (trusted owner) (request owner tables).ownership &&
    !admitsFor .regularTables (trusted owner) admitted &&
    !admitsFor .startup (trusted owner) admitted &&
    !admitsFor mode (trusted owner) (request owner tables).ownership &&
    !admitsFor mode (trusted owner) (request owner (tables ++ views ++ [foreign owner])).ownership

#guard rosters.all fun (owner, _) =>
  let tables := requiredRegularCanonObjects owner
  let views := regularViews owner
  let admitted := (request owner (views ++ tables)).ownership
  let peerOwner := peer owner
  let wrongWriter := { admitted.writer with ownerComponentId := peerOwner }
  let wrongDeclaration := admitted.declarations.take 1 |>.map fun decl =>
    { decl with declaredOwnerComponentId := peerOwner }
  let wrongKind := (views.take 1).map fun view => { view with isView := false }
  !admitsFor mode (trusted peerOwner) admitted &&
    !admitsFor mode (trusted owner) { admitted with writer := wrongWriter } &&
    !admitsFor mode (trusted owner)
      { admitted with declarations := wrongDeclaration ++ admitted.declarations.drop 1 } &&
    !admitsFor mode (trusted owner)
      (request owner (tables ++ views.drop 1 ++ (regularViews peerOwner).take 1)).ownership &&
    !admitsFor mode (trusted owner)
      (request owner (tables.drop 1 ++ views ++ views.take 1)).ownership &&
    !admitsFor mode (trusted owner) (request owner (tables ++ views.drop 1 ++ wrongKind)).ownership

#guard rosters.all fun (owner, _) =>
  let objects := requiredRegularCanonObjects owner ++ regularViews owner
  let creates := "CREATE SCHEMA IF NOT EXISTS canon;" :: objects.map create
  match planFor mode (installed owner) owner with
  | .ok statements =>
    (statements.take creates.length).map (·.sql) == creates &&
    statements.length == creates.length + objects.length &&
    ((statements.drop creates.length).zip objects).all (fun (stmt, object) =>
      let source := if object.isView then "FROM duckdb_views()" else "FROM duckdb_tables()"
      (stmt.sql.splitOn source).length == 2 &&
        (stmt.sql.splitOn s!"'{object.qualifiedName}';").length == 2) &&
    statements.all (fun stmt => (stmt.sql.splitOn (foreign owner).qualifiedName).length == 1)
  | _ => false

#guard rosters.all fun (owner, _) =>
  let bundle := installed owner
  !(planFor mode { bundle with definitions := bundle.definitions.drop 1 } owner).isOk

#guard rosters.all fun (owner, _) =>
  let objects := objectsFor mode owner
  let reply := prepareFor mode fixture_database (trusted owner) (installed owner) commit_fixture "trace"
    (request owner objects)
  reply.result.toOption.any fun receipt =>
    receipt.objects == objects && receipt.database_commit.transaction_id == "view-setup/schema" &&
      receipt.database_commit.connection == fixture_database.writer

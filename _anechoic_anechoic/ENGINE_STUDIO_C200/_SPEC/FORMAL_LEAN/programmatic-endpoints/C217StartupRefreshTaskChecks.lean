import C217StartupRefreshTask

open FormalSpec Anechoic.Programmatic Anechoic.LocalDatabase Anechoic.AtomPublication
open Anechoic.C217.StartupRefreshTask Anechoic.C217.Stage1RetainedPublication

private def digest (digit : Char) : String := String.ofList (List.replicate 64 digit)
private def fixture : Request :=
  ⟨⟨⟨"project", "runtime", "instance"⟩, "foreground", "generation", "startup", "logical-db", "storage", "server",
    digest 'a', digest 'b', digest 'c'⟩, "/source/project.md", "model-attempt", "retained-watcher", "job", digest 'd', digest 'e'⟩
private def launch : Issuance :=
  ⟨.engineRuntime, .freshStarting, fixture, ⟨"/db/project.duckdb"⟩,
    some ⟨fixture.foreground.scope, "startup", "foreground", "generation", "retained-watcher"⟩⟩
private def authority : Authority := Id.run do
  let db : DatabaseTarget := ⟨"logical-db", "storage"⟩
  let scope := authorityScope fixture
  let call : DatabaseCall := ⟨"job/open-write", db, ⟨scope, .dbAdapter, .dbWrite⟩, .openConnection .rw⟩
  let binding : ConnectionBinding := ⟨"writer", db, "project", "runtime", "instance", .atomProjection, .rw⟩
  return ⟨call, ⟨call, binding⟩, ⟨launch.databasePath, "server", "writer"⟩, ⟨.atomProjection, scope, db, operation⟩⟩
private def inputs : CheckedRefresh :=
  ⟨⟨"old table", "hashes"⟩, ⟨"new table", "hashes"⟩, "paired view ddl", "[]", fixture.projectPath,
    [["Header", "Identity", "ID"], ["Header", "Revision", "version"]].map (fun path => ⟨path, .text, false, false⟩), [], []⟩
private def verified : VerifiedProgram :=
  ⟨fixture, inputs, guardModelOutcome fixture ::
    (publishStartupRefresh fixture.foreground fixture.job fixture.effectiveArtifact inputs).toOption.getD []⟩
private def committed (tx : TransactionRequest) (table : Option QueryRows) : TransactionObservation :=
  .committed ⟨tx.connection, tx.transaction_id, "native-commit"⟩ (List.replicate tx.rest.length none ++ [table])
private def returns (request : Request) : QueryRows :=
  ⟨completionColumns.map (⟨·, "VARCHAR"⟩), [completionRow request.foreground request.job request.effectiveArtifact]⟩
private def success (tx : TransactionRequest) : TransactionObservation :=
  if tx.transaction_id == "job/atoms" && tx.connection == authority.writer &&
      (tx.first :: tx.rest).length == 19 && tx.first.parameters ==
        ["instance", "model-attempt", digest 'c', digest 'd', "foreground", "generation", digest 'a', digest 'b'].map Lean.Json.str &&
      tx.rest.getLast?.any (·.sql.startsWith "INSERT INTO atom_processor.ops_startup_reprojection") then
    committed tx (some (returns fixture))
  else .missing_reply "unexpected transaction"
private def refused : Reply → Bool
  | .error .notDispatched => true
  | _ => false
private def runFixture (submit : TransactionRequest → TransactionObservation) : State × Reply :=
  run launch .unspent authority verified submit fixture

#guard contract.valid && taskHost.unitOwner == .atomProjection && taskHost.lifetime == .short_lived &&
  taskHost.hostAccess.imports.isEmpty && taskHost.hostAccess.calls.isEmpty && taskHost.hostAccess.db.rw.isEmpty &&
  access.imports == [.db_adapter .rw] && !access.db.rw.contains "anechoic_loader.stg_atoms" &&
  !access.db.definitions.contains (.table "atom_processor.ops_startup_reprojection")
#guard match runFixture success with
  | (.spent, .ok receipt) => receipt.request == fixture && receipt.native.commit_id == "native-commit" &&
    receipt.native.transaction_id == "job/atoms" && publicationId receipt.request == receipt.native.transaction_id
  | _ => false
#guard let consumed := (runFixture (fun _ => .missing_reply "unknown")).1
  match run launch consumed authority verified success fixture with
  | (.spent, .error .alreadySpent) => true
  | _ => false
#guard [{ launch with phase := .other }, { launch with launcher := .anechoicLoader }, { launch with held := none },
  { launch with held := launch.held.map ({ · with watcher := "another" }) }].all fun issuer =>
    refused (run issuer .unspent authority verified success fixture).2
#guard [{ authority with writer := { authority.writer with database := ⟨"/foreign.duckdb"⟩ } },
  { authority with writer := { authority.writer with server_instance := "foreign" } },
  { authority with batch := { authority.batch with database := ⟨"logical-db", "foreign-storage"⟩ } },
  { authority with batch := { authority.batch with operation := "publish_atoms_and_relations" } },
  { authority with opening := { authority.opening with connection := { authority.opening.connection with caller := .anechoicLoader } } }].all fun grant =>
    refused (run launch .unspent grant verified success fixture).2
#guard [{ fixture with modelAttempt := "foreign" }, { fixture with effectiveArtifact := digest 'f' },
  { fixture with refreshProgram := digest 'f' }, { fixture with foreground := { fixture.foreground with generation := "foreign" } }].all fun req =>
    refused (run launch .unspent authority verified success req).2
#guard [{ verified with checkedSteps := verified.checkedSteps.reverse },
  { verified with checkedSteps := verified.checkedSteps.map ({ · with parameters := [] }) },
  { verified with inputs := { inputs with projectPath := "/another.md" } }].all fun program =>
    refused (run launch .unspent authority program success fixture).2
#guard match runFixture (fun tx => .aborted tx.connection tx.transaction_id "native refusal") with
  | (.spent, .error .aborted) => true
  | _ => false
#guard [fun _ => .missing_reply "unknown",
  fun tx => committed { tx with transaction_id := "job/projection" } (some (returns fixture)),
  fun tx => .committed ⟨tx.connection, tx.transaction_id, " "⟩].all
  fun observation => match runFixture observation with
    | (.spent, .error .unknown) => true
    | _ => false
#guard [none, some (returns { fixture with job := "foreign" }), some { returns fixture with columns := [] }].all
  fun rows => match runFixture (committed · rows) with
    | (.spent, .error (.committedWithoutExactResult receipt)) => receipt.commit_id == "native-commit"
    | _ => false

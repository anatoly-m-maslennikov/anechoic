import ReleaseCandidateGateway
import DbAdapter

/-! Scratch only: the existing public path with Stage 1 admission substituted.
    No Runtime-ready bit, startup receipt, or writer is supplied to C206/C207. -/
namespace Anechoic.Programmatic.Endpoint.Stage1.CanonicalTool

open FormalSpec ReleaseCandidate

/-- Host-owned inputs. The Model identity is checked against the shipped pair by
    the binder; it is not caller input or a database/data-publication receipt. -/
structure Context where
  access : PublicAccess
  registry : ScopedToolRegistry
  controlRoot : String
  declaration : String
  shippedModel : String

def admitted (context : Context) (target : CatalogRequest) : Bool :=
  target.project_root.isSome && admits_target context.access target &&
    !context.controlRoot.trimAscii.isEmpty && !context.declaration.trimAscii.isEmpty &&
    !context.shippedModel.trimAscii.isEmpty

def inlineDescriptor (tool : FormalToolDescriptor) : FormalToolDescriptor :=
  if tool.name == queryRun.name then
    { tool with variants := [⟨.workbench, queryRun.name, ReleaseQuery.admittedQuery.input,
      ReleaseQuery.admittedQuery.output⟩] }
  else tool

def readCatalog (context : Context) (target : CatalogRequest) (trace : String) : GatewayReply Catalog :=
  if !admitted context target then .error (.invalid_input "Invalid Project target")
  else match admittedCatalogFor context.access (scopedRegistry context.registry) with
    | some (project, tools) =>
      if complete tools then .ok (project, tools.map inlineDescriptor)
      else .error (.internal_error .catalog_unavailable trace)
    | none => .error (.internal_error .catalog_unavailable trace)

structure Selected where
  context : Context
  owner : Contract
  request : RequestedTool

def select (context : Context) (input : InvokeRequest) (delegation : EndpointGrant) : Option Selected := do
  let access := context.access
  let request := input.request
  let scope := access.binding.scope
  if !admitted context input.target || !admitsPublicRoute access invoke_tool ||
      request.exchangeId.trimAscii.isEmpty || request.publicBaseUrl != access.admittedBaseUrl then none
  else
    let registry := scopedRegistry context.registry
    if !fitsAdmittedScope registry.tools || registry.tools.length != requiredNames.length ||
        !requiredNames.all (fun name => registry.tools.any (·.publicName == name)) then none else
    let tools ← readToolMetadata access registry
    let tool ← tools.find? (·.metadata.publicName == request.name)
    let [legacy] := tool.variants | none
    let owner := if request.name == queryRun.name then ReleaseQuery.admittedQuery else endpointContract legacy
    let args := match request.arguments with | .nullValue => .object [] | args => args
    if admits owner delegation scope (.component .apiBackend) owner.owner owner.name &&
        acceptsRequest owner args then
      some ⟨context, owner, { request with
        arguments := if owner.owner == .workbench then deliveryArguments owner args else args }⟩
    else none

/-- Reuses wire reply validation and separately checks the received owner scope. -/
structure OwnerEnvelope where
  scope : Scope
  received : ReceivedOwnerReply

def correlate (selected : Selected) (envelope : OwnerEnvelope) : Option InvocationReply := do
  let response := envelope.received
  let binding := selected.context.access.binding
  if envelope.scope == binding.scope && response.project == binding.receipt &&
     response.provider == selected.owner.owner && response.endpoint == selected.owner.name &&
     response.exchangeId == selected.request.exchangeId && acceptsReply selected.owner response.reply &&
     (selected.owner.owner != .workbench ||
       matchesWorkbenchReplyRequest selected.owner selected.request.arguments response.reply.payload) then
    some (.terminal response)
  else none

def correlateQuery (selected : Selected) (envelope : QueryOwnerEnvelope) : Option InvocationReply := do
  let scope := selected.context.access.binding.scope
  let exchange := selected.request.exchangeId
  if envelope.scope != scope || envelope.exchange != exchange ||
      envelope.provider != selected.owner.owner || envelope.endpoint != selected.owner.name ||
      envelope.project != selected.context.access.binding.receipt then none
  else if valid : acceptsRequest ReleaseQuery.admittedQuery selected.request.arguments then
    let request : ReleaseQuery.QueryRequest := ⟨scope, exchange, ⟨selected.request.arguments, valid⟩⟩
    match envelope.result with
    | .error (.invalid_input message) => some (.failed (.invalid_input message))
    | .error (.internal_error .route_unavailable trace) => some (.failed (.internal_error .route_unavailable trace))
    | .error (.internal_error (.outcome_unknown observed) trace) =>
      if observed == exchange then some (.failed (.internal_error (.outcome_unknown observed) trace)) else none
    | .error _ => none
    | .ok outcome =>
      if !ReleaseQuery.correlates request outcome then none else
      correlate selected ⟨scope, ⟨envelope.provider, envelope.endpoint, outcome.exchange,
        envelope.project, outcome.reply.val⟩⟩
  else none

structure OwnerPorts where
  lifecycle : Selected → Api.ForwardObservation OwnerEnvelope
  query : Selected → Api.ForwardObservation QueryOwnerEnvelope

def invoke (context : Context) (input : InvokeRequest) (delegation : EndpointGrant)
    (ports : OwnerPorts) (trace : String) : InvocationReply :=
  if input.request.name != queryRun.name &&
      (!admitted context input.target || input.request.exchangeId.trimAscii.isEmpty ||
        !valid_lifecycle_input input.request) then .failed (.invalid_input "Invalid lifecycle invocation")
  else match select context input delegation with
    | none => .failed (.internal_error .route_unavailable trace)
    | some selected =>
      let unavailable := InvocationReply.failed (.internal_error .owner_unavailable trace)
      let unknown := InvocationReply.failed (.internal_error (.outcome_unknown selected.request.exchangeId) trace)
      if selected.owner.owner == .workbench then
        (ports.query selected).deliver (correlateQuery selected) unavailable unknown
      else
        (ports.lifecycle selected).deliver (correlate selected) unavailable unknown

/-- The C221 holder binds its normal issued RO operation, not a startup proof.
The adapter still owns opening, query admission, and observed settlement. -/
structure QueryReadBinding where
  scope : Scope
  credentialRef : String
  database : DatabaseTarget

structure NativeRead where
  credentialRef : String
  openAdmission : DatabaseAdmission
  opening : DatabaseOpening
  sqlAdmission : DatabaseAdmission

def matchesQueryRead (input : ReleaseQuery.QueryRequest) (binding : QueryReadBinding)
    (read : NativeRead) : Bool :=
  let opening := read.openAdmission
  let query := read.sqlAdmission
  binding.scope == input.scope && !input.exchange.isEmpty &&
    !binding.credentialRef.isEmpty && read.credentialRef == binding.credentialRef &&
    opening.observedScope == input.scope && query.observedScope == input.scope &&
    opening.originalCaller == .workbench && query.originalCaller == .workbench &&
    opening.call.database == binding.database && query.call.database == binding.database &&
    opening.call.operation == .openConnection .ro && query.call.invocationId == input.exchange &&
    (match query.call.operation with
     | .query _ sql => workbenchText input.arguments.val "sql" == some sql.text
     | _ => false) && admitsDbSql query opening read.opening

structure NativeQueryReply where
  call : DatabaseCall
  observation : DbObservation
  outcome : ReleaseQuery.QueryOutcome

private def settleNativeReply (input : ReleaseQuery.QueryRequest) (attempt : DbAttempt)
    (reply : NativeQueryReply) : Option ReleaseQuery.QueryOutcome := do
  match ← observeDbOutcome attempt reply.call reply.observation with
  | .settled _ kind =>
    if replyKind reply.outcome.reply.val == kind && ReleaseQuery.correlates input reply.outcome then
      some reply.outcome else none
  | _ => none

def solveQueryOwner (binding : QueryReadBinding) (read : NativeRead)
    (execute : DatabaseCall → Option NativeQueryReply) (trace : String)
    (input : ReleaseQuery.QueryRequest) : ReleaseQuery.TypedReply := do
  unless matchesQueryRead input binding read do
    throw (.invalid_input "Query does not match the admitted Project read binding")
  let call := read.sqlAdmission.call
  let some attempt := dispatchDbSql read.sqlAdmission read.openAdmission read.opening (.ready call)
    | throw (.internal_error .route_unavailable trace)
  let some result := (execute call).bind (settleNativeReply input attempt)
    | throw (.internal_error (.outcome_unknown input.exchange) trace)
  pure result

def backendAccess : Api.Access :=
  { calls := (lifecycle_owner_calls.map (·.target)) ++ [ReleaseQuery.ownerEntry.ref] }

def catalogContract : Api.HttpContract backendAccess where
  method := releaseCatalog.method
  path := releaseCatalog.path
  caller := releaseCatalog.caller
  input := releaseCatalog.input
  output := releaseCatalog.output
  typed_errors := releaseCatalog.typed_errors
  side_effects := .none

def invokeContract : Api.HttpContract backendAccess where
  method := releaseInvoke.method
  path := releaseInvoke.path
  caller := releaseInvoke.caller
  input := releaseInvoke.input
  output := releaseInvoke.output
  typed_errors := releaseInvoke.typed_errors
  side_effects := .none
  calls := lifecycle_owner_calls ++ [ReleaseQuery.callFor "C221" ReleaseQuery.queryOwner]
  delegated_effects := [.write_files]

def healthContract : Api.HttpContract backendAccess where
  method := releaseHealth.method
  path := releaseHealth.path
  caller := releaseHealth.caller
  input := releaseHealth.input
  output := releaseHealth.output
  typed_errors := releaseHealth.typed_errors
  side_effects := .none

/-- EP34/35 keep their existing relay implementations and wire types. -/
abbrev listTools := ReleaseCandidate.listTools
abbrev callTool := ReleaseCandidate.callTool

end Anechoic.Programmatic.Endpoint.Stage1.CanonicalTool

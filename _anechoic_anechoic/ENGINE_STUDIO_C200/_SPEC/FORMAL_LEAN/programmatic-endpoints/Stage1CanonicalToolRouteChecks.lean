import Stage1CanonicalToolFixtures

namespace Anechoic.Programmatic.Endpoint.Stage1.CanonicalTool

open Fixtures

#guard match readCatalog (ctx "tool_catalog") target "t" with
  | .ok (receipt, tools) => receipt == project.receipt && ReleaseCandidate.complete tools
  | _ => false
#guard (select bound request grant).isSome
#guard (select bound { request with target := ⟨some "/foreign", scope.instanceId⟩ } grant).isNone
#guard (select bound { request with target := ⟨none, scope.instanceId⟩ } grant).isNone
#guard (select bound { request with target := ⟨some "/a", "foreign"⟩ } grant).isNone
#guard (select { bound with shippedModel := "" } request grant).isNone
#guard (select { bound with registry := { bound.registry with tools := [] } } request grant).isNone
#guard (select bound request { grant with provider := .atomLifecycle }).isNone
#guard (select bound request { grant with scope := { scope with runtime := "other" } }).isNone
#guard (select bound { request with request := { request.request with name := "query_page" } } grant).isNone
#guard invokeContract.calls.map (·.target) ==
  [⟨"C218", atom_lifecycle_create_update_atom.name⟩,
   ⟨"C218", atom_lifecycle_change_atom_status.name⟩, ⟨"C221", queryRun.name⟩]

private def statusRequest : InvokeRequest := ⟨target, { request.request with
  name := atom_lifecycle_change_atom_status.name,
  arguments := .object [("atom_id", .text "AN-S-042"), ("version", .integer 2), ("target_status", .text "ready")] }⟩
private def statusGrant : EndpointGrant :=
  ⟨scope, .component .apiBackend, .atomLifecycle, atom_lifecycle_change_atom_status.name⟩
private def statusReply : ReceivedOwnerReply :=
  ⟨.atomLifecycle, atom_lifecycle_change_atom_status.name, "ex", project.receipt,
    .succeeded (.object [("ref_id", .text "AN-S-042@2")])⟩

#guard match invoke bound statusRequest statusGrant
    ⟨fun _ => .received ⟨scope, statusReply⟩, fun _ => .not_dispatched⟩ "t" with
  | .terminal reply => reply.reply.payload.any (fun body => workbenchText body "ref_id" == some "AN-S-042@2")
  | _ => false
#guard match invoke bound statusRequest statusGrant
    ⟨fun _ => .received ⟨{ scope with runtime := "other" }, statusReply⟩, fun _ => .not_dispatched⟩ "t" with
  | .failed (.internal_error (.outcome_unknown "ex") "t") => true
  | _ => false

end Anechoic.Programmatic.Endpoint.Stage1.CanonicalTool

import Stage1CanonicalTool

namespace Anechoic.Programmatic.Endpoint.Stage1.CanonicalTool.Fixtures

def scope : Scope := ⟨"project-a", "runtime-a", "instance-a"⟩
def project : ProjectBinding := ⟨scope, "prj-a", "a", .shared "/a"⟩
def access (operation : String) : PublicAccess :=
  ⟨project, some "/a", scope.instanceId, .component .mcp,
    ⟨scope, .component .mcp, .apiBackend, operation⟩, "registry-1", none⟩
def ctx (operation : String) : Context :=
  ⟨access operation, ⟨scope, .component .mcp, "registry-1", publicTools⟩,
    "/a/_control", "/a/declaration.md", "shipped-model"⟩
def target : CatalogRequest := ⟨some "/a", scope.instanceId⟩
def args : Value := .object [("sql", .text "SELECT 1")]
def request : InvokeRequest := ⟨target, ⟨queryRun.name, "ex", args, some "session", none⟩⟩
def grant : EndpointGrant := ⟨scope, .component .apiBackend, .workbench, queryRun.name⟩
def bound : Context := ctx "invoke_tool"

end Anechoic.Programmatic.Endpoint.Stage1.CanonicalTool.Fixtures

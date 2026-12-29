import Stage1CanonicalTool
import ReleaseBackendContracts
import EntryManifest

namespace Anechoic.Programmatic.Endpoint.Stage1.CanonicalTool

open FormalSpec

def catalogSolutionType (spec : Api.HttpContract backendAccess) : Type :=
  Context → spec.input.parameters → String → spec.output

def invokeSolutionType (spec : Api.HttpContract backendAccess) : Type :=
  Context → spec.input.parameters → EndpointGrant → OwnerPorts → String → spec.output

end Anechoic.Programmatic.Endpoint.Stage1.CanonicalTool

import ServiceRouting

/-! Private C210 contract for Draft AN-S-5317@6. This is a typed import,
not an endpoint declaration, an access grant, or a filesystem implementation. -/
namespace Anechoic.Programmatic.Endpoint.DraftC210ExactUtf8Write

structure Request where
  scope : Scope
  project : ProjectReceipt
  exchange : String
  relativePath : String
  content : String

/-- Success only: C210 has applied all supplied content as UTF-8 at this exact
Project-relative path. Failure or uncertainty yields no confirmation. -/
structure Confirmation where
  scope : Scope
  project : ProjectReceipt
  exchange : String
  relativePath : String
  deriving DecidableEq

/-- C210 supplies this private import to C206 for the selected Project's MCP
query-result delivery only. Request fields correlate the operation but do not
supply authority; that comes from the already admitted Project write scope. -/
structure Import where
  write : Request → Option Confirmation

def Confirmation.matches (confirmation : Confirmation) (request : Request) : Bool :=
  confirmation.scope == request.scope && confirmation.project == request.project &&
    confirmation.exchange == request.exchange && confirmation.relativePath == request.relativePath

end Anechoic.Programmatic.Endpoint.DraftC210ExactUtf8Write

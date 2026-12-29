import C218PlacementInputs

namespace C218FilesystemPlacement

private def segment (s : String) : Bool :=
  !s.isEmpty && s != "." && s != ".." && !(s.toList.any (fun c => c == '/' || c == '\\' || c == '\x00'))

private def direct (root p : Path) : Bool :=
  p.length == root.length + 1 && p.take root.length == root && p.all segment

private def viewToken (s : String) : Bool :=
  s.toList.head?.any Char.isAlpha &&
    s.toList.all (fun c => c.isAlphanum || c == '_')

private def componentId (id : String) : Bool :=
  id.startsWith "C" && (id.drop 1).toString.toList.head?.isSome &&
    (id.drop 1).toString.toList.all Char.isDigit

private def componentName (name id : String) : Bool :=
  segment name && !name.startsWith "__" && name.endsWith ("_" ++ id) &&
    name.length > id.length + 1

private def checkedCarrier (binding : Binding) (carrier : Carrier) : Bool :=
  carrier.file.kind == .regular && !carrier.file.key.isEmpty && !carrier.content.isEmpty &&
  carrier.version > 0 && carrier.atomId.startsWith (binding.atomPrefix ++ "-S-") &&
  ((carrier.atomId.drop (binding.atomPrefix.length + 3)).toString.toList.head?.isSome) &&
  ((carrier.atomId.drop (binding.atomPrefix.length + 3)).toString.toList.all Char.isDigit) &&
  carrier.file.path.all segment && carrier.file.path.getLast?.any (fun name =>
    name == carrier.nativeFilename && name.startsWith (carrier.atomId ++ "-") &&
      name.endsWith ".md" && !name.contains '@')

private def checkedLayout (layout : Layout) : Bool :=
  let rest := (layout.tierOne.drop 3).toString
  layout.tierOne.startsWith "01_" && !rest.isEmpty && layout.tierOne.length ≤ 255 &&
  rest.toList.all (fun c => c.isUpper || c.isDigit || c == '_') &&
  !((layout.tierOne.splitOn "_").getLast?.any componentId)

/-- The active source bucket is relative to the declaring parent, not the
    Component being declared. For ordinary component-owned SPEC only. -/
def activeBucket (layout : Layout) (tier : Int) (viewpoint : List String) : Except Failure Path := do
  unless checkedLayout layout && !viewpoint.isEmpty && viewpoint.all viewToken do throw .badModelPlacement
  if tier < 0 then throw .badModelPlacement
  else if tier == 0 then pure []
  else if tier == 1 then pure [layout.tierOne]
  else match viewpoint with
    | [] => throw .badModelPlacement
    | top :: sub => pure (("_" ++ top.toUpper) :: sub.map String.toUpper)

structure Link where
  declaration : Declaration
  directory : Observed
  deriving DecidableEq, Repr

structure Placement where
  binding : Binding
  anchor : ProjectAnchor
  layout : Layout
  control : Observed
  links : List Link
  deriving DecidableEq, Repr

def Placement.directory (p : Placement) : Observed :=
  p.links.getLast?.map (·.directory) |>.getD p.control

private def rootPlacement (scope : Binding) (read : Snapshot) : Except Failure Placement := do
  unless read.complete do throw .incomplete
  unless read.binding == scope && !scope.root.isEmpty && direct scope.root scope.control &&
      direct scope.root scope.projectDeclaration && scope.projectDeclaration != scope.control &&
      read.control.path == scope.control && read.control.kind == .directory && !read.control.key.isEmpty &&
      !scope.project.isEmpty && !scope.runtime.isEmpty && !scope.instanceId.isEmpty &&
      !scope.atomPrefix.isEmpty && !scope.shippedModel.isEmpty &&
      read.anchor.id == "C00" && read.anchor.headerContainer == read.anchor.id &&
      read.anchor.activeTierMinusOneProjectDeclaration && checkedCarrier scope read.anchor.carrier &&
      read.anchor.carrier.file.path == scope.projectDeclaration && checkedLayout read.layout do
    throw .invalidBinding
  if read.declarations.any (fun row => row.status == .active && row.id == "C00") then
    throw .duplicateDeclaration
  pure ⟨scope, read.anchor, read.layout, read.control, []⟩

private def resolveFrom (read : Snapshot) (base : Placement) (id : String) : Nat → Except Failure Placement
  | 0 => if id == base.anchor.id then pure base else throw .disconnected
  | n + 1 => do
    if id == base.anchor.id then return base
    unless componentId id do throw .badDeclaration
    let row ← match read.declarations.filter (fun row => row.id == id && row.status == .active) with
      | [] => throw .missingDeclaration
      | [row] => pure row
      | _ => throw .duplicateDeclaration
    unless row.admittedByModel && row.parent == row.headerContainer && checkedCarrier base.binding row.carrier do
      throw .badDeclaration
    let siblingClaims := read.declarations.filter (fun other =>
      other.status == .active && other.carrier.atomId == row.carrier.atomId)
    unless siblingClaims.length == 1 && row.carrier.atomId != base.anchor.carrier.atomId do
      throw .duplicateDeclaration
    let parent ← resolveFrom read base row.parent n
    let parentDir := parent.directory.path
    let bucket ← activeBucket read.layout row.tier row.viewpoint
    unless direct (parentDir ++ bucket) row.carrier.file.path do throw .wrongSourceBucket
    let lookup := read.candidates.filter (fun entry => entry.path.getLast?.any (fun leaf => componentName leaf id))
    let directory ← match lookup with
      | [] => throw .missingDirectory
      | [entry] => pure entry
      | _ => throw .duplicateDirectory
    unless direct parentDir directory.path && directory.kind == .directory && !directory.key.isEmpty do
      throw .unsafeDirectory
    pure { parent with links := parent.links ++ [⟨row, directory⟩] }

def resolve (scope : Binding) (read : Snapshot) (id : String) : Except Failure Placement := do
  let root ← rootPlacement scope read
  resolveFrom read root id read.declarations.length

/-- Existing C218 carrier planner's SPEC directory projection. The existing
    native writer still supplies the full filename, effects and validation. -/
def destinationDirectory (placement : Placement) (status : Status) (tier : Int)
    (viewpoint : List String) : Except Failure Path := do
  let owner := placement.directory.path
  -- Stage 1 does not acquire mutation authority for the Tier -1 Project anchor.
  unless 0 ≤ tier && !viewpoint.isEmpty && viewpoint.all viewToken do throw .badModelPlacement
  match status with
  | .active => return owner ++ (← activeBucket placement.layout tier viewpoint)
  | .draft => return owner ++ ["01_draft"]
  | .ready => return owner ++ ["02_ready"]
  | .archived => return owner ++ ["09_archived"]

structure Planned where
  owner : String
  placement : Placement
  status : Status
  tier : Int
  viewpoint : List String
  nativeFilename : String
  destination : Path

/-- The C218 writer's last check, in the same exact guard as the revision
    population, bytes, occupancy and effect checks. The writer must also
    bind the observed directory identity to the handle it actually uses. -/
def recheck (scope : Binding) (plan : Planned) (fresh : Snapshot)
    (openedOwner : Observed) : Except Failure Unit := do
  let current ← resolve scope fresh plan.owner
  unless current = plan.placement && openedOwner = current.directory do throw .stale
  let parent ← destinationDirectory current plan.status plan.tier plan.viewpoint
  unless segment plan.nativeFilename && plan.nativeFilename.endsWith ".md" &&
      plan.destination == parent ++ [plan.nativeFilename] do throw .wrongDestination

end C218FilesystemPlacement

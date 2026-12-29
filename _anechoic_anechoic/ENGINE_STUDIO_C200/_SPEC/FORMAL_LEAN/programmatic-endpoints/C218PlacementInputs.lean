import Lean

/-! Scratch model of C218's native component-owned SPEC placement. The RO
    adapter must supply complete no-follow observations and Model-checked
    decoding of exact carrier bytes. This is not a new public endpoint. -/
namespace C218FilesystemPlacement

abbrev Path := List String

structure Binding where
  root : Path
  control : Path
  projectDeclaration : Path
  project : String
  runtime : String
  instanceId : String
  atomPrefix : String
  shippedModel : String
  deriving DecidableEq, Repr

inductive EntryKind where
  | directory | regular | symlink | other
  deriving DecidableEq, Repr

structure Observed where
  path : Path
  kind : EntryKind
  /-- Stable observed identity, e.g. device/inode within the binding. -/
  key : String
  deriving DecidableEq, Repr

structure Carrier where
  file : Observed
  atomId : String
  version : Nat
  /-- Derived by the existing native filename planner from these same bytes. -/
  nativeFilename : String
  /-- Exact file bytes, or a content identity validated by the adapter. -/
  content : String
  deriving DecidableEq, Repr

structure ProjectAnchor where
  carrier : Carrier
  id : String
  headerContainer : String
  activeTierMinusOneProjectDeclaration : Bool
  deriving DecidableEq, Repr

inductive Status where
  | active | draft | ready | archived
  deriving DecidableEq, Repr

structure Declaration where
  carrier : Carrier
  id : String
  parent : String
  headerContainer : String
  status : Status
  tier : Int
  viewpoint : List String
  /-- Shipped Model validation of the native Component Declaration and its
      reviewed literal/typed identity, not a caller-controlled bit. -/
  admittedByModel : Bool
  deriving DecidableEq, Repr

structure Layout where
  /-- Existing AN-S-3160 / AN-S-3134 checked folder-layout Tier-1 projection.
      This is a validated value of the admitted Project Declaration, not a
      Settings service lookup. The existing declared default can supply it. -/
  tierOne : String
  deriving DecidableEq, Repr

structure Snapshot where
  binding : Binding
  anchor : ProjectAnchor
  control : Observed
  layout : Layout
  declarations : List Declaration
  /-- Native Component-directory candidates from bounded no-follow scans;
      include empty directories and unsafe matching names, not just Markdown. -/
  candidates : List Observed
  complete : Bool
  deriving DecidableEq, Repr

inductive Failure where
  | invalidBinding | incomplete | badModelPlacement | missingDeclaration | duplicateDeclaration
  | badDeclaration | wrongSourceBucket | missingDirectory | duplicateDirectory | unsafeDirectory
  | disconnected | stale | wrongDestination
  deriving DecidableEq, Repr


end C218FilesystemPlacement

import Lean

namespace Anechoic.Programmatic.C211PathCheckpoint

/-- Capture resolves paths without following symlinks out of the admitted root.
    These are canonical path components in that admitted namespace, not strings
    to compare using a character prefix. An empty relative path is the root. -/
abbrev Path := List String

def validComponent (name : String) : Bool :=
  !name.isEmpty && name != "." && name != ".." && !name.contains '/' && !name.contains '\x00'

def containsPath : Path → Path → Bool
  | [], _ => true
  | _ :: _, [] => false
  | p :: ps, c :: cs => p == c && containsPath ps cs

def permitsRegistration (root : Path) (existing : List Path) : Bool :=
  !root.isEmpty && root.all validComponent &&
    existing.all fun other => !containsPath root other && !containsPath other root

structure Basis where
  project : String
  rootIdentity : String
  atomPrefix : String
  captureFormat : Nat
  deriving DecidableEq, Repr

/-- Reuse relies on an adapter-issued version with stable file identity and
    reliable change evidence for this filesystem. A timestamp alone is not
    sufficient. Missing or uncertain evidence requires capture. -/
structure FileVersion where
  fileIdentity : String
  changeToken : String
  trusted : Bool
  deriving DecidableEq, Repr

def canReuse (committed current : Basis) (old new : FileVersion) : Bool :=
  committed == current && old.trusted && new.trusted && !old.fileIdentity.isEmpty &&
    !old.changeToken.isEmpty && old.fileIdentity == new.fileIdentity && old.changeToken == new.changeToken

inductive CaptureOutcome where
  | staged | rejected
  deriving DecidableEq, Repr

inductive Entry where
  | file (sha256 : String) (version : FileVersion) (outcome : CaptureOutcome)
  | folder (sha256 : String)
  deriving DecidableEq, Repr

inductive CheckpointChange where
  | upsert (path : Path) (entry : Entry)
  | remove (path : Path) (descendants : Bool)
  deriving DecidableEq, Repr

/-- EP23 requires a matching basis and exact predecessor. Update the retained
    root, version/hash rows, Stage 1 inputs and issues in one STG transaction.
    An absent root digest means the root and all reusable entries are retired. -/
structure CheckpointDelta where
  basis : Basis
  predecessor : Option Nat
  resultRootDigest : Option String
  changes : List CheckpointChange
  deriving DecidableEq, Repr

def matchesCheckpoint (basis : Basis) (checkpoint : Option Nat) (delta : CheckpointDelta) : Bool :=
  delta.basis == basis && delta.predecessor == checkpoint

inductive Kind where
  | captured | directory
  | removed (descendants : Bool)
  | unavailable (descendants : Bool) (code : String)
  deriving DecidableEq, Repr

structure Observation where
  ordinal : Nat
  path : Path
  kind : Kind
  deriving DecidableEq, Repr

def covers (observation : Observation) (path : Path) : Bool :=
  let descendants := match observation.kind with
    | .removed includeDescendants | .unavailable includeDescendants _ => includeDescendants
    | .captured => true
    | .directory => false
  if descendants then containsPath observation.path path else observation.path == path

/-- Resolve a staged or previously staged file once. An ordered, later
    verified child capture wins over an earlier subtree retirement. A later
    unavailable subtree retires the earlier child. An ordinal collision is
    invalid input before dispatch. A superseded capture never enters this plan. -/
def finalObservation (ordered : List Observation) (path : Path) : Option Observation :=
  ordered.foldl (fun selected observed => if covers observed path then some observed else selected) none

def orderedBatch (observed : List Observation) : Bool :=
  (observed.map Observation.ordinal).Pairwise (· < ·) &&
    observed.all (fun observation => observation.path.all validComponent)

/-- One path-keyed snapshot per admitted control tree. Folder digests are
    recomputed from direct children, deepest first, never copied from a
    proposed checkpoint delta. -/
abbrev Snapshot := List (Path × Entry)

structure ChildDigest where
  name : String
  kind : String
  digest : String

def applyChange (rows : Snapshot) : CheckpointChange → Snapshot
  | .upsert path entry =>
    let replacementIsFile := match entry with | .file .. => true | .folder .. => false
    (path, entry) :: rows.filter fun (oldPath, oldEntry) =>
      oldPath != path && !(replacementIsFile && containsPath path oldPath) &&
        !(match oldEntry with
          | .file .. => containsPath oldPath path
          | .folder .. => false)
  | .remove path descendants => rows.filter fun row =>
    if descendants then !containsPath path row.1 else row.1 != path

private def folderPaths (rows : Snapshot) : List Path :=
  let parents := rows.flatMap fun (path, _) => (List.range path.length).map (path.take ·)
  let known := rows.filterMap fun (path, entry) => match entry with
    | .folder _ => some path
    | .file .. => none
  (parents ++ known).eraseDups.mergeSort (fun a b => a.length >= b.length)

private def childDigest (parent : Path) : Path × Entry → Option ChildDigest
  | (path, entry) => do
    if path.length != parent.length + 1 || !containsPath parent path then none else
      let name ← path.getLast?
      match entry with
      | .folder hash => some ⟨name, "folder", hash⟩
      | .file hash _ _ => some ⟨name, "file", hash⟩

def rebuildFolders (hashFolder : List ChildDigest → String) (rows : Snapshot) : Snapshot :=
  (folderPaths rows).foldl (fun current path =>
    let children := (current.filterMap (childDigest path)).mergeSort
      (fun a b => compare a.name b.name != .gt)
    applyChange current (.upsert path (.folder (hashFolder children)))) rows

def deriveDelta (hashFolder : List ChildDigest → String) (basis : Basis) (predecessor : Option Nat)
    (prior : Snapshot) (changes : List CheckpointChange) : CheckpointDelta :=
  let final := rebuildFolders hashFolder (changes.foldl applyChange prior)
  let folderUpdates := final.filterMap fun (path, entry) => match entry with
    | .folder _ => some (.upsert path entry)
    | .file .. => none
  let rootDigest := (final.find? fun row => row.1.isEmpty).bind fun (_, entry) => match entry with
    | .folder hash => some hash
    | .file .. => none
  ⟨basis, predecessor, rootDigest, changes ++ folderUpdates⟩

private def child : Observation := ⟨3, ["a", "AN-S-1.md"], .captured⟩
private def lost : Observation := ⟨2, ["a"], .unavailable true "CARRIER_READ_FAILED"⟩
private def afterChild : Observation := { lost with ordinal := 4 }
private def basis : Basis := ⟨"project", "root-id", "AN-", 2⟩
private def version : FileVersion := ⟨"file-id", "token", true⟩

#guard permitsRegistration ["p", "ab"] [["p", "a"]]
#guard !permitsRegistration ["p", "a", "child"] [["p", "a"]]
#guard !permitsRegistration ["p", ".."] []
#guard orderedBatch [lost, child] && !orderedBatch [child, lost]
#guard finalObservation [lost, child] child.path == some child
#guard finalObservation [child, afterChild] child.path == some afterChild
#guard (finalObservation [lost] ["ab", "AN-S-2.md"]).isNone
#guard canReuse basis basis version version
#guard !canReuse basis basis version { version with trusted := false }
#guard !canReuse basis { basis with rootIdentity := "replacement" } version version
#guard matchesCheckpoint basis (some 4) ⟨basis, some 4, none, []⟩
#guard !matchesCheckpoint basis (some 4) ⟨basis, some 3, none, []⟩
#guard (deriveDelta (fun children => toString children.length) basis (some 4)
  [([], .folder "old"), (["a"], .folder "old-a")]
  [.remove [] true]).resultRootDigest.isNone
#guard (deriveDelta (fun children => toString children.length) basis (some 4)
  [([], .folder "old"), (["a"], .folder "old-a")]
  [.remove ["a"] true, .upsert ["a", "AN-S-1.md"] (.file "bytes" version .staged)]).resultRootDigest == some "1"
#guard (rebuildFolders (fun _ => "hash") (applyChange
  [(["a"], .folder "old"), (["a", "child"], .file "old-child" version .staged)]
  (.upsert ["a"] (.file "new-file" version .staged)))).any (fun (path, entry) =>
    path == ["a"] && entry == .file "new-file" version .staged)
#guard !(applyChange [(["a"], .file "old-file" version .staged)]
  (.upsert ["a", "child"] (.file "new-child" version .staged))).any (fun row => row.1 == ["a"])
#guard finalObservation [child, ⟨4, ["a"], .captured⟩] child.path == some ⟨4, ["a"], .captured⟩

end Anechoic.Programmatic.C211PathCheckpoint

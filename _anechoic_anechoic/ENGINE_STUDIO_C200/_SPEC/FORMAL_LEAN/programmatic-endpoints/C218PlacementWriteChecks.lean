import C218PlacementFixtures

namespace C218FilesystemPlacement

open Fixtures

#guard (resolve binding sample "C00").toOption.any (fun p =>
  (destinationDirectory p .active 0 ["SWE"]).toOption == some Fixtures.control &&
  (destinationDirectory p .draft 2 ["SWE"]).toOption == some (Fixtures.control ++ ["01_draft"]) &&
  refused .badModelPlacement (destinationDirectory p .active (-1) ["SWE"]))
#guard (resolve binding sample "C221").toOption.any (fun p =>
  (destinationDirectory p .active 1 ["SWE"]).toOption == some (query ++ [tierOne]) &&
  (destinationDirectory p .active 2 ["DES", "dom"]).toOption == some (query ++ ["_DES", "DOM"]) &&
  (destinationDirectory p .draft 2 ["SWE"]).toOption == some (query ++ ["01_draft"]) &&
  (destinationDirectory p .ready 2 ["SWE"]).toOption == some (query ++ ["02_ready"]) &&
  (destinationDirectory p .archived 2 ["SWE"]).toOption == some (query ++ ["09_archived"]))

private def guarded (f : Placement → Planned → Bool) : Bool :=
  (resolve binding sample "C221").toOption.any fun placement =>
    let filename := "AN-S-1234@2-draft-SWE-EXAMPLE--example.md"
    f placement ⟨"C221", placement, .draft, 2, ["SWE"], filename, query ++ ["01_draft", filename]⟩

#guard guarded (fun current plan => (recheck binding plan sample current.directory).isOk)
#guard guarded (fun current plan => refused .stale (recheck binding plan sample { current.directory with key := "changed" }))
#guard guarded (fun current plan => refused .stale (recheck binding plan { sample with declarations :=
    [c200, { c206 with carrier := { c206.carrier with content := "changed bytes" } }, c221] } current.directory))
#guard guarded (fun current plan => refused .stale (recheck binding plan { sample with candidates :=
    [directory studio, directory backend, directory renamed] } current.directory))
#guard guarded (fun current plan => refused .wrongDestination (recheck binding { plan with destination :=
    current.directory.path ++ ["09_archived", plan.nativeFilename] } sample current.directory))
#guard guarded (fun current plan => refused .wrongDestination (recheck binding { plan with destination :=
    ["foreign", plan.nativeFilename] } sample current.directory))
#guard guarded (fun current plan => refused .duplicateDirectory (recheck binding plan
    { sample with candidates := sample.candidates ++ [directory renamed] } current.directory))


end C218FilesystemPlacement

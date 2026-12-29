import C218PlacementFixtures

namespace C218FilesystemPlacement

open Fixtures

#guard (resolve binding sample "C00").toOption.any (fun p => p.directory.path == Fixtures.control && p.links.isEmpty)
#guard (resolve binding sample "C221").toOption.any (fun p => p.directory.path == query &&
    p.links.map (·.declaration.carrier.file.path) == [c200.carrier.file.path, c206.carrier.file.path, c221.carrier.file.path])
#guard (resolve binding { sample with declarations := [c200, c206,
    decl (backend ++ ["_DES", "DOM"]) "C221" "C206" "AN-S-5328" 2 ["DES", "dom"]] } "C221").isOk
-- The directory is observed, not synthesized from the authored name, layer, or declaration basename.
#guard (resolve binding { sample with candidates := [directory studio, directory backend, directory renamed] }
    "C221").toOption.any (fun p => p.directory.path == renamed)

#guard refused .duplicateDeclaration (resolve binding { sample with declarations :=
  sample.declarations ++ [decl (backend ++ ["_SWE"]) "C221" "C206" "AN-S-9999" 2 ["SWE"]] } "C221")
#guard refused .missingDeclaration (resolve binding { sample with declarations :=
  [c200, c206, { c221 with status := .archived }] } "C221")
#guard refused .duplicateDirectory (resolve binding { sample with candidates :=
  sample.candidates ++ [directory renamed] } "C221")
#guard refused .unsafeDirectory (resolve binding { sample with candidates :=
  [directory studio, directory backend, { directory query with kind := .symlink }] } "C221")
#guard refused .unsafeDirectory (resolve binding { sample with candidates :=
  [directory studio, directory backend, directory (studio ++ ["MISPLACED_C221"])] } "C221")
#guard refused .wrongSourceBucket (resolve binding { sample with declarations := [c200, c206,
    decl (query ++ ["_SWE"]) "C221" "C206" "AN-S-5328" 2 ["SWE"]] } "C221")
#guard refused .badDeclaration (resolve binding { sample with declarations := [c200, c206,
    { c221 with headerContainer := "C200" }] } "C221")
#guard refused .badDeclaration (resolve binding { sample with declarations := [c200, c206,
    { c221 with carrier := { c221.carrier with nativeFilename := "AN-S-5328-SWE-COMPONENT_DECLARATION--mismatch.md" } }] } "C221")
#guard refused .invalidBinding (resolve binding { sample with binding := { binding with instanceId := "foreign" } } "C221")
private def foreignAnchor := carrier (root ++ ["AN-S-3037-SWE-PROJECT_DECLARATION--other.md"]) "AN-S-3037"
#guard refused .invalidBinding (resolve binding
  { sample with anchor := { anchor with carrier := foreignAnchor } } "C00")
#guard refused .incomplete (resolve binding { sample with complete := false } "C221")
#guard refused .disconnected (resolve binding { sample with declarations := [c200, c206,
    { c221 with parent := "C221", headerContainer := "C221" }] } "C221")


end C218FilesystemPlacement

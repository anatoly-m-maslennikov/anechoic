import C218FilesystemPlacement

namespace C218FilesystemPlacement.Fixtures

def root := ["project"]
def control := root ++ ["_anechoic_anechoic"]
def studio := control ++ ["ENGINE_STUDIO_C200"]
def backend := studio ++ ["API_BACKEND_C206"]
def query := backend ++ ["IWE_CONSOLE_SERVICES_C221"]
def tierOne := "01_TIER_1_ARCHITECTURE"
def projectFile := root ++ ["AN-S-3037-SWE-PROJECT_DECLARATION--declare-anechoic.md"]

def binding : Binding := ⟨root, control, projectFile, "selected-project", "runtime", "instance", "AN", "shipped"⟩
def carrier (path : Path) (id : String) : Carrier :=
  ⟨⟨path, .regular, "inode:" ++ id⟩, id, 1, path.getLastD "", "bytes:" ++ id⟩
def directory (path : Path) : Observed := ⟨path, .directory, String.intercalate "/" path⟩
def anchor : ProjectAnchor := ⟨carrier projectFile "AN-S-3037", "C00", "C00", true⟩
def decl (base : Path) (cid parent atom : String) (tier : Int) (vp : List String) : Declaration :=
  ⟨carrier (base ++ [atom ++ "-SWE-COMPONENT_DECLARATION--example.md"]) atom,
    cid, parent, parent, .active, tier, vp, true⟩
def c200 := decl (control ++ [tierOne]) "C200" "C00" "AN-S-5307" 1 ["SWE"]
def c206 := decl (studio ++ ["_SWE"]) "C206" "C200" "AN-S-5313" 2 ["SWE"]
def c221 := decl (backend ++ ["_SWE"]) "C221" "C206" "AN-S-5328" 2 ["SWE"]
def sample : Snapshot :=
  ⟨binding, anchor, directory control, ⟨tierOne⟩, [c200, c206, c221],
   [directory studio, directory backend, directory query], true⟩

def renamed := backend ++ ["observed-local-directory_C221"]
def refused (expected : Failure) (actual : Except Failure α) : Bool :=
  match actual with | .error reason => reason == expected | .ok _ => false


end C218FilesystemPlacement.Fixtures

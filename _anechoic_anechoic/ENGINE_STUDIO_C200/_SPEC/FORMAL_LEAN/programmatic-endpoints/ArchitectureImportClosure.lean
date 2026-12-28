import Lean

open Lean

partial def importClosure (seen : Std.HashSet Name) (pending : List Name) : IO Unit := do
  match pending with
  | [] => pure ()
  | mod :: rest =>
    if seen.contains mod then return ← importClosure seen rest
    let path ← findOLean mod
    let (data, _) ← readModuleData path
    IO.println (Json.compress (toJson (mod.toString, path.toString)))
    importClosure (seen.insert mod) ((data.imports.map (·.module)).toList ++ rest)

def main (roots : List String) : IO Unit := do
  if roots.isEmpty then throw (IO.userError "Expected checked Architecture import roots")
  initSearchPath (← findSysroot)
  importClosure {} (roots.map String.toName)

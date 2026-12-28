import RuntimeFixtures

namespace Anechoic.Programmatic

example : step shipped startupInput {} (.startAnechoic "watcher") = none ∧
    run shipped startupInput {} (bootstrapReady ++ [.startImplementation implementationStart]) = none := by decide

example : run shipped startupInput {} (startup ++ [.commitForeground foregroundCommit]) = none ∧
    (run shipped startupInput {} bootstrapReady).map
      (fun runtime => (runtime.apiReady, runtime.archiveComplete)) = some (true, false) ∧
    (let reload := startup ++ [.commitStaging stagedForeground, .acceptManifest manifestCommit,
        .acceptManifest { manifestCommit with previousManifest := "manifest-2", manifest := "manifest-3" }]
     (run shipped startupInput {} (reload ++ [.commitForeground foregroundCommit])).map
       (fun state => (state.foregroundReadyFor runtimeScope, state.archiveComplete, state.config.map BootInput.manifest)) =
       some (true, false, some "manifest-3") ∧
     run shipped startupInput {} (reload ++
       [.commitForeground { foregroundCommit with manifest := "manifest-3" }]) = none) := by decide

def exampleActivation : FormalActivationInputs :=
  ⟨runtimeScope, formalInput.manifest, formalInput.anechoicGeneration, formalInput.hashes⟩

example : (run shipped startupInput {} (bootstrapReady ++ formalCandidate)).bind RuntimeState.activeModel =
    some "bootstrap" := by decide

example : (run shipped startupInput {} (bootstrapReady ++ formalCandidate ++
    [.activateFormal exampleFormalBasis exampleActivation, .startImplementation implementationStart])).map
    RuntimeState.implementationRunning = some true := by decide

example : run shipped startupInput {} (bootstrapReady ++ [.stopProject runtimeScope, .loadBootstrap startupInput]) =
    none ∧ step shipped startupInput {} (.loadBootstrap { startupInput with anechoicRoots := ["other"] }) =
    none := by decide

example :
    (run shipped startupInput {} (bootstrapReady ++ [.beginFormal formalInput, .commitModel modelCommit,
      .rejectFormal formalInput "Structure failed"])).map
      (fun state => (state.apiReady, state.formalBuild, state.projectionModel)) =
    some (true, .idle, some modelCommit.output) := by decide

end Anechoic.Programmatic

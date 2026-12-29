import StartupLoaderAdoption

namespace Anechoic.Programmatic.SourceLoaderWire.StartupAdoption.Checks

open DatabaseStartupReview

private def project : ProjectBinding :=
  ⟨⟨"project", "runtime", "instance"⟩, "/p/.anechoic", "manifest", ⟨"/db/project"⟩,
    "storage", "server", "watcher", ["/p/.anechoic"], some "/p/project.md"⟩

private def original : Binding :=
  ⟨"launch", ⟨project, "attempt"⟩, ⟨⟨"project", "runtime", "instance", "db", "storage", "server"⟩,
    "startup", "attempt", "g0", "canonical", "initial-artifact"⟩⟩

private def start : StartExpectation :=
  ⟨project, "attempt", "g0", ⟨"canonical", "initial-artifact"⟩⟩

private def initial : CheckedProgram String := ⟨original, start.projection, "initial code"⟩

private def finalProgram : CheckedProgram String :=
  ⟨original, ⟨"final-model", "final-artifact"⟩, "final code"⟩

private def issue : RefreshIssue :=
  ⟨"job", project.database, "server", "storage", "c217-writer", "job/atoms"⟩

private def commit : RefreshCommit :=
  ⟨⟨"job", "job/atoms", original.foreground,
      { original.foreground with model := "final-model", artifact := "final-artifact" }⟩,
    ⟨issue.writer_id, "job/atoms", "native-commit"⟩⟩

private def same : PreparedBasis := ⟨original, .initial, "attempt/stage", "structure-run", "canonical-structure"⟩

private def change : PreparedBasis :=
  ⟨original, .changed "job" "job/atoms" finalProgram.projection, "job/atoms", "structure-run", "final-structure"⟩

private def unchanged : Inputs String :=
  ⟨some ⟨original.foreground, "attempt/stage"⟩, ⟨original.foreground, .noApplicableConfig⟩,
    none, none, none, some same⟩

private def changed : Inputs String :=
  { unchanged with
    model := ⟨original.foreground, .checkedModel "final-model" "final-artifact"⟩
    issuedRefresh := some issue
    committedRefresh := some commit
    finalProgram := some finalProgram
    prepared := some change }

private def buffered : Option (Barrier String Nat) := do
  let held ← arm original start initial
  let held := retain held original.registration 1
  let held := retain held { original.registration with attempt_id := "another-watcher-registration" } 99
  return retain held original.registration 2

private def decision (prepared : PreparedBasis) (inputs : Inputs String)
    (signal : StartupSignal := .observing) : Option (Barrier String Nat) := do
  settle (← buffered) ⟨prepared⟩ signal inputs

private def verifiesFirst (state : Option (Barrier String Nat)) (prepared : PreparedBasis) (code : String) : Bool :=
  (state.bind fun opened => do
    let (first, remaining) ← takeFirst opened
    return assessAdoption prepared (observation opened) == .matched &&
      assessAdoption prepared (observation remaining) == .matched &&
      first.program == code && first.predecessor == "g0" && first.binding == original &&
      first.observation == 1 && remaining.queued == [2] && (takeFirst remaining).isNone &&
      (settle opened ⟨prepared⟩ .observing changed).isNone).getD false

private def closedAs (result : Option (Barrier String Nat)) (expected : AdoptionAssessment) : Bool :=
  result.any fun closed => assessAdoption change (observation closed) == expected &&
    closed.queued == [1, 2] && (takeFirst closed).isNone &&
    (settle closed ⟨change⟩ .observing changed).isNone

#guard (buffered.any fun held => held.queued == [1, 2] && (takeFirst held).isNone &&
    assessAdoption change (observation held) == .pending) &&
  closedAs (decision same { unchanged with prepared := none }) .refused &&
  closedAs (decision change { changed with prepared := none }) .refused

#guard verifiesFirst (decision same unchanged) same "initial code" &&
  verifiesFirst (decision change changed) change "final code"

#guard let sameModel := { unchanged with model := ⟨original.foreground, .checkedModel "canonical" "different-artifact"⟩ }
  (decision same sameModel).any fun opened =>
    match opened.phase with
    | .openWith .initial _ false => true
    | _ => false

#guard let other := { original with registration := { original.registration with attempt_id := "other" } }
  let result : Option (Barrier String Nat) := arm other start { initial with binding := other }
  result.isNone

#guard closedAs (decision change changed .refused) .refused &&
  closedAs (decision change changed .unknownExchange) .unknown &&
  closedAs (decision change changed .stopped) .stopped

#guard [ { changed with foreground := none }, { changed with issuedRefresh := none },
    { changed with committedRefresh := none }, { changed with finalProgram := none },
    { changed with issuedRefresh := some { issue with database := ⟨"/db/other"⟩ } },
    { changed with issuedRefresh := some { issue with server := "other" } },
    { changed with issuedRefresh := some { issue with storage := "other" } } ].all
  (fun bad => closedAs (decision change bad) .refused)

#guard closedAs (decision same changed) .refused &&
  closedAs (decision same { unchanged with committedRefresh := some commit }) .refused &&
  closedAs (decision { change with binding := { original with launch := "foreign" } } changed) .refused &&
  [ { change with structureAttempt := "other" }, { change with structureBasis := "other" },
    { change with publication := "old-job/atoms" }, { change with binding := { original with launch := "foreign" } } ].all
  (fun mismatched => closedAs (decision change { changed with prepared := some mismatched }) .refused) &&
  [ { change with structureBasis := " " }, { change with structureAttempt := " " },
    { change with publication := "old-job/atoms" }, { change with activation := .initial } ].all
  (fun invalid => closedAs (decision invalid { changed with prepared := some invalid }) .refused) &&
  (let invalid := { same with publication := "job/atoms" };
    closedAs (decision invalid { unchanged with prepared := some invalid }) .refused)

#guard [ { commit with selection := { commit.selection with job := "other" } },
    { commit with selection := { commit.selection with publication := "other" } },
    { commit with selection := { commit.selection with effective := { commit.selection.effective with generation := "g1" } } },
    { commit with receipt := { commit.receipt with connection_id := "foreign-writer" } },
    { commit with receipt := { commit.receipt with transaction_id := "old-job/atoms" } },
    { commit with receipt := { commit.receipt with commit_id := "" } } ].all
  (fun bad => closedAs (decision change { changed with committedRefresh := some bad }) .refused)

#guard [ { finalProgram with projection := { finalProgram.projection with model := "different" } },
    { finalProgram with projection := { finalProgram.projection with artifact := "different" } },
    { finalProgram with binding := { original with registration := { original.registration with attempt_id := "other" } } } ].all
  (fun bad => closedAs (decision change { changed with finalProgram := some bad }) .refused)

#guard let evidence := AdoptionObservation.adopted ⟨change⟩
  let foreign := { original with foreground := { original.foreground with startup := "another-startup" } }
  assessAdoption change evidence == .matched &&
    assessAdoption same evidence == .uncorrelated &&
    assessAdoption { change with binding := foreign } evidence == .uncorrelated &&
    assessAdoption { change with structureAttempt := "other" } evidence == .uncorrelated &&
    assessAdoption { change with structureBasis := "other" } evidence == .uncorrelated &&
    assessAdoption { change with publication := "other" } evidence == .uncorrelated &&
    assessAdoption change (.unknown foreign) == .uncorrelated

end Anechoic.Programmatic.SourceLoaderWire.StartupAdoption.Checks

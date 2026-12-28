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

private def unchanged : Inputs String :=
  ⟨some ⟨original.foreground, "attempt/stage"⟩, ⟨original.foreground, .noApplicableConfig⟩, none, none, none⟩

private def changed : Inputs String :=
  { unchanged with
    model := ⟨original.foreground, .checkedModel "final-model" "final-artifact"⟩
    issuedRefresh := some issue
    committedRefresh := some commit
    finalProgram := some finalProgram }

private def change : Activation := .changed "job" "job/atoms" finalProgram.projection

private def buffered : Option (Barrier String Nat) := do
  let held ← arm original start initial
  let held := retain held original.registration 1
  let held := retain held { original.registration with attempt_id := "another-watcher-registration" } 99
  return retain held original.registration 2

private def decision (activation : Activation) (inputs : Inputs String)
    (signal : StartupSignal := .observing) (binding : Binding := original) : Option (Barrier String Nat) := do
  settle (← buffered) ⟨binding, activation⟩ signal inputs

private def verifiesFirst (state : Option (Barrier String Nat)) (activation : Activation) (code : String) : Bool :=
  (state.bind fun opened => do
    let (first, remaining) ← takeFirst opened
    return assessAdoption original activation (observation opened) == .matched &&
      assessAdoption original activation (observation remaining) == .matched &&
      first.program == code && first.predecessor == "g0" && first.binding == original &&
      first.observation == 1 && remaining.queued == [2] && (takeFirst remaining).isNone &&
      (settle opened ⟨original, activation⟩ .observing changed).isNone).getD false

private def closedAs (result : Option (Barrier String Nat)) (expected : AdoptionAssessment) : Bool :=
  result.any fun closed => assessAdoption original change (observation closed) == expected &&
    closed.queued == [1, 2] && (takeFirst closed).isNone &&
    (settle closed ⟨original, change⟩ .observing changed).isNone

#guard buffered.any fun held => held.queued == [1, 2] && (takeFirst held).isNone &&
  assessAdoption original change (observation held) == .pending

#guard verifiesFirst (decision .initial unchanged) .initial "initial code"
#guard verifiesFirst (decision change changed) change "final code"

#guard let sameModel := { unchanged with model := ⟨original.foreground, .checkedModel "canonical" "different-artifact"⟩ }
  (decision .initial sameModel).any fun opened =>
    match opened.phase with
    | .openWith .initial false => true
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

#guard closedAs (decision .initial changed) .refused &&
  closedAs (decision .initial { unchanged with committedRefresh := some commit }) .refused &&
  closedAs (decision change changed (binding := { original with launch := "foreign" })) .refused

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

#guard let evidence := AdoptionObservation.adopted ⟨original, change⟩
  let foreign := { original with foreground := { original.foreground with startup := "another-startup" } }
  assessAdoption original change evidence == .matched &&
    assessAdoption original .initial evidence == .uncorrelated &&
    assessAdoption foreign change evidence == .uncorrelated &&
    assessAdoption original change (.unknown foreign) == .uncorrelated

end Anechoic.Programmatic.SourceLoaderWire.StartupAdoption.Checks

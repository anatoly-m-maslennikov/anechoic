---
Atom Family: SPEC
Atom ID: AN-S-5928
Context:
  Template: policy
  Specification:
    Tier: 2
    Viewpoint: SWE
Relations:
  IS_CONTAINED_BY: C200
State:
  Status: active
  Version: 1
---

## Summary

Expose endpoints at process boundaries

## Claim

A resident process exposes a CLI entry point for startup. Once Ready, the
process serves its declared request endpoints over IPC or HTTP. A request
endpoint is not a second way to launch the process. Use only the wire
endpoints the process declares; this policy does not add any.

An in-process Component or library exposes its declared import interface to
code in the same process. It does not expose a CLI entry point or an IPC or
HTTP listener of its own. Logic delegated to such a Component through a
wire endpoint is reached through the hosting process's declared endpoint.

A short-lived task process enters through its CLI invocation, settles the
requested work, and exits. It does not expose a resident listener.

For the ANECHOIC Loader, the CLI starts the resident process, and IPC
registers or unregisters a Project without starting or stopping that
process. Watcher events and staging calls remain owner-local.

## Formal Claim

```lean
namespace FormalSpec.Api.ProcessInterface

inductive Role where
  | resident | task | inProcess | library

inductive Exposure where
  | launchCli | requestIpc | requestHttp | declaredImport
  deriving DecidableEq

def requiredEntry : Role → Exposure
  | .resident | .task => .launchCli
  | .inProcess | .library => .declaredImport

def allowed : Role → Exposure → Bool
  | .resident, .launchCli | .resident, .requestIpc | .resident, .requestHttp => true
  | .task, .launchCli | .inProcess, .declaredImport | .library, .declaredImport => true
  | _, _ => false

def conforms (role : Role) (exposed : List Exposure) : Bool :=
  exposed.contains (requiredEntry role) && exposed.all (allowed role)

#guard conforms .resident [.launchCli, .requestIpc]
#guard conforms .resident [.launchCli, .requestHttp]
#guard !conforms .resident [.requestHttp]
#guard conforms .task [.launchCli] && !conforms .task [.launchCli, .requestIpc]
#guard conforms .inProcess [.declaredImport] && !conforms .inProcess [.declaredImport, .requestIpc]
#guard conforms .library [.declaredImport] && !conforms .library [.declaredImport, .requestHttp]

end FormalSpec.Api.ProcessInterface
```

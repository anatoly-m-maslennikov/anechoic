#!/bin/sh
set -eu

statement_check=0
source_plan=0
case "${1-}" in
    --statement-limit) statement_check=1; shift ;;
    --source-plan) statement_check=1; source_plan=1; shift ;;
esac
case "$source_plan:$statement_check:$#" in
    0:0:1|0:0:2|0:0:3|0:1:1|1:1:2) ;;
    *) printf '%s\n' 'Usage: sh verify.sh LEAN [CONTRACT_COMPARISON_JSON [VERIFIED_C213_PACKAGE]] | sh verify.sh --statement-limit LEAN | sh verify.sh --source-plan ABS_OUTPUT ABS_ACTIVE_PINS' >&2; exit 2 ;;
esac
if [ "$source_plan" = 1 ]; then
    plan_output=$1
    plan_pins=$2
    case "$plan_output:$plan_pins" in
        /*:/*) ;;
        *) printf '%s\n' 'Source plan requires absolute output and Active pin paths.' >&2; exit 2 ;;
    esac
    set -- /no-source-plan-lean
fi
contract_comparison=${2-}
ready_review=${ANECHOIC_STUDIO_READY_REVIEW:-0}
case "$ready_review" in
    0|1) ;;
    *) printf '%s\n' 'ANECHOIC_STUDIO_READY_REVIEW must be 0 or 1.' >&2; exit 2 ;;
esac
if [ "$ready_review" = 1 ] && { [ "${ANECHOIC_STUDIO_INCLUDE_DRAFTS:-0}" = 1 ] ||
        [ -n "$contract_comparison${ANECHOIC_STAGE1_EFFECT_CASES-}" ]; }; then
    printf '%s\n' 'Ready Architecture review cannot be combined with Drafts, Active Canon comparison or Stage 1 effect export.' >&2
    exit 2
fi
review_plan=
if [ "$statement_check" = 1 ] && [ "$source_plan" = 0 ]; then
    review_plan=${ANECHOIC_STUDIO_REVIEW_PLAN-}
    case "$review_plan" in
        ''|/*) ;;
        *) printf '%s\n' 'ANECHOIC_STUDIO_REVIEW_PLAN must be an absolute plan.json path.' >&2; exit 2 ;;
    esac
fi
if { [ "$source_plan" = 1 ] || [ -n "$review_plan" ]; } &&
        { [ "$ready_review" != 0 ] || [ "${ANECHOIC_STUDIO_INCLUDE_DRAFTS:-0}" != 0 ]; }; then
    printf '%s\n' 'Source plans require exact Active selection, without Draft or Ready overlays.' >&2
    exit 2
fi
settlement_cases=${ANECHOIC_DB_SETTLEMENT_CASES-}
case "$settlement_cases" in
    ''|/*) ;;
    *) printf '%s\n' 'ANECHOIC_DB_SETTLEMENT_CASES must be an absolute output path.' >&2; exit 2 ;;
esac
c211_load_cases=${ANECHOIC_C211_LOAD_CASES-}
case "$c211_load_cases" in
    ''|/*) ;;
    *) printf '%s\n' 'ANECHOIC_C211_LOAD_CASES must be an absolute output path.' >&2; exit 2 ;;
esac
c211_atomic_cases=${ANECHOIC_C211_ATOMIC_CASES-}
case "$c211_atomic_cases" in
    ''|/*) ;;
    *) printf '%s\n' 'ANECHOIC_C211_ATOMIC_CASES must be an absolute output path.' >&2; exit 2 ;;
esac
if [ -n "$c211_atomic_cases" ] && [ "$c211_atomic_cases" = "$c211_load_cases" ]; then
    printf '%s\n' 'Active atomic and legacy C211 cases require separate output paths.' >&2
    exit 2
fi
stage1_effect_cases=${ANECHOIC_STAGE1_EFFECT_CASES-}
case "$stage1_effect_cases" in
    ''|/*) ;;
    *) printf '%s\n' 'ANECHOIC_STAGE1_EFFECT_CASES must be an absolute output path.' >&2; exit 2 ;;
esac
if [ "$statement_check" = 1 ] && [ -n "$settlement_cases$c211_load_cases$c211_atomic_cases$stage1_effect_cases${STAGE_ONE_SQL_RECEIPT-}${STAGE_ONE_SQL_PROJECTION_RECEIPT-}" ]; then
    printf '%s\n' 'Static statement checks do not generate cases or export receipts.' >&2
    exit 2
fi
statement_evidence=${ANECHOIC_STUDIO_STATEMENT_EVIDENCE-}
export_architecture_imports=0
if [ -n "$stage1_effect_cases" ] && [ -n "$statement_evidence" ]; then
    if [ "${ANECHOIC_STUDIO_INCLUDE_DRAFTS:-0}" != 0 ] ||
            [ ! -s "$statement_evidence/static-active-carriers.json" ] ||
            ! printf '%s\n' 0 | cmp -s - "$statement_evidence/static.exit"; then
        printf '%s\n' 'Architecture import export requires passing configured Static and Active carrier pins before compilation.' >&2
        exit 2
    fi
    export_architecture_imports=1
fi
lean=$1
# Static shares the exact source emitters and positional roster with verification.
# Only the verification path elaborates the sources or runs compiled controls.
compile_only() {
    if [ "$statement_check" = 0 ]; then "$@"; fi
}
plan_record() {
    printf '%s\000' "$#" "$PWD" "$LEAN_PATH" "$@" >> "$scratch/source-plan.events"
}
check_lean() {
    if [ "$source_plan" = 1 ]; then
        plan_record verifier "$@"
        return
    fi
    if [ "$export_architecture_imports" = 1 ]; then
        for lean_option do
            case "$lean_option" in
                -o)
                    python3 -B "$root/capture_architecture_sources.py" compile "$scratch" "$lean" "$@"
                    return
                    ;;
                --run) break ;;
                -*) ;;
                *) break ;;
            esac
        done
    fi
    compile_only "$lean" "$@"
}
verified() {
    compile_only printf '%s\n' "$@"
}
# Match the physical paths emitted by the policy verifier's Path.resolve(),
# including when an archive is launched through a symlink such as /tmp.
root=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
base="$root/../programmatic-spec"
project=$(CDPATH='' cd -- "$root/../../.." && pwd -P)
if [ "$source_plan" = 1 ]; then
    repo=$(CDPATH='' cd -- "$project/../.." && pwd -P)
else
    repo=$(git -C "$root" rev-parse --show-toplevel)
fi
if [ "$statement_check" = 0 ]; then
    statement_preflight() (
        unset ANECHOIC_DB_SETTLEMENT_CASES ANECHOIC_C211_LOAD_CASES ANECHOIC_C211_ATOMIC_CASES ANECHOIC_STAGE1_EFFECT_CASES
        unset STAGE_ONE_SQL_RECEIPT STAGE_ONE_SQL_PROJECTION_RECEIPT ANECHOIC_STUDIO_REVIEW_PLAN
        sh "$root/verify.sh" --statement-limit "$lean"
    )
    if [ -n "$statement_evidence" ]; then
        statement_started=$(python3 -B -c 'from time import monotonic_ns; print(monotonic_ns() // 1000000)')
        statement_rc=0
        statement_preflight > "$statement_evidence/static-formal-statements.log" 2>&1 || statement_rc=$?
        printf '%s\n' "$statement_rc" > "$statement_evidence/static-formal-statements.exit"
        statement_finished=$(python3 -B -c 'from time import monotonic_ns; print(monotonic_ns() // 1000000)')
        printf '%s\n' "$((statement_finished - statement_started))" > "$statement_evidence/static-formal-statements.elapsed-ms"
        if [ "$statement_rc" -ne 0 ]; then
            printf '%s\n' "Studio formal statement Static failed before compilation. See $statement_evidence/static-formal-statements.log" >&2
            exit "$statement_rc"
        fi
    else
        statement_preflight
    fi
fi
c213_package=
if [ "$statement_check" = 0 ]; then
    c213_package=${3:-"$repo/LAYER_1_META_ONTOLOGY_C9/.lean-build"}
    if [ ! -f "$c213_package/C213.olean" ]; then
        printf '%s\n' "Build the C9 Lean package before verification: $c213_package" >&2
        exit 1
    fi
    c213_package=$(CDPATH='' cd -- "$c213_package" && pwd)
fi
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
if [ "$source_plan" = 1 ] || [ -n "$review_plan" ]; then
    scratch=$(CDPATH='' cd -- "$scratch" && pwd -P)
fi
if [ "$statement_check" = 1 ]; then export PYTHONDONTWRITEBYTECODE=1; fi
mkdir "$scratch/project"
export LEAN_PATH="$scratch:$c213_package"
if [ "$source_plan" = 1 ]; then
    python3 -B "$root/formal_source_plan.py" begin "$repo" "$scratch" "$plan_output" "$plan_pins"
else
    export PATH="$(dirname -- "$lean"):$PATH"
    "$lean" --version
fi

cd "$base"
compile_only shasum -a 256 -c SHA256SUMS >/dev/null
# DatabaseFailure and anechoic_model_types have no edge between them.  Their
# private caches are admitted to $scratch only after both Lean processes finish.
bootstrap_lean() {
    set -- python3 "$root/stage1_lean_parallel.py" --lean "$lean" --source-root "$base" \
        --cache "$scratch" --c213-package "$c213_package"
    if [ "$export_architecture_imports" = 1 ]; then
        set -- python3 -B "$root/capture_architecture_sources.py" bootstrap "$scratch" "$@"
    fi
    "$@"
}
if [ "$source_plan" = 1 ]; then
    python3 -B "$root/formal_source_plan.py" bootstrap "$scratch" "$base"
else
    compile_only bootstrap_lean
fi
# Parser support stays out of the statement roster, but can be imported by the closure.
if [ "$export_architecture_imports" = 1 ] || [ "$source_plan" = 1 ]; then
    check_lean -o "$scratch/FormalStatementCap.olean" FormalStatementCap.lean
else
    "$lean" -o "$scratch/FormalStatementCap.olean" FormalStatementCap.lean
fi
base_modules='compiled_atom_model compiled_model_checks anechoic_model project.compiled_model project.anechoic_model project.anechoic_structure project.anechoic_boundaries project.anechoic_contract project.anechoic_solution EnabledProjects DatabaseAuthority DataRoles FormalActivationInputs RuntimeStartupBasis RuntimeReceipts RuntimeState Runtime Processing FormalWorkHashes Intake FormalAttemptHistory FormalProcessorReceipts Services FileAuthority Manifest Resources RuntimeFixtures RuntimeChecks ServingOwnership MethodStandards'
for m in $base_modules; do
    source=$(printf '%s' "$m" | tr . /)
    check_lean -o "$scratch/$source.olean" "$source.lean"
done

check_lean -DwarningAsError=true FormalActivationChecks.lean
check_lean -DwarningAsError=true RuntimeChildChecks.lean
check_lean -DwarningAsError=true FormalQueueChronologyChecks.lean

policy_root="$root/../policy-library"
registration="$root/../REGISTRATION.json"
verify_policy() {
    if [ "$source_plan" = 1 ]; then
        python3 -B "$root/formal_source_plan.py" policy "$scratch"
        return
    fi
    if [ "$statement_check" = 1 ]; then set -- --sources-only "$@"; fi
    python3 -B "$policy_root/verify.py" "$lean" --report-dir "$scratch/contract-check" "$@"
}
if [ "$ready_review" = 1 ]; then
    registration=$(python3 -B "$policy_root/ready_delivery_review.py" prepare "$scratch/ready-review")
    verify_policy --ready-review-dir "$scratch/ready-review"
else
    verify_policy
fi
contract_modules="$scratch/contract-check/runs/baseline"
export LEAN_PATH="$scratch:$contract_modules:$c213_package"
beta_atom() {
    if [ "$ready_review" = 1 ]; then
        python3 -B "$policy_root/ready_delivery_review.py" atom "$scratch/ready-review" "$@"
    else
        python3 "$policy_root/studio_atoms.py" "$project" "$@"
    fi
}

check_lean --root="$scratch" -DwarningAsError=true "$scratch/contract-check/component_identities.lean"

cd "$root"
python3 "$root/process_lifecycle_checks.py" "$repo" "$registration" > "$scratch/ProcessRoleAdoption.lean"
check_lean --root="$scratch" -DwarningAsError=true "$scratch/ProcessRoleAdoption.lean"
verified 'PASS exact top-level process lifecycle adoptions'
python3 "$root/stage_one_ddl.py" "$project" --hash-view > "$scratch/CurrentFormalHashesDDL.lean"
check_lean --root="$scratch" -DwarningAsError=true -o "$scratch/CurrentFormalHashesDDL.olean" "$scratch/CurrentFormalHashesDDL.lean"
modules='RebuildTargets RoutePolicy StudioShapes LifecycleFilePlan Processors EngineRuntime LoaderContracts DbServer AnechoicLoader ImplementationLoader ProjectModel ProjectStructure Architecture ImplementationAnalysis AtomProjection AtomRevisionPolicy AtomArchivePolicy EpicLifecyclePolicy AtomLifecycle ComponentLifecycle SpecBindLifecycle ApiBackend Mcp IweConsole DbAdapter FileAdapter FileRouting WorkbenchInputs WorkbenchShapes WorkbenchQuery WorkbenchWorkspace Inventory CurrentBindings SchemaChecks WorkbenchReplySemantics ReplyChecks RebuildDispatch LifecycleFileOutcome LifecycleFileBatch WorkbenchHandoff ServiceRouting CatalogBindings ServiceRoutingChecks OwnerHandoff EpicPromotion WorkbenchViewState ComponentContracts EntryManifest RuntimeEntries PipelineEntries ServiceEntries ConsoleEntries CompleteInventory ErrorPolicy StorageContract ProjectDataCatalog PipelineDataFlow FormalProcessing ToolFileOutcome ResultDelivery EndpointAdmission RuntimeSupervision LifecycleChecks'
set -- "$base/DatabaseFailure.lean" "$contract_modules"/Policies/*.lean
for m in $base_modules anechoic_model_types; do
    source=$(printf '%s' "$m" | tr . /)
    set -- "$@" "$base/$source.lean"
done
for m in $modules ForegroundTransactions AnechoicStageSql AnechoicLoadSolution C211ForegroundCompletion C211AtomicStagePlan PublishedAtomSchema ParsedAtomRows AtomSectionProjection AtomProjectionCommands AtomProjectionSolution AtomProjectionScoped DraftAtomProjectionScoped DraftC217StageSelection DraftC217Publication PrepareSchemaSolution CanonOwnedTables OwnedSchemaAdmission OwnedSchemaSolution BootstrapModelSolution DraftC213OwnedBootstrap DraftC213StartupConfig C204 \
    FileAdapterTypes FileAdapterReadSolution FileAdapterWriteSolution C210 CanonAttemptStore CanonAttemptFixtures RuntimeReadiness RuntimeEndpoint LoaderWire LoaderStartOwnerDraft LoaderStopOwnerDraft RuntimeProjectAdmission RuntimeWatcher RuntimeStop RuntimeStart RuntimeHashDiscovery RuntimeFormalDispatch RuntimeManifestReload \
    C211PathCheckpoint C211ProjectionHandoff C211 DraftC201CanonicalStart C201; do
    check_lean -o "$scratch/$m.olean" "$m.lean"
    set -- "$@" "$m.lean"
done

processors="$repo/ENGINE_STUDIO_C200/PROCESSORS_C204"
model_sources="$processors/PROJECT_MODEL_C213/lean_engine"
projection_sources="$processors/ATOM_AND_RELATION_PROJECTION_C217"
c217_support="$project/PROCESSORS_C204/ATOM_AND_RELATION_PROJECTION_C217/01_draft"
for source in "$model_sources/ProjectionBodySql.lean" "$model_sources/ProjectionJsonStringSql.lean" \
    "$model_sources/ProjectionJsonObjectSql.lean" "$model_sources/ProjectionContainmentSql.lean" \
    "$model_sources/ProjectionTemplateSql.lean" "$model_sources/ProjectionStage1Sql.lean" \
    "$model_sources/ProjectionMaintenanceSql.lean" "$projection_sources/Stage1PublicationSql.lean" \
    "$projection_sources/Stage1ProjectionPlan.lean" "$c217_support/DraftC217RetainedRefresh.lean" \
    "$c217_support/DraftC217RetainedPublication.lean" "$c217_support/DraftC217StartupRefreshCompletion.lean"; do
    module=${source##*/}
    check_lean --root="${source%/*}" -DwarningAsError=true -o "$scratch/${module%.lean}.olean" "$source"
    set -- "$@" "$source"
done
for m in C217StartupRefreshTask C217; do
    check_lean -DwarningAsError=true -o "$scratch/$m.olean" "$m.lean"
    set -- "$@" "$m.lean"
done
for check in C217StartupRefreshTaskChecks C217StartupRefreshCatalogChecks; do
    check_lean -DwarningAsError=true "$check.lean"
    set -- "$@" "$check.lean"
done
verified 'PASS retained C217 task and fixed catalog checks (not Stage 1 startup)'

check_lean --root="$scratch" -DwarningAsError=true "$scratch/contract-check/authored_endpoints.lean"
{
    cat "$scratch/contract-check/ActiveEndpointSources.lean"
    printf '%s\n' 'open Anechoic.Programmatic Anechoic.Programmatic.Endpoint' \
        '#guard activeEndpoints.length == 37 && activeEndpoints.all isAdmittedEndpoint' \
        '#guard ((authoredActiveEndpointSources.filter (fun source => !isAdmittedEndpointKey source.entry.key)).map (·.entry.key)) == [⟨.engineRuntime, "project_readiness"⟩]' \
        '#guard (activeComponentInventory .workbench).groups.flatMap (·.members.map (·.name)) == [queryRun.name]' \
        '#guard [dispatch_processor.name, find_pending_formal_work.name, publishToBeGraph.name].all (fun name => activeEndpoints.any (·.name == name))' \
        '#guard [compileStructure.name, atom_lifecycle_create_update_atom.name, atom_lifecycle_change_atom_status.name].all (fun name => activeEndpoints.any (·.name == name))' \
        '#guard (activeComponentInventory .sourceLoaders).direct.isEmpty' \
        '#guard let names := (activeComponentInventory .anechoicLoader).direct.map (·.declaration.name); names.length == 3 && ["load_anechoic", "start_loaders", "stop_loaders"].all names.contains'
} > "$scratch/ActiveEndpointSources.lean"
check_lean --root="$scratch" -DwarningAsError=true -o "$scratch/ActiveEndpointSources.olean" "$scratch/ActiveEndpointSources.lean"
check_lean -DwarningAsError=true -o "$scratch/AtomLifecycleModelRules.olean" AtomLifecycleModelRules.lean
set -- "$@" AtomLifecycleModelRules.lean
check_lean --root="$root" -DwarningAsError=true -o "$scratch/C200.olean" "$root/C200.lean"

checked_endpoint_paths="$scratch/checked_endpoint_paths.txt"
: > "$checked_endpoint_paths"

extract_lean_section() {
    if [ "$2" = '## Component Contract' ] && grep -qx '## Formal Access' "$1"; then
        extract_lean_section "$1" '## Formal Access' "$3.access"
        extract_lean_section "$1" '## Formal Contract' "$3.contract"
        cat "$3.access" "$3.contract" > "$3"
        return
    fi
    awk -v heading="$2" '
        $0 == heading || ("## Formal " substr(heading, 4)) == $0 ||
            (heading == "## Component Contract" && $0 == "## Formal Contract") { in_section = 1; next }
        in_section && !in_lean && /^## / { exit }
        in_section && $0 == "```lean" { in_lean = 1; next }
        in_lean && $0 == "```" { complete = 1; exit }
        in_lean { print }
        END { if (!complete) exit 1 }
    ' "$1" > "$3" || {
        printf 'Missing Lean block in %s (%s)\n' "$1" "$2" >&2
        return 1
    }
}

check_component_imports() {
    import_origin=$1
    shift
    if [ "$source_plan" != 1 ] && [ "$statement_check" = 1 ]; then return 0; fi
    # Same awk predicate for compile and source-plan. Plans retain all failures
    # so an early EP27/EP28 failure does not hide the remaining source schedule.
    import_rule='
        /^[[:space:]]*((public|meta)[[:space:]]+)*import[[:space:]]/ &&
            $0 !~ /^import C[0-9][0-9][0-9][[:space:]]*$/ {
            print FILENAME ":" FNR ": expected a component ID import" > "/dev/stderr"
            invalid = 1
        }
        END { exit invalid }
    '
    if [ "$source_plan" = 1 ]; then
        if LC_ALL=C awk "$import_rule" "$@" 2> "$scratch/import-rule.result"; then
            :
        else
            python3 -B "$root/formal_source_plan.py" import-failures "$scratch" "$import_origin" "$@"
        fi
    else
        awk "$import_rule" "$@"
    fi
}

for atom_id in AN-S-5837 AN-S-5838 AN-S-5839 AN-S-5840; do
    atom=$(beta_atom "$atom_id")
    name=$(basename "$atom" .md)
    extract_lean_section "$atom" '## Formal Standard' "$scratch/$name.lean"
    check_lean --root="$scratch" -DwarningAsError=true "$scratch/$name.lean"
    set -- "$@" "$scratch/$name.lean"
done

# C206 peer checks consume the selected C218 contract. Compile it first.
c218_manifest="$(beta_atom AN-S-5325)"
extract_lean_section "$c218_manifest" '## Component Contract' "$scratch/AtomLifecycleContract.lean"
check_component_imports "$c218_manifest" "$scratch/AtomLifecycleContract.lean"
check_lean --root="$scratch" -DwarningAsError=true -o "$scratch/AtomLifecycleContract.olean" "$scratch/AtomLifecycleContract.lean"
set -- "$@" "$scratch/AtomLifecycleContract.lean"
for m in Stage1ToolFrontier Stage1BackendSolution WorkbenchResultState ReleaseQueryHandoff ReleaseQueryOwnerSolution; do
    check_lean -DwarningAsError=true -o "$scratch/$m.olean" "$m.lean"
    set -- "$@" "$m.lean"
done

check_lean -DwarningAsError=true -o "$scratch/DraftC201CanonicalPlan.olean" DraftC201CanonicalPlan.lean
set -- "$@" DraftC201CanonicalPlan.lean

c201_manifest="$(beta_atom AN-S-5308)"
extract_lean_section "$c201_manifest" '## Component Contract' "$scratch/c201_contract.lean"
extract_lean_section "$c201_manifest" '## Formal Solution' "$scratch/c201_solution.lean"
check_lean --root="$scratch" -o "$scratch/c201_contract.olean" "$scratch/c201_contract.lean"
check_lean --root="$scratch" -o "$scratch/c201_solution.olean" "$scratch/c201_solution.lean"
set -- "$@" "$scratch/c201_contract.lean" "$scratch/c201_solution.lean"
verified 'PASS selected C201 Component Contract and Solution'


emit_split_contract() {
    python3 - "$@" <<'PYTHON'
import json
from pathlib import Path
import sys

access, contract = (Path(path).read_text() for path in sys.argv[1:3])
for heading, source, names in (
    ("Formal Access", access, ["access"]),
    ("Formal Contract", contract, sys.argv[3:]),
):
    print(f"run_cmd FormalSpec.check_section_definitions {json.dumps(heading)} "
          f"{json.dumps(source, ensure_ascii=False)} {json.dumps(names)}")
print(f"namespace Contract\n{access}{contract}end Contract")
PYTHON
}

emit_entry_contract() {
    if [ "$1" = entryContract ]; then
        cat "$scratch/entry_contract.lean"
    else
        emit_split_contract "$scratch/entry_access.lean" "$scratch/entry_contract.lean" "$2"
    fi
}

check_entry_manifest() {
    entry_source=$1
    entry_module=$2
    entry_kind=${3:-endpoint}
    signature_binder=
    contract_args=
    solution_type=
    case "$entry_kind" in
        canon_builder)
            signature_binder='(binding : FormalSpec.Api.IpcBinding)'
            contract_args=binding
            solution_type="$6.solution_type"
            ;;
        database_endpoint)
            signature_binder='(binding : Anechoic.LocalDatabase.LocalBinding)'
            contract_args=binding
            solution_type="Anechoic.LocalDatabase.SolutionSignature.$6"
            ;;
        foreground_endpoint|bootstrap_seed|canonical_runtime_start)
            signature_binder='(binding : FormalSpec.Api.IpcBinding)'
            contract_args=binding
            solution_type="$6"
            ;;
        gateway_endpoint|lifecycle_endpoint|c211_atomic)
            solution_type="$6"
            ;;
        file_endpoint)
            solution_type="Anechoic.LocalFiles.$6"
            ;;
    esac
    if [ "$entry_kind" = c211_atomic ]; then
        c211_active_path=SOURCE_LOADERS_C203/ANECHOIC_LOADER_C211/_SWE/AN-S-5352-SWE-DECLARED_PACKAGE--load-anechoic.md
        if [ "$entry_source" != "$project/$c211_active_path" ]; then
            printf '%s\n' 'Expected the current C211 EP23 carrier, not a replacement or overlay.' >&2
            return 1
        fi
        if [ "$source_plan" = 1 ]; then
            c211_digest=$(python3 -B -c 'import hashlib, sys; print(hashlib.file_digest(sys.stdin.buffer, "sha256").hexdigest())' < "$entry_source")
        else
            c211_digest=$(shasum -a 256 < "$entry_source")
        fi
    fi
    extract_lean_section "$entry_source" '## Identity' "$scratch/entry_identity.lean"
    extract_lean_section "$entry_source" '## Contract' "$scratch/entry_contract.lean"
    contract_name=entryContract
    case "$(basename "$entry_source")" in
        *-DECLARED_PACKAGE--*)
            extract_lean_section "$entry_source" '## Formal Access' "$scratch/entry_access.lean"
            contract_name="Contract.$5"
            ;;
    esac
    {
        printf '%s\n' 'import SolutionImports'
        if [ "$entry_kind" = c211_atomic ]; then
            printf '%s\n' 'import ActiveEndpointSources'
        fi
        if [ "$entry_kind" = database_endpoint ]; then
            printf '%s\n' 'import DatabaseSolutionSignature'
        fi
        if [ "$entry_kind" = canon_builder ]; then
            printf '%s\n' 'import CanonStageFixtures'
        fi
        cat "$scratch/entry_identity.lean"
        emit_entry_contract "$contract_name" "$5"
        if awk '/^## (Formal )?Solution$/ { found = 1 } END { exit !found }' "$entry_source"; then
            extract_lean_section "$entry_source" '## Solution' "$scratch/entry_solution.lean"
            cat "$scratch/entry_solution.lean"
            if [ -n "$solution_type" ]; then
                cat <<EOF

def entrySolution := @_root_.$5
example : endpoint_identity.key = ⟨.$4, "$5"⟩ := rfl
def expectedSolutionType $signature_binder :=
  $solution_type ($contract_name $contract_args)
EOF
                printf '%s\n' 'run_cmd FormalSpec.check_exact_solution_type `entrySolution `expectedSolutionType'
            fi
            if [ "$entry_kind" = canonical_runtime_start ]; then
                printf '%s\n' 'example : endpoint_identity = ⟨.engineRuntime, "start_project", some .runtime_start_stop⟩ := rfl' \
                    '#guard endpoint_id == "EP11"'
            fi
            if [ "$entry_kind" = c211_atomic ]; then
                printf '%s\n' 'example : endpoint_identity = ⟨.anechoicLoader, "load_anechoic", some .background⟩ := rfl' \
                    '#guard endpoint_id == "EP23"' \
                    '#guard (activeCarrierFor endpoint_identity.owner endpoint_identity.name).any (fun carrier =>' \
                    "  carrier.path == \"$c211_active_path\" && carrier.atom_id == \"AN-S-5352\" &&" \
                    "  carrier.revision == \"6\" && carrier.sha256 == \"${c211_digest%% *}\")"
            fi
            printf '\n%s\n' 'run_cmd FormalSpec.check_endpoint_solutions (some [endpoint_identity.name])'
        else
            if [ -n "$solution_type" ]; then
                printf 'Missing required Solution declaration in %s\n' "$entry_source" >&2
                return 1
            fi
            : > "$scratch/entry_solution.lean"
        fi
    } > "$scratch/$entry_module.lean"
    if [ "$entry_kind" = component_endpoint ] || [ -n "$solution_type" ]; then
        check_component_imports "$entry_source" "$scratch/entry_identity.lean" "$scratch/entry_contract.lean" "$scratch/entry_solution.lean"
        if [ "$contract_name" != entryContract ]; then
            check_component_imports "$entry_source" "$scratch/entry_access.lean"
        fi
    fi
    if [ "$entry_kind" = canon_builder ]; then
        check_lean --root="$scratch" -DwarningAsError=true -o "$scratch/$entry_module.olean" "$scratch/$entry_module.lean"
        {
            printf 'import %s\n' "$entry_module"
            awk '/^open / { print }' "$scratch/entry_identity.lean"
            cat "$root/$7.lean"
        } > "$scratch/${entry_module}_checks.lean"
        check_lean --root="$scratch" -DwarningAsError=true "$scratch/${entry_module}_checks.lean"
    elif [ "$entry_kind" = c211_atomic ]; then
        if [ "$source_plan" != 1 ] && [ "$(shasum -a 256 < "$entry_source")" != "$c211_digest" ]; then
            printf '%s\n' 'C211 EP23 carrier changed during source emission.' >&2
            return 1
        fi
        check_lean --root="$scratch" -DwarningAsError=true -o "$scratch/$entry_module.olean" "$scratch/$entry_module.lean"
    else
        check_lean --root="$scratch" -DwarningAsError=true "$scratch/$entry_module.lean"
    fi
    if [ "$statement_check" = 0 ] && { [ "$entry_kind" = lifecycle_endpoint ] ||
        [ "$entry_kind" = canonical_runtime_start ]; }; then
        {
            printf '%s\n' 'import SolutionImports'
            cat "$scratch/entry_identity.lean"
            emit_entry_contract "$contract_name" "$5"
            cat <<EOF

@[endpoint]
def $5 : Nat := 42
def entrySolution := @_root_.$5
def expectedSolutionType $signature_binder := $solution_type ($contract_name $contract_args)
run_cmd FormalSpec.check_endpoint_solutions (some [endpoint_identity.name])
EOF
            printf '%s\n' 'run_cmd FormalSpec.check_exact_solution_type `entrySolution `expectedSolutionType'
        } > "$scratch/wrong_$entry_module.lean"
        if "$lean" --root="$scratch" -DwarningAsError=true "$scratch/wrong_$entry_module.lean" \
                > "$scratch/wrong_$entry_module.log" 2>&1; then
            printf 'Accepted the wrong Solution type for %s\n' "$entry_source" >&2
            return 1
        fi
        if ! rg -q 'error: Solution has type Nat, expected' "$scratch/wrong_$entry_module.log"; then
            cat "$scratch/wrong_$entry_module.log" >&2
            return 1
        fi
        printf 'PASS %s Contract signature and wrong-type control\n' "$5"
    fi
    if [ "$source_plan" != 1 ] && rg -q '^[[:space:]]*@\[[^]]*\bendpoint\b' "$scratch/entry_solution.lean"; then
        printf '%s\n' "$entry_source" >> "$checked_endpoint_paths"
    fi
}

for module in C202 C209 C202C209SidecarChecks; do
    check_lean -DwarningAsError=true -o "$scratch/$module.olean" "$module.lean"
    set -- "$@" "$module.lean"
done
source_binding_tool="$repo/ENGINE_STUDIO_C200/PROCESSORS_C204/c202_c209_source_extractor.py"
if ! command -v python3 >/dev/null 2>&1 || ! python3 -c 'import sys; raise SystemExit(sys.version_info < (3, 11))'; then
    printf '%s\n' 'C202/C209 source evidence requires Python 3.11+ standard library.' >&2
    exit 1
fi
emit_c202_c209_source_evidence() {
    python3 "$source_binding_tool" extract --repo "$repo" --output "$scratch/c202_c209_source_evidence.json"
    python3 "$source_binding_tool" lean-evidence --evidence "$scratch/c202_c209_source_evidence.json" \
        --output "$scratch/C202C209SourceEvidence.lean"
}
if [ "$source_plan" = 1 ]; then
    # This emits a standalone check (no -o producer) and may build the pinned
    # Rust parser. Leave its actual emission to the unchanged parser-cap mode.
    plan_record deferred "$source_binding_tool" --root="$scratch" -DwarningAsError=true "$scratch/C202C209SourceEvidence.lean"
else
    emit_c202_c209_source_evidence
    check_lean --root="$scratch" -DwarningAsError=true "$scratch/C202C209SourceEvidence.lean"
fi
set -- "$@" "$scratch/C202C209SourceEvidence.lean"
verified 'PASS exact C202/C209 endpoint source units and canonical sidecars (structural identity only)'
check_entry_manifest "$(beta_atom AN-S-5339)" \
    c202_create_database database_endpoint dbServer create_database server
check_entry_manifest "$(beta_atom AN-S-5340)" \
    c202_open_database database_endpoint dbServer open_database open_connection
check_entry_manifest "$(beta_atom AN-S-5341)" \
    c202_execute_query database_endpoint dbServer execute_query execute_sql
check_entry_manifest "$(beta_atom AN-S-5418)" \
    c202_health database_endpoint dbServer health server
check_entry_manifest "$(beta_atom AN-S-5342)" \
    c209_open_read database_endpoint dbAdapter open_read adapter
check_entry_manifest "$(beta_atom AN-S-5343)" \
    c209_open_write database_endpoint dbAdapter open_write adapter
check_entry_manifest "$(beta_atom AN-S-5344)" \
    c209_read_sql database_endpoint dbAdapter read_sql adapter
check_entry_manifest "$(beta_atom AN-S-5345)" \
    c209_write_sql database_endpoint dbAdapter write_sql adapter
check_entry_manifest "$(beta_atom AN-S-5346)" \
    c209_provision_database database_endpoint dbAdapter provision_database adapter
set -- "$@" "$scratch"/c202_*.lean "$scratch"/c209_*.lean
set -- "$@" "$contract_modules/LocalDatabaseTypes.lean" "$contract_modules/LocalDatabase.lean" \
    "$contract_modules/DbServerContract.lean" \
    "$contract_modules/DbAdapterContract.lean" "$contract_modules/DatabaseSolutionSteps.lean" \
    "$contract_modules/DbServerSolution.lean" "$contract_modules/DbAdapterSolution.lean" \
    "$contract_modules/DatabaseSolutionFixtures.lean" "$contract_modules/DatabaseSolutionReadWriteChecks.lean" \
    "$contract_modules/DatabaseSolutionChecks.lean" "$contract_modules/LocalDatabaseAccessChecks.lean" \
    "$contract_modules/LocalDatabaseContractChecks.lean" \
    "$contract_modules/DatabaseConnectionChecks.lean" "$contract_modules/DatabaseSolutionSignature.lean"
verified 'PASS nine C202 and C209 Endpoint Solutions, signatures and settlement checks'
check_lean -DwarningAsError=true C202SettlementCases.lean
set -- "$@" C202SettlementCases.lean
if [ -n "$settlement_cases" ]; then
    check_lean -DwarningAsError=true --run C202SettlementCases.lean "$settlement_cases"
    printf 'Wrote Lean-generated DB settlement cases: %s\n' "$settlement_cases"
fi

c211_entry="$(beta_atom AN-S-5352)"
check_entry_manifest "$c211_entry" \
    c211_load c211_atomic anechoicLoader load_anechoic Anechoic.AnechoicLoad.AtomicReview.solution_type
for module in C211LoadCaseFixtures C211LoadCaseJson; do
    check_lean -DwarningAsError=true -o "$scratch/$module.olean" "$module.lean"
    set -- "$@" "$module.lean"
done
check_lean -DwarningAsError=true --run C211AtomicLoadCases.lean "$scratch/c211-atomic-load-cases.json"
if [ -n "$c211_atomic_cases" ]; then
    cp "$scratch/c211-atomic-load-cases.json" "$c211_atomic_cases"
    printf 'Wrote Active AN-S-5352@6 atomic EP23 cases: %s\n' "$c211_atomic_cases"
fi
set -- "$@" "$scratch/c211_load.lean" C211AtomicLoadCases.lean
verified 'PASS exact Active AN-S-5352@6 EP23 APC signature and three Lean atomic vectors'

check_lean -DwarningAsError=true -o "$scratch/C211DatabaseAlignmentFixtures.olean" C211DatabaseAlignmentFixtures.lean
check_lean -DwarningAsError=true C211DatabaseAlignmentChecks.lean
set -- "$@" C211DatabaseAlignmentFixtures.lean C211DatabaseAlignmentChecks.lean
verified 'PASS legacy C211 staging against C209/C202 formal admission and settlement'
# Retain the staging-only export format. The native checks still require an
# Active @3 carrier, so they are not checks of the @5 formal enrollment.
check_lean -DwarningAsError=true --run C211LoadCases.lean "$scratch/c211-load-cases.json"
if [ -n "$c211_load_cases" ]; then
    cp "$scratch/c211-load-cases.json" "$c211_load_cases"
    printf 'Wrote legacy C211 staging-only cases: %s\n' "$c211_load_cases"
fi
set -- "$@" C211LoadCases.lean

# Regression only: EP23@3 staged first, then C201@4 requested the scoped
# EP28@4 publication. None of these pins supplies an Active entry.
legacy_c211="$project/SOURCE_LOADERS_C203/ANECHOIC_LOADER_C211/09_archived/AN-S-5352@3-SWE-DECLARED_PACKAGE--load-anechoic.md"
legacy_c217="$project/PROCESSORS_C204/ATOM_AND_RELATION_PROJECTION_C217/09_archived/AN-S-5364@4-SWE-DECLARED_PACKAGE--publish-atoms-and-relations.md"
legacy_runtime="$project/09_archived/AN-S-5308@4-SWE-COMPONENT_MANIFEST--declare-engine-runtime.md"
extract_lean_section "$legacy_runtime" '## Formal Solution' "$scratch/c201_legacy_bootstrap.extracted"
# The archived EP17 caller/access proof is about the historical, unfiltered
# declaration. Rebind only that lookup; component_api remains Active-selected.
awk '
    $0 == "    component_api.component.direct.any (fun endpoint =>" {
        sub(/component_api/, "(componentInventory .engineRuntime)")
        rebound++
    }
    { print }
    END { if (rebound != 1) exit 1 }
' "$scratch/c201_legacy_bootstrap.extracted" > "$scratch/c201_legacy_bootstrap.lean" || {
    printf '%s\n' 'Expected exactly one archived C201 EP17 inventory lookup.' >&2
    exit 1
}
check_lean --root="$scratch" -DwarningAsError=true -o "$scratch/c201_legacy_bootstrap.olean" "$scratch/c201_legacy_bootstrap.lean"
extract_lean_section "$legacy_c211" '## Solution' "$scratch/load_solution.lean"
extract_lean_section "$legacy_c217" '## Solution' "$scratch/projection_solution.lean"
{
    printf '%s\n' 'import SolutionImports' 'import C211' 'import C217' 'import atom_validation_fixtures' \
        'open Anechoic.Foreground Anechoic.AnechoicLoad Anechoic.AtomPublication' \
        'open Anechoic.Programmatic (WatcherAdmission)' 'open Anechoic.LocalDatabase (Connection)'
    cat "$scratch/load_solution.lean" "$scratch/projection_solution.lean" ForegroundPipelineFixtures.lean
} > "$scratch/ForegroundPipelineFixtures.lean"
check_lean --root="$scratch" -DwarningAsError=true -o "$scratch/ForegroundPipelineFixtures.olean" "$scratch/ForegroundPipelineFixtures.lean"
check_lean -DwarningAsError=true ForegroundPipelineChecks.lean
check_lean -DwarningAsError=true AtomProjectionScopedChecks.lean
set -- "$@" "$scratch/c201_legacy_bootstrap.lean" "$scratch/ForegroundPipelineFixtures.lean" \
    ForegroundPipelineChecks.lean AtomProjectionScopedChecks.lean
verified 'PASS historical staging-only EP23 and separate C217 publication regression (not Active startup)'

c217_entry="$(beta_atom AN-S-5364)"
check_entry_manifest "$c217_entry" \
    c217_projection foreground_endpoint atomProjection publish_atoms_and_relations Anechoic.AtomPublication.SeparateProcess.solution_type
set -- "$@" "$scratch/c217_projection.lean"

check_entry_manifest "$(beta_atom AN-S-5929)" c211_start_loaders lifecycle_endpoint \
    anechoicLoader start_loaders Anechoic.Programmatic.SourceLoaderWire.start_loaders_solution_type
check_entry_manifest "$(beta_atom AN-S-5930)" c211_stop_loaders lifecycle_endpoint \
    anechoicLoader stop_loaders Anechoic.Programmatic.SourceLoaderWire.stop_loaders_solution_type
for module in c211_start_loaders c211_stop_loaders; do
    check_lean --root="$scratch" -DwarningAsError=true -o "$scratch/$module.olean" "$scratch/$module.lean"
    set -- "$@" "$scratch/$module.lean"
done
for module in LoaderStartOwnerChecks LoaderStopOwnerChecks; do
    check_lean -DwarningAsError=true "$module.lean"
    set -- "$@" "$module.lean"
done
verified 'PASS exact C211 start/stop signatures and owner behavior'

set -- "$@" ProjectionSqlFixture.lean
check_lean -DwarningAsError=true --run ProjectionSqlFixture.lean > "${STAGE_ONE_SQL_PROJECTION_RECEIPT:-/dev/null}"
verified 'PASS typed SQL Atom publication, basis guards, and layout plans'

c204_entry="$(beta_atom AN-S-5354)"
check_entry_manifest "$c204_entry" \
    c204_prepare_schema foreground_endpoint processors prepare_schema Anechoic.SchemaInstallation.Owned.solution_type
# The whole-catalog and legacy Bootstrap fixtures are version-pinned regression tests.
legacy_schema="$project/PROCESSORS_C204/09_archived/AN-S-5354@2-SWE-DECLARED_PACKAGE--prepare-schema.md"
extract_lean_section "$legacy_schema" '## Solution' "$scratch/prepare_schema_solution.lean"
if [ -n "${STAGE_ONE_SQL_RECEIPT-}" ]; then
    python3 "$root/stage_one_ddl.py" "$project" --duckdb > "$scratch/owner_ddl.lean"
else
    python3 "$root/stage_one_ddl.py" "$project" > "$scratch/owner_ddl.lean"
fi
{
    printf '%s\n' 'import SolutionEntry' 'import C204' 'import DraftC217StartupRefreshCompletion' \
        'open Anechoic.Foreground Anechoic.SchemaInstallation'
    cat "$scratch/prepare_schema_solution.lean" "$scratch/owner_ddl.lean" SchemaInstallationChecks.lean
    printf '%s\n' '#guard owner_ddl.any (fun row => row.object == Anechoic.Programmatic.Endpoint.startupReprojectionObject &&' \
        '  row.statement == Anechoic.C217.Stage1RetainedPublication.startupRefreshDDL.sql)'
} > "$scratch/schema_installation.lean"
check_lean --root="$scratch" -DwarningAsError=true "$scratch/schema_installation.lean"
set -- "$@" "$scratch/c204_prepare_schema.lean" "$scratch/schema_installation.lean"
if [ -n "${STAGE_ONE_SQL_RECEIPT-}" ]; then
    cp "$scratch/schema_installation.lean" "$scratch/catalog_statements.lean"
    cat >> "$scratch/catalog_statements.lean" <<'EOF'

def main : IO Unit := do
  let .ok checked := (validate_catalog fixture_catalog "trace").result
    | throw (IO.userError "Expected validated Stage 1 catalog")
  IO.println (Lean.toJson ((catalog_statements checked).map (·.sql))).compress
EOF
    check_lean --root="$scratch" --run "$scratch/catalog_statements.lean" > "$STAGE_ONE_SQL_RECEIPT"
fi
# The owner-setup receipt belongs to the archived C201 startup, not the Canonical start Solution.
legacy_owner_runtime="$project/09_archived/AN-S-5308@9-SWE-COMPONENT_DECLARATION--declare-engine-runtime.md"
extract_lean_section "$legacy_owner_runtime" '## Formal Solution' "$scratch/c201_legacy_owner_solution.lean"
{
    printf '%s\n' 'import OwnedSchemaSolution' \
        'open Anechoic.Programmatic Anechoic.Foreground Anechoic.SchemaInstallation.Owned' \
        'open Anechoic.LocalDatabase (Connection)'
    awk '
        /^def accepts_owner_setup / { found++; capture = 1 }
        capture && /^$/ { capture = 0 }
        capture { print }
        END {
            if (found != 1 || capture) {
                print "Expected one archived C201 owner-setup receipt definition." > "/dev/stderr"
                exit 1
            }
        }
    ' "$scratch/c201_legacy_owner_solution.lean"
} > "$scratch/c201_legacy_owner_setup.lean"
check_lean --root="$scratch" -DwarningAsError=true -o "$scratch/c201_legacy_owner_setup.olean" \
    "$scratch/c201_legacy_owner_setup.lean"
set -- "$@" "$scratch/c201_legacy_owner_setup.lean"
for check in OwnedSchemaAdmissionChecks.lean OwnedSchemaSettlementChecks.lean CanonSchemaAdmissionChecks.lean OwnedCanonViewChecks.lean; do
    check_lean -DwarningAsError=true "$check"
    set -- "$@" "$check"
done
verified 'PASS owner-scoped C204 setup and archived C201 receipt checks; legacy catalog regression'

c210_open_ro="$(beta_atom AN-S-5347)"
c210_open_rw="$(beta_atom AN-S-5348)"
c210_find="$(beta_atom AN-S-5349)"
c210_read="$(beta_atom AN-S-5350)"
c210_apply="$(beta_atom AN-S-5351)"
check_entry_manifest "$c210_open_ro" \
    c210_open_read file_endpoint fileAdapter open_file_read open_read_type
check_entry_manifest "$c210_open_rw" \
    c210_open_write file_endpoint fileAdapter open_file_write open_read_type
check_entry_manifest "$c210_find" \
    c210_find file_endpoint fileAdapter find_files open_read_type
check_entry_manifest "$c210_read" \
    c210_read file_endpoint fileAdapter read_file open_read_type
check_entry_manifest "$c210_apply" \
    c210_apply file_endpoint fileAdapter apply_file_effects apply_type
{
    printf '%s\n' 'import SolutionEntry' 'import C210' \
        'open FormalSpec Anechoic.LocalFiles Anechoic.Programmatic'
    for file_entry in "$c210_open_ro" "$c210_open_rw" "$c210_find" "$c210_read" "$c210_apply"; do
        extract_lean_section "$file_entry" '## Solution' "$scratch/file_solution.lean"
        cat "$scratch/file_solution.lean"
    done
    cat FileAdapterSolutionChecks.lean
} > "$scratch/file_adapter_checks.lean"
check_lean --root="$scratch" -DwarningAsError=true "$scratch/file_adapter_checks.lean"
set -- "$@" "$scratch"/c210_*.lean "$scratch/file_adapter_checks.lean"
verified 'PASS typed C210 File Adapter authorization and settlement checks'

for module in CanonAtomInputs CanonBuildRun CanonModelEndpoint; do
    check_lean -DwarningAsError=true -o "$scratch/$module.olean" "$module.lean"
    set -- "$@" "$module.lean"
done

c213_endpoint="$(beta_atom AN-S-5359)"
check_entry_manifest "$c213_endpoint" c213_endpoint endpoint projectModel build_model
c213_bootstrap="$(beta_atom AN-S-5416)"
check_entry_manifest "$c213_bootstrap" \
    c213_bootstrap bootstrap_seed projectModel bootstrap_model Anechoic.BootstrapModel.OwnedReview.solution_type
set -- "$@" "$scratch/c213_endpoint.lean" "$scratch/c213_bootstrap.lean"
legacy_bootstrap="$project/PROCESSORS_C204/PROJECT_MODEL_C213/09_archived/AN-S-5416@2-SWE-DECLARED_PACKAGE--bootstrap-model.md"
{
    printf '%s\n' 'import SolutionEntry' 'import C201' 'import CanonAttemptFixtures' 'import c201_legacy_bootstrap' \
        'open FormalSpec Anechoic.Programmatic Anechoic.Foreground Anechoic.BootstrapModel Anechoic.SchemaInstallation'
    cat "$scratch/prepare_schema_solution.lean"
    extract_lean_section "$legacy_bootstrap" '## Solution' "$scratch/bootstrap_solution.lean"
    cat "$scratch/bootstrap_solution.lean" "$scratch/owner_ddl.lean" SchemaInstallationChecks.lean BootstrapPublicationChecks.lean
} > "$scratch/bootstrap_publication.lean"
check_lean --root="$scratch" -DwarningAsError=true "$scratch/bootstrap_publication.lean"
set -- "$@" "$scratch/bootstrap_publication.lean"
runtime_admit="$(beta_atom AN-S-5329)"
runtime_start="$(beta_atom AN-S-5330)"
runtime_stop="$(beta_atom AN-S-5331)"
runtime_watcher="$(beta_atom AN-S-5332)"
check_entry_manifest "$runtime_admit" \
    c201_admit_project foreground_endpoint engineRuntime admit_project Anechoic.Programmatic.RuntimeProjectAdmission.solution_type
check_entry_manifest "$runtime_stop" \
    c201_stop_project foreground_endpoint engineRuntime stop_project Anechoic.Programmatic.RuntimeStop.solution_type
check_entry_manifest "$runtime_watcher" \
    c201_attach_watcher foreground_endpoint engineRuntime attach_shared_watcher Anechoic.Programmatic.RuntimeWatcher.solution_type
{
    printf '%s\n' 'import SolutionEntry' 'import C201' 'open FormalSpec Anechoic.Programmatic'
    for atom in "$runtime_admit" "$runtime_stop" "$runtime_watcher"; do
        extract_lean_section "$atom" '## Solution' "$scratch/runtime_solution.lean"
        case "$atom" in
            "$runtime_admit") namespace=RuntimeProjectAdmission ;;
            "$runtime_stop") namespace=RuntimeStop ;;
            "$runtime_watcher") namespace=RuntimeWatcher ;;
        esac
        printf 'section\nopen Anechoic.Programmatic.%s\n' "$namespace"
        cat "$scratch/runtime_solution.lean"
        printf '%s\n' 'end'
    done
} > "$scratch/runtime_endpoint_solutions.lean"
check_lean --root="$scratch" -DwarningAsError=true -o "$scratch/runtime_endpoint_solutions.olean" "$scratch/runtime_endpoint_solutions.lean"
check_lean -DwarningAsError=true RuntimeEndpointChecks.lean
set -- "$@" "$scratch/c201_admit_project.lean" "$scratch/c201_stop_project.lean" \
    "$scratch/c201_attach_watcher.lean" "$scratch/runtime_endpoint_solutions.lean" RuntimeEndpointChecks.lean
verified 'PASS Active C201 admission, correlated EP12 removal and watcher endpoints'
# Historical EP11@5 evidence fixtures remain outside the selected startup roster.
check_entry_manifest "$runtime_start" \
    c201_start_project canonical_runtime_start engineRuntime start_project Anechoic.Programmatic.CanonicalStart.solution_type
check_lean --root="$scratch" -DwarningAsError=true -o "$scratch/c201_start_project.olean" "$scratch/c201_start_project.lean"
check_lean -DwarningAsError=true CanonicalStartControls.lean
set -- "$@" "$scratch/c201_start_project.lean" CanonicalStartControls.lean
verified 'PASS selected EP11 Canonical operation return and terminal controls'
set -- "$@" CanonOwnedTables.lean
for module in RuntimeHashDiscoveryPerBuilder CanonExecutionMode; do
    check_lean -DwarningAsError=true -o "$scratch/$module.olean" "$module.lean"
    set -- "$@" "$module.lean"
done
for check in CanonOwnedTablesChecks.lean CanonExecutionModeChecks.lean; do
    check_lean -DwarningAsError=true "$check"
    set -- "$@" "$check"
done
python3 "$root/canon_ddl_checks.py" "$project" > "$scratch/CanonActiveDdlChecks.lean"
check_lean --root="$scratch" -DwarningAsError=true "$scratch/CanonActiveDdlChecks.lean"
set -- "$@" "$scratch/CanonActiveDdlChecks.lean"
verified 'PASS Canon owner-roster checks against Active DDL (not live builder integration)'
check_entry_manifest "$(beta_atom AN-S-5334)" \
    c201_find_pending_work endpoint engineRuntime find_pending_formal_work
runtime_dispatch="$(beta_atom AN-S-5333)"
check_entry_manifest "$runtime_dispatch" \
    c201_dispatch_processor foreground_endpoint engineRuntime dispatch_processor Anechoic.Programmatic.RuntimeFormalDispatch.solution_type
{
    printf '%s\n' 'import SolutionEntry' 'import C201' 'import CanonAttemptFixtures' \
        'open FormalSpec Anechoic.Programmatic' \
        'open Anechoic.Programmatic.RuntimeFormalDispatch in'
    extract_lean_section "$runtime_dispatch" '## Solution' "$scratch/runtime_dispatch_solution.lean"
    cat "$scratch/runtime_dispatch_solution.lean" RuntimeFormalDispatchChecks.lean
} > "$scratch/runtime_dispatch_checks.lean"
check_lean --root="$scratch" -DwarningAsError=true "$scratch/runtime_dispatch_checks.lean"
set -- "$@" "$scratch/c201_find_pending_work.lean" "$scratch/c201_dispatch_processor.lean" "$scratch/runtime_dispatch_checks.lean"
if [ "${ANECHOIC_STUDIO_INCLUDE_DRAFTS:-0}" = 1 ]; then
    runtime_reload="$(beta_atom AN-S-5336)"
    check_entry_manifest "$runtime_reload" \
        c201_reload_project_manifest foreground_endpoint engineRuntime reload_project_manifest Anechoic.Programmatic.RuntimeManifestReload.solution_type
    {
        printf '%s\n' 'import SolutionEntry' 'import C201' 'import RuntimeChecks' \
            'open FormalSpec Anechoic.Programmatic Anechoic.Programmatic.RuntimeManifestReload'
        extract_lean_section "$runtime_reload" '## Solution' "$scratch/runtime_reload_solution.lean"
        cat "$scratch/runtime_reload_solution.lean" RuntimeManifestReloadChecks.lean
    } > "$scratch/runtime_reload_checks.lean"
    check_lean --root="$scratch" -DwarningAsError=true "$scratch/runtime_reload_checks.lean"
    set -- "$@" "$scratch/c201_reload_project_manifest.lean" "$scratch/runtime_reload_checks.lean"
fi
verified 'PASS Active Runtime ownership and startup'

for module in CanonDeclarations CanonBuilder C214 C215 CanonStageFixtures; do
    check_lean -DwarningAsError=true -o "$scratch/$module.olean" "$module.lean"
    set -- "$@" "$module.lean"
done
check_entry_manifest "$(beta_atom AN-S-5360)" c214_endpoint canon_builder projectStructure compileStructure StructureBuilder StructureBuilderChecks
set -- "$@" "$scratch/c214_endpoint.lean" "$scratch/c214_endpoint_checks.lean"
check_entry_manifest "$(beta_atom AN-S-5361)" c215_endpoint canon_builder architecture publishToBeGraph FormalSpecBuilder FormalSpecBuilderChecks
set -- "$@" "$scratch/c215_endpoint.lean" "$scratch/c215_endpoint_checks.lean"
{
    printf '%s\n' 'import CanonStageFixtures' 'import RuntimeChecks' 'import CanonModelEndpoint' \
        'import ModelEngineFixtures' 'import AtomProjection' 'import RuntimeFormalDispatch' 'import RuntimeHashDiscovery' \
        'open FormalSpec.Api CanonBuilder' \
        'namespace Stage1StructureSolution' 'open StructureBuilder'
    extract_lean_section "$(beta_atom AN-S-5360)" '## Formal Solution' "$scratch/structure_owner_solution.lean"
    cat "$scratch/structure_owner_solution.lean"
    printf '%s\n' 'end Stage1StructureSolution' 'namespace Stage1ArchitectureSolution' 'open FormalSpecBuilder'
    extract_lean_section "$(beta_atom AN-S-5361)" '## Formal Solution' "$scratch/architecture_owner_solution.lean"
    cat "$scratch/architecture_owner_solution.lean"
    printf '%s\n' 'end Stage1ArchitectureSolution'
    cat CanonOwnerHandoffChecks.lean
} > "$scratch/checked_canon_owner_handoff.lean"
check_lean --root="$scratch" -DwarningAsError=true "$scratch/checked_canon_owner_handoff.lean"
set -- "$@" "$scratch/checked_canon_owner_handoff.lean"
verified 'PASS Active Structure and Formal Spec owner handoff checks'
check_lean -DwarningAsError=true -o "$scratch/RealizationConformance.olean" RealizationConformance.lean
check_lean -DwarningAsError=true RealizationConformanceChecks.lean
python3 "$repo/ENGINE_STUDIO_C200/PROCESSORS_C204/source_binding_fixture.py" --lean > "$scratch/real_code_bindings.lean"
check_lean --root="$scratch" -DwarningAsError=true "$scratch/real_code_bindings.lean"
set -- "$@" RealizationConformance.lean RealizationConformanceChecks.lean "$scratch/real_code_bindings.lean"
verified 'PASS C214 and C215 acceptance and Spec–Realization source binding checks'

engine="$repo/ENGINE_STUDIO_C200/PROCESSORS_C204/PROJECT_MODEL_C213/lean_engine"
policy="$repo/ENGINE_STUDIO_C200/TOOLS_C205/ATOM_REVISION_LIFECYCLE_TOOLS_C218/CHANGE_ATOM_STATUS/studio_lifecycle_policy.json"
check_lean --run "$engine/export_lifecycle_policy.lean" --check "$policy"
verified 'PASS Current lifecycle policy matches the compiled C213 Model'
cp "$root/AtomLifecycleSolution.lean" "$scratch/AtomLifecycleSolution.lean"
check_component_imports "$root/AtomLifecycleSolution.lean" "$scratch/AtomLifecycleSolution.lean"
check_lean --root="$scratch" -DwarningAsError=true -o "$scratch/AtomLifecycleSolution.olean" "$scratch/AtomLifecycleSolution.lean"
for module in ReleaseAuthoringPlan ReleaseDerivedAuthoring DraftFilesystemAuthoring; do
    check_lean -DwarningAsError=true -o "$scratch/$module.olean" "$module.lean"
    set -- "$@" "$module.lean"
done
check_lean --root="$root" -o "$scratch/C218.olean" "$root/C218.lean"
check_lean -DwarningAsError=true AtomLifecycleContractChecks.lean
for parent_contract in ProcessorsContract ToolsContract; do
    case "$parent_contract" in
        ProcessorsContract) parent_atom=$(beta_atom AN-S-5311) ;;
        ToolsContract) parent_atom=$(beta_atom AN-S-5312) ;;
    esac
    extract_lean_section "$parent_atom" '## Component Contract' "$scratch/$parent_contract.lean"
    check_lean --root="$scratch" -DwarningAsError=true -o "$scratch/$parent_contract.olean" "$scratch/$parent_contract.lean"
done
extract_lean_section "$(beta_atom AN-S-5311)" '## Formal Solution' "$scratch/processors_build_provenance.lean"
check_lean --root="$scratch" -DwarningAsError=true "$scratch/processors_build_provenance.lean"
set -- "$@" "$scratch/processors_build_provenance.lean"
verified 'PASS Active C204 build attempt provenance contract'
check_lean -DwarningAsError=true -o "$scratch/PilotParentChildChecks.olean" PilotParentChildChecks.lean
verified 'PASS Pilot Component Access fits the declared parent limits'
check_lean -DwarningAsError=true PilotPeerChecks.lean
verified 'PASS Pilot peer calls and adapter import admission'
check_entry_manifest "$(beta_atom AN-S-5366)" \
    c218_create_update lifecycle_endpoint atomLifecycle atom_lifecycle_create_update_atom AtomLifecycle.Solution.DraftFilesystem.solutionType
{
    printf '%s\n' 'import atom_validation_fixtures'
    cat "$scratch/c218_create_update.lean" AtomAuthoringCorrelationChecks.lean
} > "$scratch/authoring_correlation_checks.lean"
check_lean --root="$scratch" -DwarningAsError=true "$scratch/authoring_correlation_checks.lean"
set -- "$@" AtomAuthoringCorrelationChecks.lean
check_entry_manifest "$(beta_atom AN-S-5367)" \
    c218_change_status lifecycle_endpoint atomLifecycle atom_lifecycle_change_atom_status AtomLifecycle.Solution.change_status_type
{
    printf '%s\n' 'import atom_validation_fixtures'
    cat "$scratch/c218_change_status.lean" AtomStatusDestinationChecks.lean
} > "$scratch/status_destination_checks.lean"
check_lean --root="$scratch" -DwarningAsError=true "$scratch/status_destination_checks.lean"
set -- "$@" AtomStatusDestinationChecks.lean
set -- "$@" "$contract_modules/ModelEngineContract.lean" \
    "$scratch/c213_endpoint.lean" "$scratch/c213_bootstrap.lean" \
    "$scratch/AtomLifecycleSolution.lean" \
    "$scratch/c218_create_update.lean" "$scratch/c218_change_status.lean" \
    AtomLifecycleContractChecks.lean PilotParentChildChecks.lean PilotPeerChecks.lean \
    "$scratch/ProcessorsContract.lean" "$scratch/ToolsContract.lean" \
    "$root/../policy-library/FormalSpecBackend.lean" "$root/../policy-library/EndpointAccess.lean" \
    "$root/../policy-library/EndpointContracts.lean" \
    "$root/../policy-library/ParentChildContracts.lean" \
    "$root/../policy-library/PeerContracts.lean" "$root/../policy-library/IsolatedContractChecks.lean" \
    "$root/../policy-library/ParentChildContractChecks.lean" "$root/../policy-library/PeerContractChecks.lean" \
    "$root/../policy-library/ReplyTraitChecks.lean" \
    "$root/../policy-library/SolutionEntry.lean" \
    "$root/../policy-library/SolutionEntryChecks.lean" \
    "$root/../policy-library/ModelCompilerSolution.lean" "$root/../policy-library/ModelCompilerRecords.lean" \
    "$root/../policy-library/SpecConsistency.lean" "$root/../policy-library/PilotGuarantees.lean" \
    "$root/../policy-library/ModelEngineFixtures.lean" "$root/../policy-library/ModelEngineChecks.lean" \
    "$contract_modules/ActiveEP25.lean" "$root/../policy-library/ActiveModelPolicy.lean" \
    "$root/../policy-library/ActiveModelFixtures.lean" "$root/../policy-library/ActiveModelSettlementFixtures.lean" \
    "$root/../policy-library/ActiveModelRefusalChecks.lean"
verified 'PASS C213 and C218 Component Contracts and Endpoint Drafts'

for module in Stage1BackendEndpoints Stage1McpSolution Stage1McpContracts ReleaseCandidateRouting \
    ReleaseBackendContracts ReleaseCandidateGateway ReleaseGatewayContracts Stage1CanonicalTool \
    C206 C207 C221 ReleaseToolCoverage ReleaseEffectTrace; do
    check_lean -DwarningAsError=true -o "$scratch/$module.olean" "$module.lean"
    set -- "$@" "$module.lean"
done
for atom_id in AN-S-5313 AN-S-5314 AN-S-5328; do
    if [ "$ready_review" = 1 ] && [ "$atom_id" = AN-S-5313 ]; then
        continue  # Elaborated below together with the other Ready declarations.
    fi
    atom=$(beta_atom "$atom_id")
    name=$(basename "$atom" .md)
    extract_lean_section "$atom" '## Component Contract' "$scratch/$name.lean"
    check_component_imports "$atom" "$scratch/$name.lean"
    check_lean --root="$scratch" -DwarningAsError=true "$scratch/$name.lean"
    set -- "$@" "$scratch/$name.lean"
done
for module in Stage1CanonicalToolFixtures C218PlacementInputs C218FilesystemPlacement C218PlacementFixtures; do
    check_lean -DwarningAsError=true -o "$scratch/$module.olean" "$module.lean"
    set -- "$@" "$module.lean"
done
for check in Stage1CanonicalToolRouteChecks Stage1CanonicalToolQueryChecks C218PlacementAncestryChecks C218PlacementWriteChecks; do
    check_lean -DwarningAsError=true "$check.lean"
    set -- "$@" "$check.lean"
done
check_lean -DwarningAsError=true ReleaseToolCoverage.lean
check_lean -DwarningAsError=true ReleaseQueryHandoffChecks.lean
check_lean -DwarningAsError=true ReleaseCandidateGatewayChecks.lean
check_lean -DwarningAsError=true ReleaseGatewayPeerChecks.lean
check_lean -DwarningAsError=true ReleaseAuthoringPlanChecks.lean
check_entry_manifest "$(beta_atom AN-S-5382)" c221_query_run gateway_endpoint workbench query_run \
    Anechoic.Programmatic.Endpoint.Stage1.CanonicalTool.querySolutionType
set -- "$@" "$scratch/c221_query_run.lean" ReleaseToolCoverage.lean ReleaseQueryHandoffChecks.lean \
    ReleaseCandidateGatewayChecks.lean ReleaseGatewayPeerChecks.lean ReleaseAuthoringPlanChecks.lean
check_entry_manifest "$(beta_atom AN-S-5370)" \
    c206_tool_catalog gateway_endpoint apiBackend tool_catalog Anechoic.Programmatic.Endpoint.Stage1.CanonicalTool.catalogSolutionType
if [ "$ready_review" = 0 ]; then
    check_entry_manifest "$(beta_atom AN-S-5371)" \
        c206_invoke_tool gateway_endpoint apiBackend invoke_tool Anechoic.Programmatic.Endpoint.Stage1.CanonicalTool.invokeSolutionType
fi
check_entry_manifest "$(beta_atom AN-S-5373)" \
    c206_health gateway_endpoint apiBackend health Anechoic.Programmatic.Endpoint.Stage1.backend_health_type
check_entry_manifest "$(beta_atom AN-S-5377)" \
    c207_mcp_list_tools gateway_endpoint mcp mcp_list_tools Anechoic.Programmatic.Endpoint.Stage1.mcp_catalog_type
if [ "$ready_review" = 0 ]; then
    check_entry_manifest "$(beta_atom AN-S-5378)" \
        c207_mcp_call_tool gateway_endpoint mcp mcp_call_tool Anechoic.Programmatic.Endpoint.Stage1.mcp_invoke_type
fi
check_entry_manifest "$(beta_atom AN-S-5419)" \
    c207_health foreground_endpoint mcp health Anechoic.Programmatic.Endpoint.Stage1.mcp_health_type
set -- "$@" "$scratch"/c206_*.lean "$scratch"/c207_*.lean
if [ "$ready_review" = 1 ]; then
    for module in DraftC210ExactUtf8Write DraftQueryDeliveryOwnership DraftC206SplitDeliveryIntegration \
        ReadyC207DeliveryRelay ReleaseGatewayPeerChecks ServiceRoutingChecks; do
        check_lean -DwarningAsError=true -o "$scratch/$module.olean" "$module.lean"
        set -- "$@" "$module.lean"
    done
    python3 -B "$policy_root/ready_delivery_lean.py" "$scratch/ready-review" "$scratch"
    for module in ReadyC206Component ReadyC210Component ReadyC206Entry ReadyC207Entry; do
        check_lean --root="$scratch" -DwarningAsError=true -o "$scratch/$module.olean" "$scratch/$module.lean"
        set -- "$@" "$scratch/$module.lean"
    done
    check_lean -DwarningAsError=true ReadyDeliveryJointChecks.lean
    set -- "$@" ReadyDeliveryJointChecks.lean
    beta_atom AN-S-5378 >> "$checked_endpoint_paths"
    verified 'PASS Ready C206/C207/C210 typed methods, delivery ownership and correlation'
    # Run the same exact frontier coverage without exporting an Active effect receipt.
    check_lean --run ReleaseToolCoverage.lean
else
    verified 'PASS typed Active C206/C207 MVP routes and peer calls'
    stage1_effect_cases_output=${stage1_effect_cases:-"$scratch/stage1_mcp_effect_cases.json"}
    if [ "$source_plan" = 1 ]; then
        plan_record exporter "$root/export_stage1_effect_cases.sh" "$stage1_effect_cases_output"
    else
        compile_only sh "$root/export_stage1_effect_cases.sh" "$lean" "$scratch" "$stage1_effect_cases_output"
    fi
fi

while IFS= read -r atom; do
    case "$ready_review:$atom" in 1:*/02_ready/*) continue ;; esac
    name=$(basename "$atom" .md)
    extract_lean_section "$atom" '## Component Contract' "$scratch/$name.lean"
    check_lean --root="$scratch" -DwarningAsError=true "$scratch/$name.lean"
    set -- "$@" "$scratch/$name.lean"
done < "$scratch/contract-check/component_contract_paths.txt"
verified 'PASS selected Component Contracts'

verify_checked_endpoint_paths() {
    LC_ALL=C sort "$checked_endpoint_paths" > "$scratch/checked_endpoints.sorted"
    # EP17 remains an authored historical Solution, not a selected package.
    deferred_ep17="$project/ENGINE_RUNTIME_C201/_SWE/AN-S-5338-SWE-DECLARED_PACKAGE--project-readiness.md"
    awk -v deferred="$deferred_ep17" '$0 != deferred' "$scratch/contract-check/marked_endpoint_paths.txt" | \
        LC_ALL=C sort > "$scratch/marked_endpoints.sorted"
    diff -u "$scratch/marked_endpoints.sorted" "$scratch/checked_endpoints.sorted" || return 1
    printf '%s\n' "PASS every marked Endpoint Solution has its own checked Manifest"
}
compile_only verify_checked_endpoint_paths

checks='EpicPromotionChecks RebuildRetirementChecks RouteChecks FileChecks DatabaseChecks CatalogBindingChecks PublicAdmissionChecks LoaderChecks AnalysisProjectionChecks WorkbenchBindingChecks WorkbenchReplyChecks WorkbenchReplyBindingChecks StorageSqlChecks PipelineExecutionChecks ComponentWiring EndpointAdmissionChecks InvokeToolBinding Stage1HashRoutingChecks'
for m in $checks; do
    check_lean "$m.lean"
    set -- "$@" "$m.lean"
done
check_lean --run ContractChecks.lean
check_lean --run ErrorPolicyChecks.lean
check_lean -DwarningAsError=true CanonBuilderChecks.lean
set -- "$@" CanonBuilderChecks.lean
if [ "$source_plan" = 1 ]; then
    plan_record parser-cap --root="$base" --run "$base/StatementLimit.lean" "$@" ContractChecks.lean ErrorPolicyChecks.lean
    python3 -B "$root/formal_source_plan.py" finish "$repo" "$scratch" "$plan_output" "$plan_pins"
    exit 0
fi
if [ "$statement_check" = 1 ]; then
    set -- --root="$base" --run "$base/StatementLimit.lean" "$@" ContractChecks.lean ErrorPolicyChecks.lean
    if [ -n "$review_plan" ]; then
        python3 -B "$root/formal_source_plan.py" review-parser "$repo" "$scratch" "$review_plan" "$lean" "$@"
    else
        "$lean" "$@"
    fi
    if [ "$ready_review" = 1 ]; then
        python3 -B "$policy_root/ready_delivery_review.py" check "$scratch/ready-review"
    fi
    printf 'PASS Studio Formal statement limit (%s inputs)\n' "$(($# - 3))"
    exit 0
fi

if [ -n "$contract_comparison" ]; then
    "$lean" -DwarningAsError=true --run CanonComparison.lean "$contract_comparison"
fi
if [ "$ready_review" = 1 ]; then
    python3 -B "$policy_root/ready_delivery_review.py" check "$scratch/ready-review"
    printf '%s\n' 'PASS full Ready Architecture review (four Ready replacements and retained Active; no adoption)'
fi

if [ "$export_architecture_imports" = 1 ]; then
    python3 -B "$root/seal_architecture_imports.py" "$repo" "$lean" \
        "$statement_evidence/static-active-carriers.json" "$scratch" \
        "$contract_modules" "$c213_package" "$statement_evidence/architecture-imports"
    printf '%s\n' 'PASS sealed checked Active Architecture imports'
fi

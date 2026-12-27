#!/bin/sh
# Run from the repo root. Static and the host tool/effect gate precede Docker.
set -eu
unset ANECHOIC_STUDIO_INCLUDE_DRAFTS ANECHOIC_STUDIO_READY_REVIEW
unset ANECHOIC_DB_SETTLEMENT_CASES ANECHOIC_C211_LOAD_CASES
unset ANECHOIC_STAGE1_EFFECT_CASES ANECHOIC_STUDIO_STATEMENT_EVIDENCE
unset STAGE_ONE_SQL_RECEIPT STAGE_ONE_SQL_PROJECTION_RECEIPT
[ "$#" -eq 4 ] || { echo 'Usage: sh build_studio_candidate.sh HOST_PACKAGE LINUX_CANON_CONTEXT IMAGE EVIDENCE_DIRECTORY' >&2; exit 2; }
studio=LAYER_4_ENGINE_STUDIO_C14
runtime=ENGINE_STUDIO_C200
root=$(pwd -P)
[ "$(git rev-parse --show-toplevel)" = "$root" ] || { echo 'Run from the source checkout root' >&2; exit 2; }
revision=$(git rev-parse --verify HEAD)
changes=$(git status --porcelain --untracked-files=normal)
[ -z "$changes" ] || { echo 'Use a clean committed checkout for the Studio release candidate' >&2; exit 2; }
engine_python=$(command -v "${ENGINE_PYTHON:-"$root/$studio/.venv-dev/bin/python"}")
case "$engine_python" in /*) ;; *) engine_python="$root/$engine_python" ;; esac
host_package=$(cd "$1" && pwd -P)
context=$(cd "$2" && pwd -P)
mkdir "$4"
evidence=$(cd "$4" && pwd -P)
printf '%s\n' "$revision" > "$evidence/source.revision"
git archive --format=tar.gz --output="$evidence/source.tar.gz" "$revision"
# Populate Git metadata only. Static inventory and prose checks need the
# pinned index and history; the worktree comes from the actual build archive.
git clone -q --shared --no-checkout --no-tags "$root" "$evidence/source"
git -C "$evidence/source" update-ref --no-deref HEAD "$revision"
git -C "$evidence/source" read-tree "$revision"
tar -xzf "$evidence/source.tar.gz" -C "$evidence/source"
cd "$evidence/source"
verify_source_tree() {
    actual_revision=$(git rev-parse --verify HEAD) || exit 2
    actual_changes=$(git status --porcelain --untracked-files=normal) || exit 2
    if [ "$actual_revision" != "$revision" ] || [ -n "$actual_changes" ]; then
        echo 'Frozen Studio candidate differs from its pinned source revision' >&2
        exit 2
    fi
}
monotonic_ms() {
    "$engine_python" -B -c 'from time import monotonic_ns; print(monotonic_ns() // 1_000_000)'
}
record_elapsed() {
    finished=$(monotonic_ms)
    printf '%s\n' "$((finished - $2))" > "$evidence/$1.elapsed-ms"
}
verify_source_tree
rc=0
static_started=$(monotonic_ms)
PYTHONPATH="$PWD/LAYER_5_QUALITY_ASSURANCE_C223" \
    "$engine_python" -B -m LAYER_1_TEST_GATES_C96.language_checks.studio_resource_caps \
    > "$evidence/static-resource-caps.log" 2>&1 || rc=$?
printf '%s\n' "$rc" > "$evidence/static-resource-caps.exit"
if [ "$rc" -ne 0 ]; then
    printf '%s\n' "Studio resource cap Static gate failed; image build not started. See $evidence/static-resource-caps.log" >&2
    exit "$rc"
fi
frontend="$studio/FEATURE_PROGRAMMATIC/IWE_CONSOLE_C43/APP_IWE_CONSOLE/FEATURE_IWE_CONSOLE_FRONTEND"
if [ -f "$frontend/package-lock.json" ]; then
    npm --prefix "$frontend" ci --no-audit --no-fund > "$evidence/static-node.log" 2>&1 || rc=$?
    printf '%s\n' "$rc" > "$evidence/static-node.exit"
    if [ "$rc" -ne 0 ]; then
        printf '%s\n' "Static parser dependencies could not be installed; see $evidence/static-node.log" >&2
        exit "$rc"
    fi
    verify_source_tree
fi
carrier_pins="$evidence/static-active-carriers.json"
PYTHONPATH="$PWD:$PWD/LAYER_5_QUALITY_ASSURANCE_C223:$PWD/$runtime/PROCESSORS_C204" \
    "$engine_python" -B - "$carrier_pins" > "$evidence/static-carrier-capture.log" 2>&1 <<'PY' || rc=$?
import json
import sys
from pathlib import Path

from LAYER_1_TEST_GATES_C96.studio_boundary_inputs import capture_carrier_digests

pins = capture_carrier_digests(Path.cwd())
with Path(sys.argv[1]).open("x", encoding="utf-8") as output:
    output.write(json.dumps(pins, sort_keys=True, separators=(",", ":")) + "\n")
print(f"Captured {len(pins)} Active carriers from the frozen candidate source")
PY
printf '%s\n' "$rc" > "$evidence/static-carrier-capture.exit"
if [ "$rc" -ne 0 ]; then
    echo "Studio Static carrier capture failed; see $evidence/static-carrier-capture.log" >&2
    exit "$rc"
fi
static_model="$evidence/static-model.json"
PYTHONPATH="$PWD" "$engine_python" -B - "$host_package" "$static_model" \
    > "$evidence/static-model.log" 2>&1 <<'PY' || rc=$?
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.prepare_container_canon import BLUEPRINT
from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.lean_engine.model_build_receipt__shared import require_model_build
from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.lean_engine.verify import (
    CANONICAL_SOURCE_PINS, canonical_source_receipt,
)

host, destination = map(Path, sys.argv[1:])
model = host / "model.json"
package = host / "model-package"
version = subprocess.check_output([host / "lean/bin/lean", "--version"], text=True).strip()
receipt = require_model_build(model, package, version)
source_pins = canonical_source_receipt(Path.cwd() / BLUEPRINT)
if (package / CANONICAL_SOURCE_PINS).read_bytes() != source_pins:
    sys.exit("Host Model build inputs differ from the frozen Canonical sources")
raw = model.read_bytes()
digest = receipt["model_json_sha256"]
if hashlib.sha256(raw).hexdigest() != digest:
    sys.exit("Model export changed after its C213 package was verified")
with destination.open("xb") as output:
    output.write(raw)
with destination.with_suffix(".sha256").open("x", encoding="ascii") as output:
    output.write(digest + "\n")
with destination.with_suffix(".source-pins.json").open("xb") as output:
    output.write(source_pins)
print(json.dumps(receipt, sort_keys=True))
PY
printf '%s\n' "$rc" > "$evidence/static-model.exit"
if [ "$rc" -ne 0 ]; then
    echo "Studio Static Model admission failed; see $evidence/static-model.log" >&2
    exit "$rc"
fi
IFS= read -r static_model_digest < "$evidence/static-model.sha256"
case "${STUDIO_BOUNDARY_DECLARATIONS-}" in
    "") echo 'Set STUDIO_BOUNDARY_DECLARATIONS to a tracked ownership declaration.' >&2; exit 2 ;;
    "$root"/*) declaration=${STUDIO_BOUNDARY_DECLARATIONS#"$root"/} ;;
    /*) echo 'Studio ownership declaration must be in the source checkout.' >&2; exit 2 ;;
    *) declaration=$STUDIO_BOUNDARY_DECLARATIONS ;;
esac
if [ ! -f "$declaration" ] || ! git --literal-pathspecs ls-files --error-unmatch -- "$declaration" >/dev/null 2>&1; then
    echo 'Studio ownership declaration is not a file in the frozen candidate.' >&2
    exit 2
fi
printf '%s\n' "$declaration" > "$evidence/static-boundary-declaration.path"
PYTHONPATH="$PWD:$PWD/$studio:$PWD/LAYER_5_QUALITY_ASSURANCE_C223:$PWD/LAYER_6_RELEASE_C27" \
    STUDIO_BOUNDARY_MODEL="$static_model" STUDIO_BOUNDARY_MODEL_SHA256="$static_model_digest" \
    STUDIO_BOUNDARY_DECLARATIONS="$PWD/$declaration" STUDIO_BOUNDARY_CARRIERS="$carrier_pins" \
    C46_FORMAL_PYTHON="$engine_python" \
    "$engine_python" -B -m LAYER_1_TEST_GATES_C96.test_suite__pub --phase static --studio-source-scope \
    > "$evidence/static.log" 2>&1 || rc=$?
printf '%s\n' "$rc" > "$evidence/static.exit"
record_elapsed static "$static_started"
if [ "$rc" -ne 0 ]; then
    printf '%s\n' "Studio Static gate failed; image build not started. See $evidence/static.log" >&2
    exit "$rc"
fi
formal_endpoints="$PWD/_anechoic_anechoic/$runtime/_SPEC/FORMAL_LEAN/programmatic-endpoints"
verify_source_tree
effect_cases="$evidence/stage1-effect-cases.json"
spec_started=$(monotonic_ms)
PATH="$(dirname "$engine_python"):$PATH" \
    PYTHONPATH="$PWD:$PWD/$studio:$PWD/$runtime/PROCESSORS_C204" \
    ANECHOIC_STAGE1_EFFECT_CASES="$effect_cases" \
    ANECHOIC_STUDIO_STATEMENT_EVIDENCE="$evidence" \
    sh "$formal_endpoints/verify.sh" "$host_package/lean/bin/lean" "" \
    "$host_package/model-package" > "$evidence/release-spec.log" 2>&1 || rc=$?
printf '%s\n' "$rc" > "$evidence/release-spec.exit"
record_elapsed release-spec "$spec_started"
if [ "$rc" -ne 0 ] || [ ! -s "$effect_cases" ]; then
    printf '%s\n' "Studio release Spec did not produce passing effect cases; see $evidence/release-spec.log" >&2
    [ "$rc" -eq 0 ] || exit "$rc"
    exit 2
fi
if ! printf '%s\n' 0 | cmp -s - "$evidence/static-formal-statements.exit"; then
    printf '%s\n' 'Studio release Spec is missing a passing formal statement Static receipt; no effects will run.' >&2
    exit 2
fi
verify_source_tree
native_cases="$evidence/stage1-native-startup-cases.json"
PYTHONPATH="$PWD" \
    "$engine_python" -B -m "$runtime.ENGINE_RUNTIME_C201.ENGINE_RUNTIME_C201__tests.startup_release_cases" \
    --project-root "$PWD" --output "$native_cases" > "$evidence/native-case-generation.log" 2>&1 || rc=$?
printf '%s\n' "$rc" > "$evidence/native-case-generation.exit"
if [ "$rc" -ne 0 ] || [ ! -s "$native_cases" ]; then
    printf '%s\n' "Studio native case generation failed; see $evidence/native-case-generation.log" >&2
    [ "$rc" -eq 0 ] || exit "$rc"
    exit 2
fi
PYTHONPATH="$PWD:$PWD/LAYER_5_QUALITY_ASSURANCE_C223" \
    "$engine_python" -B - "$effect_cases" "$native_cases" \
    > "$evidence/case-source-bindings.log" 2>&1 <<'PY' || rc=$?
import sys
from pathlib import Path

from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.ENGINE_RUNTIME_C201__tests.stage1_effect_cases import Stage1EffectCases
from LAYER_1_TEST_GATES_C96.functional_process_suite import generated_cases

try:
    root = Path.cwd()
    effect = Stage1EffectCases.load(Path(sys.argv[1]))
    carriers = effect.verify_current_carriers(root / "_anechoic_anechoic/ENGINE_STUDIO_C200")
    native = generated_cases(root, Path(sys.argv[2]))
except (OSError, ValueError) as error:
    sys.exit(f"Invalid Active Spec case sources: {error}")
print(f"PASS {len(effect.cases)} MCP cases bound to {carriers} Active carriers; {len(native)} current native cases")
PY
printf '%s\n' "$rc" > "$evidence/case-source-bindings.exit"
if [ "$rc" -ne 0 ]; then
    echo "Studio case source binding failed; see $evidence/case-source-bindings.log" >&2
    exit "$rc"
fi
host_started=$(monotonic_ms)
PYTHONPATH="$PWD:$PWD/$runtime/PROCESSORS_C204" \
    DYLD_LIBRARY_PATH="${STUDIO_HOST_DYLD_LIBRARY_PATH:-${DYLD_LIBRARY_PATH-}}" \
    "$engine_python" -B -m "$runtime.ENGINE_RUNTIME_C201.ENGINE_RUNTIME_C201__tests.local_mcp_tool_gate" \
    "$host_package" "$evidence/local-tools" --effect-cases "$effect_cases" \
    > "$evidence/local-tools.log" 2>&1 || rc=$?
printf '%s\n' "$rc" > "$evidence/local-tools.exit"
record_elapsed local-tools "$host_started"
if [ "$rc" -ne 0 ] || [ ! -s "$evidence/local-tools/verified-effect-cases.json" ]; then
    printf '%s\n' "Studio pre-build tool gate failed or lacks verified cases; image build not started. See $evidence/local-tools.log" >&2
    [ "$rc" -eq 0 ] || exit "$rc"
    exit 2
fi
if ! "$engine_python" -B - "$effect_cases" "$evidence/local-tools/verified-effect-cases.json" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

try:
    raw = Path(sys.argv[1]).read_bytes()
    plan = json.loads(raw)
    receipt = json.loads(Path(sys.argv[2]).read_bytes())
    expected = {
        "schema": plan["schema"],
        "plan_sha256": hashlib.sha256(raw).hexdigest(),
        "verified_case_ids": [case["case_id"] for case in plan["cases"]],
    }
    if receipt != expected:
        raise ValueError("receipt does not match the generated plan")
except (OSError, ValueError, KeyError, TypeError) as error:
    sys.exit(f"Invalid Studio tool/effect receipt: {error}")
PY
then
    exit 2
fi
verify_source_tree
if ! cmp -s "$static_model" "$context/model.json"; then
    echo 'Linux Canon Model differs from the Model checked by the frozen candidate gates.' >&2
    exit 2
fi
if ! PYTHONPATH="$PWD" "$engine_python" -B - "$context" "$host_package/lean/bin/lean" \
    "$evidence/static-model.source-pins.json" > "$evidence/linux-canon-inventory.sha256" <<'PY'
import subprocess
import sys
from pathlib import Path

from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.prepare_container_canon import require_inventory_entry, verify_canon_context
from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.lean_engine.verify import CANONICAL_SOURCE_PINS
from hashlib import sha256

try:
    context, lean, source_pins = map(Path, sys.argv[1:])
    digest = verify_canon_context(Path('_anechoic_anechoic/ENGINE_STUDIO_C200'), context, lean)
    inventory = (context / "SHA256SUMS").read_bytes()
    if sha256(inventory).hexdigest() != digest:
        raise ValueError("Linux Canon inventory changed before Model verification")
    carried = context / "model-package" / CANONICAL_SOURCE_PINS
    require_inventory_entry(inventory.decode("utf-8").splitlines(), context, carried)
    if carried.read_bytes() != source_pins.read_bytes():
        raise ValueError("Linux Model build inputs differ from the frozen Canonical sources")
    print(digest)
except (OSError, ValueError, subprocess.CalledProcessError) as error:
    sys.exit(f"Linux Canon source verification failed: {error}")
PY
then
    exit 2
fi
IFS= read -r linux_canon_inventory < "$evidence/linux-canon-inventory.sha256"
parallel_started=$(monotonic_ms)
(
    native_rc=0
    PYTHONPATH="$PWD:$PWD/LAYER_5_QUALITY_ASSURANCE_C223:$PWD/$runtime/PROCESSORS_C204" \
        DYLD_LIBRARY_PATH="${STUDIO_HOST_DYLD_LIBRARY_PATH:-${DYLD_LIBRARY_PATH-}}" \
        "$engine_python" -B -m LAYER_1_TEST_GATES_C96.functional_process__pub \
        --project-root "$PWD" --c202-binary "$host_package/bin/anechoic-db-kernel" \
        --studio-atoms "$PWD/_anechoic_anechoic/$runtime" --generated-cases "$native_cases" \
        --report "$evidence/functional-process.json" > "$evidence/functional-process.log" 2>&1 || native_rc=$?
    # Measure at the native lane's completion, not after waiting for Docker.
    record_elapsed pre-smoke-test-suite "$static_started"
    exit "$native_rc"
) &
functional_pid=$!
rc=0
docker --context orbstack build --platform linux/arm64 --progress=plain --target packaged \
    --build-context "studio_canon=$context" --build-arg "STUDIO_MODEL_SHA256=$static_model_digest" \
    --build-arg "STUDIO_CANON_INVENTORY_SHA256=$linux_canon_inventory" \
    --iidfile "$evidence/build.iid" -t "$3" \
    -f "$runtime/ENGINE_RUNTIME_C201/docker/Dockerfile" . \
    > "$evidence/build.log" 2>&1 || rc=$?
printf '%s\n' "$rc" > "$evidence/build.exit"
functional_rc=0
wait "$functional_pid" || functional_rc=$?
printf '%s\n' "$functional_rc" > "$evidence/functional-process.exit"
record_elapsed functional-and-build "$parallel_started"
if [ "$functional_rc" -ne 0 ]; then
    printf '%s\n' "Studio remaining functional gate failed; candidate not accepted. See $evidence/functional-process.log" >&2
    exit "$functional_rc"
fi
[ "$rc" -eq 0 ] || exit "$rc"
if ! PYTHONPATH="$PWD:$PWD/LAYER_5_QUALITY_ASSURANCE_C223" \
    "$engine_python" -B - "$evidence/functional-process.json" "$native_cases" \
    "$host_package/bin/anechoic-db-kernel" <<'PY'
from hashlib import sha256
import json
import sys
from pathlib import Path

from LAYER_1_TEST_GATES_C96.functional_process_suite import checked_manifest

try:
    report = json.loads(Path(sys.argv[1]).read_bytes())
    artifact, binary = (Path(arg).resolve(strict=True) for arg in sys.argv[2:])
    atoms = str(Path.cwd() / "_anechoic_anechoic/ENGINE_STUDIO_C200")
    manifest = checked_manifest(Path.cwd(), artifact)
    expected_commands = [
        [sys.executable, "-B", "-m", case["command_module"], str(binary), atoms, str(artifact)]
        for case in manifest
    ]
    commands = report["commands"]
    if (
        report["phase"] != "functional-process"
        or report["status"] != "passed"
        or report["exit_code"] != 0
        or not manifest
        or report["checked_manifest"] != manifest
        or report["python_executable"] != sys.executable
        or report["c202_binary"] != str(binary)
        or report["c202_binary_sha256"] != sha256(binary.read_bytes()).hexdigest()
        or [command["command"] for command in commands] != expected_commands
        or [command["name"] for command in commands] != [case["name"] for case in manifest]
        or any(command["status"] != "passed" or command["exit_code"] != 0 for command in commands)
    ):
        raise ValueError("receipt does not verify the registered cases for this checkout")
except (OSError, ValueError, KeyError, TypeError) as error:
    sys.exit(f"Invalid Studio functional-process receipt: {error}")
PY
then
    exit 2
fi
verify_source_tree
built=$(head -1 "$evidence/build.iid")
printf '%s\n' "$built" | grep -Eq '^sha256:[0-9a-f]{64}$'
image_info=$(docker --context orbstack image inspect "$built" \
    --format '{{.Id}} {{.Os}}/{{.Architecture}} {{index .Config.Labels "org.anechoic.runtime.stack"}}')
if [ "$image_info" != "$built linux/arm64 studio" ]; then
    printf '%s\n' 'Built image identity, platform, or Studio label did not match the candidate' >&2
    exit 2
fi
printf '%s\n' "$built" > "$evidence/image.id"

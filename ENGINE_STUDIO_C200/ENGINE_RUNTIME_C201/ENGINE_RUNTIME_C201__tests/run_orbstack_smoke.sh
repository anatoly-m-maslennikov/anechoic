#!/bin/sh
# From the repo root, exercise two disposable Projects on the exact local image.
set -eu
if [ "$#" -lt 3 ]; then
    echo 'Usage: sh run_orbstack_smoke.sh IMAGE EVIDENCE_DIRECTORY HOST_PORT [--require-tools --effect-cases GENERATED_PLAN]' >&2
    exit 2
fi
image=$1
out=$2
port=$3
listener_port=7777
shift 3
require_tools=false
effect_cases=
while [ "$#" -gt 0 ]; do
    case "$1" in
        --require-tools) require_tools=true; shift ;;
        --effect-cases)
            [ "$#" -ge 2 ] || { echo '--effect-cases requires GENERATED_PLAN' >&2; exit 2; }
            effect_cases=$2
            shift 2
            ;;
        *) echo 'Usage: sh run_orbstack_smoke.sh IMAGE EVIDENCE_DIRECTORY HOST_PORT [--require-tools --effect-cases GENERATED_PLAN]' >&2; exit 2 ;;
    esac
done
if [ "$require_tools" = true ] && [ -z "$effect_cases" ]; then
    echo 'Tool-effect smoke requires --effect-cases GENERATED_PLAN' >&2
    exit 2
fi
if [ "$require_tools" = false ] && [ -n "$effect_cases" ]; then
    echo '--effect-cases is only valid with --require-tools' >&2
    exit 2
fi
if [ "$require_tools" = true ] && ! printf '%s\n' "$image" | grep -Eq '^sha256:[0-9a-f]{64}$'; then
    echo 'Tool-effect smoke requires the full image ID from the candidate build' >&2
    exit 2
fi
studio=LAYER_4_ENGINE_STUDIO_C14
engine_python=${ENGINE_PYTHON:-"$studio/.venv-dev/bin/python"}
monotonic_ms() {
    "$engine_python" -B -c 'from time import monotonic_ns; print(monotonic_ns() // 1_000_000)'
}
started=$(monotonic_ms)
if [ "$require_tools" = true ]; then
    root=$(pwd -P)
    if [ "$(git rev-parse --show-toplevel)" != "$root" ]; then
        echo 'Run tool-effect smoke from the source checkout root' >&2
        exit 2
    fi
    revision=$("$engine_python" -E -B - "$image" "$effect_cases" "$0" <<'PY'
import sys
from pathlib import Path
from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.ENGINE_RUNTIME_C201__tests.live_canary_receipts import (
    CanaryReceiptError, _exact_text, _require_checkout_revision,
    _require_clean_checkout, _source_revision, _stage1_receipt,
)
from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.ENGINE_RUNTIME_C201__tests.stage1_effect_cases import Stage1EffectCases

try:
    image, supplied, runner = sys.argv[1:]
    source = Path.cwd()
    expected_runner = source / (
        "ENGINE_STUDIO_C200/ENGINE_RUNTIME_C201/ENGINE_RUNTIME_C201__tests/run_orbstack_smoke.sh"
    )
    if Path(runner).resolve(strict=True) != expected_runner:
        raise ValueError("run the smoke script from the invoking source checkout")
    plan = Path(supplied).resolve(strict=True)
    if plan.name != "stage1-effect-cases.json":
        raise ValueError("expected the candidate build's stage1-effect-cases.json")
    build = plan.parent
    revision = _source_revision(build)
    _require_checkout_revision(source, revision, "invoking source checkout")
    _require_clean_checkout(source, "invoking source checkout")
    if (_exact_text(build / "image.id", "build image.id") != image or
            _exact_text(build / "build.iid", "build IID") != image):
        raise ValueError("effect cases belong to a different immutable image ID")
    _stage1_receipt(Stage1EffectCases.load(plan),
                    build / "local-tools/verified-effect-cases.json", "local effect receipt")
    print(revision)
except (OSError, ValueError, CanaryReceiptError) as error:
    sys.exit(f"Invalid Studio tool-effect smoke input: {error}")
PY
    )
fi
name="anechoic-studio-smoke-$$"
mkdir "$out"
out=$(cd "$out" && pwd -P)
fixture="$out/Project A + 東京"
peer="$out/Peer Project 汉"
for root in "$fixture" "$peer"; do
    control="$root/_anechoic_anechoic"
    bucket="$control/01_TIER_1_ARCHITECTURE"
    mkdir -p "$bucket" "$control/LAYER_4_ENGINE_STUDIO_C14" "$root/.anechoic_runtime"
    # C202 requires a runtime-owned database directory without shared write bits.
    chmod 0700 "$root/.anechoic_runtime"
    cp AN-S-3037-SWE-PROJECT_DECLARATION--declare-anechoic.md "$root/"
    cp "_anechoic_anechoic/01_TIER_1_ARCHITECTURE/AN-S-3039-SWE-COMPONENT_DECLARATION--declare-engine-studio.md" \
        "$bucket/"
    chmod a+rx "$root" "$control" "$bucket" "$control/LAYER_4_ENGINE_STUDIO_C14"
    chmod a+r "$root/"*.md "$bucket/"*.md
done
"$engine_python" -E -B - "$fixture" "$peer" "$listener_port" > "$out/settings.toml" <<'PY'
import json
import sys

fixture, peer, listener_port = sys.argv[1:]
print('enabled_projects = ["/project", "/peer"]')
print(f"mcp_port = {int(listener_port)}")
print("[mcp_project_folders]")
print(f'"/peer" = {json.dumps(peer, ensure_ascii=False)}')
print(f'"/project" = {json.dumps(fixture, ensure_ascii=False)}')
PY
chmod a+rx "$out"
chmod a+r "$out/settings.toml"
write_mode=,readonly
if [ "$require_tools" = true ]; then
    chmod a+w "$fixture" "$fixture/_anechoic_anechoic/LAYER_4_ENGINE_STUDIO_C14"
    write_mode=
fi
orb() { docker --context orbstack "$@"; }
image_id=$(orb image inspect "$image" --format '{{.Id}}')
[ "$require_tools" = false ] || [ "$image" = "$image_id" ]
[ "$(orb image inspect "$image_id" --format '{{index .Config.Labels "org.anechoic.runtime.stack"}}')" = studio ]
printf '%s\n' "$image_id" > "$out/image.id"
orb run -d --name "$name" -p "127.0.0.1:$port:$listener_port" \
    --mount "type=bind,source=$fixture,target=/project$write_mode" \
    --mount "type=bind,source=$peer,target=/peer,readonly" \
    --mount "type=bind,source=$fixture/.anechoic_runtime,target=/project/.anechoic_runtime" \
    --mount "type=bind,source=$peer/.anechoic_runtime,target=/peer/.anechoic_runtime" \
    --mount "type=bind,source=$out/settings.toml,target=/etc/anechoic/settings.toml,readonly" \
    "$image_id" --settings /etc/anechoic/settings.toml --listen 0.0.0.0 > "$out/container.id"
cleanup() {
    status=0
    if [ "$(orb inspect "$name" --format '{{.State.Running}}')" = true ]; then
        orb stop --time 20 "$name" >/dev/null || status=1
    fi
    orb logs "$name" > "$out/container.log" 2>&1 || status=1
    orb inspect "$name" --format '{{.State.ExitCode}}' > "$out/container.exit" || status=1
    orb rm "$name" > "$out/container.removed" || status=1
    return "$status"
}
trap cleanup EXIT
[ "$(orb inspect "$name" --format '{{.Image}}')" = "$image_id" ]
[ "$(orb port "$name")" = "$listener_port/tcp -> 127.0.0.1:$port" ]
remaining=180
until orb exec "$name" test -s /var/lib/anechoic/session.json; do
    [ "$remaining" -gt 0 ] && [ "$(orb inspect "$name" --format '{{.State.Running}}')" = true ] || exit 1
    sleep 1
    remaining=$((remaining - 1))
done
orb exec "$name" sh -ec '
    test -s /project/.anechoic_runtime/project.duckdb
    test -s /peer/.anechoic_runtime/project.duckdb
    test ! -e /workspace/LAYER_4_ENGINE_STUDIO_C14/FEATURE_PROGRAMMATIC/MCP_PATCHBAY_C21
    test ! -e /workspace/LAYER_4_ENGINE_STUDIO_C14/FEATURE_PROGRAMMATIC/IWE_CONSOLE_C43
'
if [ "$require_tools" = true ]; then
    "$engine_python" -E -B -m "ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.ENGINE_RUNTIME_C201__tests.orbstack_mcp_smoke" \
        "$name" "http://127.0.0.1:$port" --fixture "$fixture" --peer-fixture "$peer" \
        --require-tools --effect-cases "$effect_cases" \
        --effect-receipt "$out/verified-effect-cases.json" > "$out/smoke.log" 2>&1
else
    "$engine_python" -B -m "ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.ENGINE_RUNTIME_C201__tests.orbstack_mcp_smoke" \
        "$name" "http://127.0.0.1:$port" --fixture "$fixture" --peer-fixture "$peer" > "$out/smoke.log" 2>&1
fi
trap - EXIT
cleanup
[ "$(head -1 "$out/container.exit")" = 0 ]
[ "$(grep -c 'Application shutdown complete' "$out/container.log")" -eq 2 ]
cat "$out/smoke.log"
finished=$(monotonic_ms)
printf '%s\n' "$((finished - started))" > "$out/smoke.elapsed-ms"
if [ "$require_tools" = true ]; then
    printf '%s\n' "$revision" > "$out/stage1-smoke.source.revision"
    printf '%s\n' "$image_id" > "$out/stage1-smoke.image"
    printf '%s\n' 'PASS exact Studio image, generated Stage 1 effects, one published MCP port, and clean OrbStack shutdown'
else
    printf '%s\n' 'DIAGNOSTIC PASS exact Studio image, one published MCP port, and clean OrbStack shutdown; this is not a Stage 1 effect acceptance'
fi

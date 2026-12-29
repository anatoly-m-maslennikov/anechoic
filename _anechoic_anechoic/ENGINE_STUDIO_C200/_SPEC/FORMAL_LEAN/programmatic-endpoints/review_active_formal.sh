#!/bin/sh
set -eu

if [ "$#" -lt 6 ]; then
    printf '%s\n' 'Usage: sh review_active_formal.sh LEAN C213_PACKAGE MODEL_JSON ACTIVE_PINS EVIDENCE_DIR ROOT [ROOT ...]' >&2
    exit 2
fi
lean=$1
package=$2
model=$3
pins=$4
evidence=$5
shift 5
for path in "$lean" "$package" "$model" "$pins" "$evidence"; do
    case "$path" in /*) ;; *) printf '%s\n' "Expected absolute path: $path" >&2; exit 2 ;; esac
done

here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
repo=$(CDPATH='' cd -- "$here/../../../../.." && pwd -P)
parent=$(CDPATH='' cd -- "$(dirname -- "$evidence")" && pwd -P)
case "$parent/" in
    "$repo/"*) printf '%s\n' 'Evidence directory must be outside the checkout.' >&2; exit 2 ;;
esac
evidence="$parent/$(basename -- "$evidence")"
mkdir -- "$evidence"

run_phase() {
    log="$evidence/$1.log"
    shift
    if "$@" > "$log" 2>&1; then
        printf '%s\n' "PASS: $log"
    else
        result=$?
        printf '%s\n' "STOP ($result): $log" >&2
        exit "$result"
    fi
}

run_phase 01-source-plan sh "$here/verify.sh" --source-plan "$evidence/source-plan" "$pins"
plan="$evidence/source-plan/plan.json"
run_phase 02-statement-limit env ANECHOIC_STUDIO_REVIEW_PLAN="$plan" sh "$here/verify.sh" --statement-limit "$lean"
if [ ! -s "$evidence/source-plan/parser-inputs.json" ]; then
    printf '%s\n' 'Parser check did not produce bound input evidence.' >&2
    exit 1
fi

# Convert positional roots to the helper's repeatable --root without evaluating input.
count=$#
while [ "$count" -gt 0 ]; do
    root=$1
    shift
    set -- "$@" "--root=$root"
    count=$((count - 1))
done
run_phase 03-compile-export python3 -B "$here/review_active_formal.py" \
    --plan "$plan" --lean "$lean" --c213-package "$package" --model-json "$model" \
    --scratch-parent "$evidence" "$@"
printf '%s\n' "Scoped Formal review passed: $evidence"

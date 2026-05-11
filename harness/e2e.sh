#!/usr/bin/env bash
# End-to-end harness (T-301).
#
# Drives the full pipeline (request -> planner -> reviewer -> executor ->
# validator -> archivist -> memory_writer + catalog_builder) inside an
# isolated working directory and verifies the resulting state.jsonl chain.
#
# Exit 0 on full success; non-zero with an explanatory message otherwise.
#
# Flags:
#   --work-dir <path>      Force the work directory (created if absent).
#                          Default: mktemp -d under $TMPDIR.
#   --keep-work-dir        Do not delete the work directory on exit.
#   --seed <n>             Replay seed; default 42.
#   --frozen-time <iso>    Pinned UTC clock; default 2026-05-11T00:00:00Z.
#   --task-id <id>         Override task id; default TASK-2026-0001.
#   --plan-id <id>         Override plan id; default PLAN-2026-0001.
#   --request-id <id>      Override request id; default REQ-2026-0001.
#   --non-deterministic    Skip the replay context (real clock + RNG).
#   --ack-deadline <s>     Seconds to wait for pipeline acks; default 10.
#   --python <bin>         Python interpreter; default python3.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

WORK_DIR=""
KEEP_WORK=0
SEED=42
FROZEN_TIME="2026-05-11T00:00:00.000000Z"
TASK_ID="TASK-2026-0001"
PLAN_ID="PLAN-2026-0001"
REQUEST_ID="REQ-2026-0001"
ACK_DEADLINE=10.0
NON_DETERMINISTIC=0
KEYS_FROM=""
PYTHON_BIN="${PYTHON:-python3}"

usage() {
    sed -n '1,40p' "${BASH_SOURCE[0]}"
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --work-dir) WORK_DIR="$2"; shift 2 ;;
        --keep-work-dir) KEEP_WORK=1; shift ;;
        --seed) SEED="$2"; shift 2 ;;
        --frozen-time) FROZEN_TIME="$2"; shift 2 ;;
        --task-id) TASK_ID="$2"; shift 2 ;;
        --plan-id) PLAN_ID="$2"; shift 2 ;;
        --request-id) REQUEST_ID="$2"; shift 2 ;;
        --ack-deadline) ACK_DEADLINE="$2"; shift 2 ;;
        --keys-from) KEYS_FROM="$2"; shift 2 ;;
        --non-deterministic) NON_DETERMINISTIC=1; shift ;;
        --python) PYTHON_BIN="$2"; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "unknown flag: $1" >&2; usage >&2; exit 2 ;;
    esac
done

if [[ -z "${WORK_DIR}" ]]; then
    WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/skyler-e2e.XXXXXX")"
fi
mkdir -p "${WORK_DIR}"

cleanup() {
    if [[ "${KEEP_WORK}" -eq 0 ]]; then
        rm -rf "${WORK_DIR}"
    fi
}
trap cleanup EXIT

EXTRA_FLAGS=()
[[ "${NON_DETERMINISTIC}" -eq 1 ]] && EXTRA_FLAGS+=("--non-deterministic")
[[ -n "${KEYS_FROM}" ]] && EXTRA_FLAGS+=("--keys-from" "${KEYS_FROM}")

PYTHONPATH="${REPO_ROOT}${PYTHONPATH:+:${PYTHONPATH}}" \
    "${PYTHON_BIN}" "${REPO_ROOT}/harness/run_e2e.py" \
    --work-dir "${WORK_DIR}" \
    --seed "${SEED}" \
    --frozen-time "${FROZEN_TIME}" \
    --task-id "${TASK_ID}" \
    --plan-id "${PLAN_ID}" \
    --request-id "${REQUEST_ID}" \
    --ack-deadline "${ACK_DEADLINE}" \
    ${EXTRA_FLAGS[@]+"${EXTRA_FLAGS[@]}"}

echo "harness/e2e.sh: success (work_dir=${WORK_DIR})"

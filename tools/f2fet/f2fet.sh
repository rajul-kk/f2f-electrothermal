#!/bin/bash
# Host launcher for `python -m f2fet` inside the pinned OpenTSense solver image.
# Stages code read-only, mounts inputs read-only, writes inputs.sha256 beside outputs,
# and optionally acquires a job slot via slots.py. Whole script wrapped in main().
set -euo pipefail

main() {
    local IMG="sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98"
    local SCRIPT_DIR REPO_ROOT
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

    OUT_DIR=""
    local OPENTSENSE_REPO="${OPENTSENSE_ROOT:-}"
    local CACHE_DIR=""
    local MEM="6g"
    local CPUS="4"
    local TIMEOUT="900"
    local SLOT_SPEC=""
    SLOTS_PY="${SLOTS_PY:-}"
    IN_MOUNTS=()

    usage() {
        cat >&2 <<'EOF'
usage: f2fet.sh --out <dir> [--opentsense <repo>] [--in <name>=<path>]...
                [--cache <dir>] [--memory <6g>] [--cpus <4>] [--timeout <900>]
                [--slot <job>:<class>:<gb>:<min>] -- <f2fet-command> [args...]
EOF
        exit 2
    }

    while (( $# > 0 )); do
        case "$1" in
            --out) [[ $# -ge 2 ]] || usage; OUT_DIR="$2"; shift 2 ;;
            --opentsense) [[ $# -ge 2 ]] || usage; OPENTSENSE_REPO="$2"; shift 2 ;;
            --in) [[ $# -ge 2 ]] || usage; IN_MOUNTS+=("$2"); shift 2 ;;
            --cache) [[ $# -ge 2 ]] || usage; CACHE_DIR="$2"; shift 2 ;;
            --memory) [[ $# -ge 2 ]] || usage; MEM="$2"; shift 2 ;;
            --cpus) [[ $# -ge 2 ]] || usage; CPUS="$2"; shift 2 ;;
            --timeout) [[ $# -ge 2 ]] || usage; TIMEOUT="$2"; shift 2 ;;
            --slot) [[ $# -ge 2 ]] || usage; SLOT_SPEC="$2"; shift 2 ;;
            --) shift; break ;;
            -h|--help) usage ;;
            *) echo "f2fet.sh: unknown option: $1" >&2; usage ;;
        esac
    done

    [[ -n "$OUT_DIR" && $# -ge 1 ]] || usage
    if [[ -z "$OPENTSENSE_REPO" ]]; then   # same rule as f2fet.default_opentsense_root: the imported package's checkout
        OPENTSENSE_REPO="$(python -c 'import sys; sys.path.insert(0, sys.argv[1]); import f2fet
print(f2fet.default_opentsense_root())' "$SCRIPT_DIR/..")" ||
            { echo "f2fet.sh: no OpenTSense checkout: pass --opentsense, set OPENTSENSE_ROOT or install it" >&2; exit 2; }
    fi
    [[ -d "$OPENTSENSE_REPO/opentsense" ]] || { echo "f2fet.sh: invalid --opentsense repo: $OPENTSENSE_REPO" >&2; exit 2; }
    [[ "$TIMEOUT" =~ ^[1-9][0-9]*$ ]] || { echo "f2fet.sh: --timeout must be a positive integer" >&2; exit 2; }

    local OTR
    OTR="$(cd "$OPENTSENSE_REPO" && pwd)"
    mkdir -p "$OUT_DIR"
    OUT_DIR="$(cd "$OUT_DIR" && pwd)"

    STAGE="$OUT_DIR/.f2fet_stage_$$"
    mkdir -p "$STAGE/tools/f2fet" "$STAGE/pkg"

    ACTIVE_CONTAINER=""
    SLOT_ID=""
    STATUS="FAILED"
    STAGE_HASH_FILE="$OUT_DIR/.stage_$$.sha256"
    IN_HASH_FILE="$OUT_DIR/.inputs_check_$$.sha256"

    host_path() {
        if [[ -d "$1" ]]; then
            (cd "$1" && (pwd -W 2>/dev/null || pwd))
        else
            local d b
            d="$(cd "$(dirname "$1")" && (pwd -W 2>/dev/null || pwd))"
            b="$(basename "$1")"
            printf '%s/%s\n' "$d" "$b"
        fi
    }

    manifest_dir() {
        (cd "$1" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum)
    }

    hash_inputs() {
        local entry name path abs
        for entry in "${IN_MOUNTS[@]+"${IN_MOUNTS[@]}"}"; do
            name="${entry%%=*}"
            path="${entry#*=}"
            if [[ -d "$path" ]]; then
                abs="$(cd "$path" && pwd)"
                (cd "$abs" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum \
                    | sed "s| [ *]\\./|  /in/${name}/|")
            else
                sha256sum "$path" | awk -v n="/in/${name}" '{print $1 "  " n}'
            fi
        done
    }

    finish() {
        local rc=$?
        trap - EXIT INT TERM
        if [[ -n "$ACTIVE_CONTAINER" ]]; then
            docker stop --time 5 "$ACTIVE_CONTAINER" >> "$OUT_DIR/run.log" 2>&1 || true
        fi
        if [[ -f "$STAGE_HASH_FILE" && -d "$STAGE" ]]; then
            if [[ -n "$(find "$STAGE" ! -type f ! -type d)" ]] || ! manifest_dir "$STAGE" | cmp -s - "$STAGE_HASH_FILE"; then
                echo "f2fet.sh: staged code changed mid-run" >> "$OUT_DIR/run.log"
                rc=3
                STATUS="FAILED"
            fi
        fi
        if [[ -f "$IN_HASH_FILE" ]]; then
            if ! hash_inputs | cmp -s - "$IN_HASH_FILE"; then
                echo "f2fet.sh: mounted inputs changed mid-run" >> "$OUT_DIR/run.log"
                rc=3
                STATUS="FAILED"
            fi
        fi
        rm -rf "$STAGE" "$STAGE_HASH_FILE" "$IN_HASH_FILE"
        if [[ -n "$SLOT_ID" ]]; then
            python "$SLOTS_PY" release "$SLOT_ID" >/dev/null 2>&1 || true
        fi
        printf 'status=%s rc=%s\n' "$STATUS" "$rc" > "$OUT_DIR/status.txt.partial"
        mv "$OUT_DIR/status.txt.partial" "$OUT_DIR/status.txt"
        exit "$rc"
    }
    trap finish EXIT INT TERM

    # Validate --in mounts (no symlinks, valid unique mount names).
    local -a DOCKER_IN_ARGS=()
    local -A SEEN_IN=()
    local entry name path h_in
    for entry in "${IN_MOUNTS[@]+"${IN_MOUNTS[@]}"}"; do
        [[ "$entry" == *=* ]] || { echo "f2fet.sh: --in must be <name>=<path>: $entry" >&2; exit 2; }
        name="${entry%%=*}"
        path="${entry#*=}"
        [[ "$name" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "f2fet.sh: invalid input mount name: $name" >&2; exit 2; }
        [[ -z "${SEEN_IN[$name]+x}" ]] || { echo "f2fet.sh: duplicate --in mount name: $name" >&2; exit 2; }
        SEEN_IN[$name]=1
        [[ -e "$path" && ! -L "$path" ]] || { echo "f2fet.sh: input missing or symlink: $path" >&2; exit 2; }
        if [[ -d "$path" ]]; then
            [[ -z "$(find "$path" ! -type f ! -type d)" ]] || { echo "f2fet.sh: input dir has symlinks/special files: $path" >&2; exit 2; }
        fi
        h_in="$(host_path "$path")"
        DOCKER_IN_ARGS+=(-v "$h_in:/in/$name:ro")
    done

    # Stage f2fet code and an OpenTSense package snapshot.
    local f
    for f in "$REPO_ROOT"/tools/f2fet/*.py "$REPO_ROOT/tools/f2fet/f2fet.sh"; do
        [[ -f "$f" && ! -L "$f" ]] || continue
        cp "$f" "$STAGE/tools/f2fet/"
    done

    local -a PKG_PATHS=(opentsense gates/g93/stacks.py configs/stacks/g71_3d.yaml)
    [[ -z "$(cd "$OTR" && find "${PKG_PATHS[@]}" -type l)" ]] || { echo "f2fet.sh: opentsense contains symlink" >&2; exit 2; }
    (cd "$OTR" && find "${PKG_PATHS[@]}" -type f ! -path '*/__pycache__/*' \
        | LC_ALL=C sort | tar -cf - -T -) | tar -xf - -C "$STAGE/pkg"
    [[ -z "$(find "$STAGE" ! -type f ! -type d)" ]] || { echo "f2fet.sh: staged tree has special file" >&2; exit 2; }

    # Verify pinned Docker image identity.
    [[ "$(docker image inspect "$IMG" --format '{{.Id}}')" == "$IMG" ]] || {
        echo "f2fet.sh: pinned image mismatch ($IMG)" >&2
        exit 2
    }

    # Acquire slot if requested via --slot <job>:<class>:<gb>:<min>.
    if [[ -n "$SLOT_SPEC" ]]; then
        IFS=':' read -r s_job s_cls s_gb s_min <<< "$SLOT_SPEC"
        [[ -n "$s_job" && -n "$s_cls" && -n "$s_gb" && -n "$s_min" ]] || {
            echo "f2fet.sh: --slot expects <job>:<class>:<gb>:<min>" >&2
            exit 2
        }
        [[ -f "$SLOTS_PY" ]] || { echo "f2fet.sh: --slot needs SLOTS_PY (the slots.py job-slot tool)" >&2; exit 2; }
        local winpid
        winpid="$(cat /proc/$$/winpid 2>/dev/null || echo $$)"
        SLOT_ID="$(python "$SLOTS_PY" acquire "$s_job" "$s_cls" "$s_gb" "$s_min" "$winpid" 2>&1 | tail -1)"
        [[ "$SLOT_ID" =~ ^[0-9a-f]{8}$ ]] || { echo "f2fet.sh: slot refused: $SLOT_ID" >&2; exit 1; }
    fi

    # Write inputs.sha256 with image digest, staged code hashes, and mounted input hashes.
    manifest_dir "$STAGE" > "$STAGE_HASH_FILE"
    hash_inputs > "$IN_HASH_FILE"
    {
        printf 'image %s\n' "$IMG"
        sed 's| [ *]\./|  stage/|' "$STAGE_HASH_FILE"
        cat "$IN_HASH_FILE"
    } > "$OUT_DIR/inputs.sha256.partial"
    mv "$OUT_DIR/inputs.sha256.partial" "$OUT_DIR/inputs.sha256"

    local STAGE_HOST OUT_HOST
    STAGE_HOST="$(host_path "$STAGE")"
    OUT_HOST="$(host_path "$OUT_DIR")"

    local -a DOCKER_CACHE_ARGS=()
    if [[ -n "$CACHE_DIR" ]]; then
        mkdir -p "$CACHE_DIR"
        DOCKER_CACHE_ARGS+=(-v "$(host_path "$CACHE_DIR"):/cache")
    fi

    local SUBCMD="${1//[^A-Za-z0-9_.-]/_}"
    ACTIVE_CONTAINER="f2fet-${SUBCMD}-$$"
    local rc=0
    MSYS_NO_PATHCONV=1 timeout -k 10 "$((TIMEOUT + 15))" docker run --rm --init \
        --name "$ACTIVE_CONTAINER" --stop-timeout 5 --network none --cgroupns private \
        --memory "$MEM" --memory-swap "$MEM" --cpus "$CPUS" \
        -e PYTHONDONTWRITEBYTECODE=1 \
        -e PYTHONPATH=/stage/tools:/stage/pkg \
        -e OPENTSENSE_IMAGE="$IMG" \
        -e OPENTSENSE_ROOT=/stage/pkg \
        -e OMP_NUM_THREADS="$CPUS" \
        -e OPENBLAS_NUM_THREADS="$CPUS" \
        -v "$STAGE_HOST:/stage:ro" \
        -v "$OUT_HOST:/out" \
        "${DOCKER_CACHE_ARGS[@]+"${DOCKER_CACHE_ARGS[@]}"}" \
        "${DOCKER_IN_ARGS[@]+"${DOCKER_IN_ARGS[@]}"}" \
        "$IMG" python -B -m f2fet "$@" \
        > "$OUT_DIR/run.log" 2>&1 || rc=$?

    # On a nonzero exit (e.g. timeout killed the client) keep the name so finish() stops the container.
    if (( rc == 0 )); then
        ACTIVE_CONTAINER=""
        STATUS="COMPLETE"
    fi
    exit "$rc"
}

main "$@"

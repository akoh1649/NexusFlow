---
name: bash-automation
description: Converts natural language descriptions of repetitive or complex tasks into robust shell scripts. Handles file operations, bulk transforms, log processing, scheduled jobs, system monitoring, pipeline orchestration, and cross-platform automation. Dry-runs before execution. No external API required.
---

# Bash Automation Skill

## When to use
Activate when the user describes any of the following:
- Repetitive file/directory operations (rename, move, compress, deduplicate)
- Bulk text transformations across multiple files
- Log parsing, filtering, or aggregation
- System monitoring or health checks
- Scheduled or triggered automation (cron-ready scripts)
- Pipeline orchestration (chaining multiple tools: find, awk, sed, xargs, jq)
- Build or deployment helper scripts
- Data extraction from structured text (CSV, JSON, XML via shell tools)
- Cross-platform tasks (macOS/Linux compatibility)
- Any "I keep doing this manually, automate it" request

## Workflow

### Phase 1 — Understand
1. `list_files` the working directory to see what files exist.
2. Identify:
   - Input sources (files, directories, stdin, command output)
   - Transformation or operation needed
   - Output destination (new file, in-place, stdout, archive)
   - Whether the script should be idempotent (safe to run multiple times)
   - Whether a `--dry-run` mode is needed (always yes for destructive ops)
   - Target OS (default: Linux; note macOS differences where relevant)

### Phase 2 — Write the Script
`write_file("scripts/<task_name>.sh", ...)` using this template:

```bash
#!/usr/bin/env bash
# =============================================================================
# <task_name>.sh — <one-line description>
# Usage: ./<task_name>.sh [--dry-run] [ARGS...]
# Requirements: bash ≥ 4.0, coreutils
# =============================================================================
set -euo pipefail
IFS=$'\n\t'

# ── Config ────────────────────────────────────────────────────────────────────
DRY_RUN=false
LOG_FILE="${TMPDIR:-/tmp}/<task_name>_$(date +%Y%m%d_%H%M%S).log"

# ── Argument parsing ──────────────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=true ; shift ;;
    -h|--help) usage ; exit 0 ;;
    --) shift ; break ;;
    *) break ;;
  esac
done

# ── Logging ───────────────────────────────────────────────────────────────────
log()  { echo "[$(date +%H:%M:%S)] $*" | tee -a "$LOG_FILE" ; }
warn() { echo "[WARN] $*" | tee -a "$LOG_FILE" >&2 ; }
die()  { echo "[ERROR] $*" >&2 ; exit 1 ; }

# ── Dependency checks ─────────────────────────────────────────────────────────
require() { command -v "$1" &>/dev/null || die "Required tool not found: $1" ; }
# require jq ; require awk

# ── Dry-run wrapper ───────────────────────────────────────────────────────────
run() {
  if $DRY_RUN; then log "[DRY-RUN] $*" ; else "$@" ; fi
}

# ── Main ──────────────────────────────────────────────────────────────────────
main() {
  log "Starting <task_name>"
  # ... implementation ...
  log "Done. Log saved to $LOG_FILE"
}

main "$@"
```

### Phase 3 — Test
```bash
bash scripts/<task_name>.sh --dry-run 2>&1 | head -40
```
Check for:
- `set -e` triggered unexpectedly (common with `grep` returning non-zero on no match → use `grep ... || true`)
- Unbound variable errors (`set -u`)
- Path expansion issues with spaces

### Phase 4 — Execute and Verify
If dry-run looks good:
```bash
bash scripts/<task_name>.sh 2>&1
```
Then `list_files` to confirm expected outputs.

### Phase 5 — Document
Append `## Usage` and `## Examples` blocks at the top of the script.

## Key rules
- **Always `set -euo pipefail`** — no exceptions.
- **Always quote variables** — `"$var"`, `"$@"`, never bare `$var`.
- **Always dry-run before destructive operations** — delete, overwrite, move.
- **Never hardcode absolute paths** — use `$1`, env vars, or auto-detect via `$(dirname "$0")`.
- **Idempotency** — scripts should be safely re-runnable: check before creating, use `mkdir -p`, use `cp -n` (no-clobber).
- **macOS portability** — `sed -i ''` not `sed -i`; use `gfind`/`gawk` if GNU tools needed.
- **xargs safety** — always use `xargs -0` with `find -print0` to handle filenames with spaces.
- **Large file safety** — stream with `while IFS= read -r line` instead of loading entire files into variables.
- **Signal trapping** — for scripts that create temp files, always `trap 'rm -f "$TMPFILE"' EXIT`.

## Common Patterns

### Bulk rename
```bash
find "$DIR" -maxdepth 1 -name "*.jpg" -print0 | while IFS= read -r -d '' f; do
  new="${f%.jpg}_$(date -r "$f" +%Y%m%d).jpg"
  run mv -- "$f" "$new"
done
```

### Find + replace across files
```bash
grep -rlZ "old_string" "$DIR" | xargs -0 sed -i 's/old_string/new_string/g'
```

### Log rotation / compression
```bash
find "$LOG_DIR" -name "*.log" -mtime +30 -print0 | xargs -0 -I{} gzip "{}"
```

### Parallel execution
```bash
export -f process_file
find "$DIR" -name "*.csv" -print0 | xargs -0 -P 4 -I{} bash -c 'process_file "$@"' _ {}
```

### JSON processing with jq
```bash
jq -r '.items[] | [.id, .name, .status] | @csv' input.json > output.csv
```

### Progress indicator
```bash
total=$(find "$DIR" -name "*.py" | wc -l)
count=0
find "$DIR" -name "*.py" -print0 | while IFS= read -r -d '' f; do
  ((count++)) ; log "[$count/$total] Processing $f"
  # ...
done
```

## Edge Cases to Handle
- Files with spaces, Unicode, or special chars in names → use `-print0`/`-d ''`
- Empty directories → check `[ -z "$(ls -A "$dir")" ]`
- Symlinks — decide whether to follow (`-L`) or skip
- Permission denied on some files → add `2>/dev/null || warn "Skipped $f"`
- Disk full mid-script → check `df -h` before large operations
- Script interrupted mid-batch → use a state file or atomic moves to ensure resumability

## Example invocations
- "Rename all PNG files in Downloads to include today's date prefix"
- "Find Python files modified in the last 7 days and archive them"
- "Write a script to compress logs older than 30 days and delete ones older than 90"
- "Parse this nginx access log and count requests per IP"
- "Sync two directories, excluding .git and node_modules"
- "Monitor a folder and trigger a command when a new file appears"

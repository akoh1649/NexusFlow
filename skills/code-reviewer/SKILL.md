---
name: code-reviewer
description: Comprehensive code review for Python, JavaScript/TypeScript, Go, and shell scripts. Runs linters (ruff, eslint, staticcheck), performs security audits (bandit, semgrep patterns), evaluates architecture and maintainability, detects logic bugs and performance anti-patterns, and writes a structured review with severity ratings and concrete fix examples. No external API required.
---

# Code Reviewer Skill

## When to use
Activate when the user asks for any of the following:
- Code review, quality audit, or "what's wrong with this code"
- Security scan or vulnerability check
- Performance analysis or optimization hints
- Pre-merge / pre-PR review
- "Is this production-ready?" assessment
- Architecture or design pattern critique
- Complexity analysis or refactoring guidance
- Multi-file or full-directory review

Supports: Python, JavaScript, TypeScript, Go, Bash/Shell.  
Falls back to general principles for other languages.

## Workflow

### Phase 1 — Discover and Read
1. `list_files` to find all source files (`.py`, `.js`, `.ts`, `.go`, `.sh`).
2. If a single file is specified, read it. If a directory, read all non-test source files first, then tests.
3. Note: file size, language, apparent purpose, and entry points.

### Phase 2 — Automated Linting

**Python:**
```bash
# Prefer ruff (fastest); fall back to flake8, then pylint
ruff check <path> --output-format=json 2>/dev/null || \
flake8 <path> --format=json 2>/dev/null || \
pylint <path> --output-format=json 2>/dev/null
```
```bash
# Security scan
bandit -r <path> -f json 2>/dev/null || true
```
```bash
# Type coverage (if mypy available)
mypy <path> --ignore-missing-imports 2>&1 | tail -5 || true
```

**JavaScript / TypeScript:**
```bash
npx eslint <path> --format=json 2>/dev/null || true
npx tsc --noEmit 2>&1 | tail -20 || true
```

**Go:**
```bash
go vet ./... 2>&1 || true
staticcheck ./... 2>&1 || true
```

**Shell:**
```bash
shellcheck <file> --format=json 2>/dev/null || true
```

### Phase 3 — Manual Reasoning Pass
Read each file carefully. Look for issues linters miss:

**Logic bugs:**
- Off-by-one errors in loops or slice indexing
- Missing `return` in branches (silent `None` return)
- Mutating a list/dict while iterating over it
- Race conditions in async/threaded code
- Incorrect boolean operator precedence (`and`/`or` vs `&`/`|`)

**Security vulnerabilities:**
- SQL injection: f-string or `.format()` in query strings
- Path traversal: unsanitized user input in file paths (check for `../`)
- Command injection: `os.system`, `subprocess.shell=True` with user input
- Hardcoded credentials: API keys, passwords, tokens in source
- Insecure deserialization: `pickle.loads`, `yaml.load` (not `safe_load`)
- XSS: unescaped user content in HTML templates
- SSRF: requests to user-controlled URLs without allowlist

**Performance anti-patterns:**
- N+1 query loops (DB call inside a loop)
- Reading an entire large file into memory (`file.read()` on multi-GB files)
- Repeated expensive computation inside a loop (move outside)
- Inefficient data structures (list lookup O(n) where dict/set would be O(1))
- Missing indexes on frequently-queried columns (if ORM models present)
- Synchronous I/O blocking an async event loop

**Maintainability:**
- Functions >50 lines (split into smaller units)
- Nesting depth >4 (refactor with early returns)
- Duplicated code blocks (extract to a function)
- Magic numbers/strings (define as named constants)
- Missing docstrings on public APIs
- Overly broad `except Exception` without logging
- Dead code (unused imports, unreachable branches)

**Architecture:**
- God objects / classes doing too many things
- Tight coupling (class instantiates its own dependencies instead of accepting them)
- Circular imports
- Global mutable state shared across modules

### Phase 4 — Write Review Report
`write_file("code_review.md", ...)`:

```markdown
# Code Review: <filename/directory>
**Reviewed:** <date>  **Language:** Python 3.x  **Files:** N

## Scorecard
| Category | Score | Critical | Warning | Suggestion |
|----------|-------|----------|---------|------------|
| Correctness | 7/10 | 2 | 3 | 1 |
| Security | 8/10 | 1 | 1 | 2 |
| Performance | 6/10 | 0 | 2 | 3 |
| Maintainability | 7/10 | 0 | 4 | 5 |

## Issues

### 🔴 Critical

#### [L42] SQL Injection via f-string
**File:** db.py **Line:** 42
**Problem:** `query = f"SELECT * FROM users WHERE name = '{name}'"` — user input directly interpolated.
**Fix:**
```python
query = "SELECT * FROM users WHERE name = %s"
cursor.execute(query, (name,))
```

### 🟡 Warning
...

### 🔵 Suggestion
...

## Top 3 Highest-Impact Changes
1. **Fix SQL injection on line 42** — direct security risk
2. **Add input validation to `process_file()`** — path traversal possible
3. **Extract DB connection logic** — currently repeated in 4 places

## What's Done Well
- Consistent naming conventions
- Good use of type hints in public API
```

## Key rules
- **Show concrete fixes** for every critical and warning issue — not just "use parameterized queries" but the actual fixed code.
- **Translate linter codes** to plain language — don't just output `E501: line too long`.
- **Prioritize by impact** — start with security, then correctness, then performance, then style.
- **Acknowledge good patterns** — at least one "what's done well" section for morale.
- **One report for whole directory** — not per-file noise. Group issues by severity, not by file.
- **Never invent issues** — if uncertain, mark as "potential concern, verify in context".
- **For files >500 lines**, focus the manual pass on public APIs, entry points, and areas flagged by linters.

## Edge Cases to Handle
- Minified or auto-generated files → skip (`.min.js`, `_pb2.py`, migrations)
- Test files → review separately with lower severity for "magic values" and direct instantiation
- Config files → check for hardcoded secrets specifically
- Very large files (>2000 lines) → sample key sections + linter results
- No linter available → rely entirely on manual reasoning pass; note in report

## Example invocations
- "Review my worker_tools.py"
- "Security audit the entire modes/ folder"
- "Find performance bottlenecks in this code"
- "Is this production-ready? Check everything"
- "What design patterns am I violating here?"
- "Review my JavaScript API handlers for XSS and injection"

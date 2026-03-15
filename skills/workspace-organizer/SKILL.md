---
name: workspace-organizer
description: Audits and reorganizes a cluttered WorkDatabase task folder. Inventories all files, classifies them by type and topic, detects duplicates by content hash, identifies large/temp/broken files, proposes a clean directory structure, reorganizes safely (never deletes — archives), creates a searchable README index, and generates a before/after summary report. No external API required.
---

# Workspace Organizer Skill

## When to use
Activate when the user wants to:
- Organize a messy or cluttered task folder
- Find and remove duplicates without data loss
- Understand what files are in a folder ("What's in here?")
- Create a README or index for a project folder
- Archive old or superseded files
- Standardize naming conventions across a project
- "Clean up my workspace"
- "Reorganize all these output files"
- "This folder is a mess after all those agent runs"

## Workflow

### Phase 1 — Full Inventory
1. `list_files("")` to get a recursive listing of all files.
2. Gather stats for each file:

```python
import os
import hashlib
from pathlib import Path
from datetime import datetime

def audit_files(root):
    inventory = []
    for f in Path(root).rglob("*"):
        if f.is_file():
            stat = f.stat()
            # Compute MD5 for duplicate detection (truncate read for large files)
            with open(f, 'rb') as fh:
                content = fh.read(65536)  # first 64KB for fingerprint
                md5 = hashlib.md5(content).hexdigest()
            inventory.append({
                'path': str(f.relative_to(root)),
                'name': f.name,
                'stem': f.stem,
                'ext': f.suffix.lower(),
                'size_bytes': stat.st_size,
                'size_human': fmt_size(stat.st_size),
                'modified': datetime.fromtimestamp(stat.st_mtime).isoformat(),
                'md5_prefix': md5[:12],  # short fingerprint
            })
    return inventory

def fmt_size(n):
    for unit in ['B','KB','MB','GB']:
        if n < 1024: return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"
```

### Phase 2 — Classify Each File
Assign each file a `category` and `topic`:

```python
CATEGORIES = {
    'code':     ['.py', '.js', '.ts', '.go', '.sh', '.bash', '.rb', '.java', '.cpp'],
    'data':     ['.csv', '.json', '.xlsx', '.xls', '.tsv', '.parquet', '.sqlite', '.db'],
    'docs':     ['.md', '.txt', '.rst', '.org', '.adoc'],
    'reports':  [],   # inferred from filename
    'charts':   ['.png', '.jpg', '.jpeg', '.svg', '.gif', '.webp'],
    'pdfs':     ['.pdf'],
    'scripts':  ['.sh', '.bash', '.zsh', '.ps1', '.bat'],
    'config':   ['.yml', '.yaml', '.toml', '.ini', '.cfg', '.env', '.json'],
    'archive':  ['.zip', '.tar', '.gz', '.bz2', '.7z'],
    'log':      ['.log', '.out'],
    'latex':    ['.tex', '.bib', '.sty', '.cls'],
    'temp':     [],  # inferred from filename patterns
}

TEMP_PATTERNS = ['tmp', 'temp', 'backup', 'bak', 'old', 'copy', 'draft_', '_v1', '_v2',
                 'test_output', '.DS_Store', 'Thumbs.db', '__pycache__']

REPORT_PATTERNS = ['report', 'summary', 'analysis', 'results', 'output', 'final']

def classify(file_info):
    name_lower = file_info['stem'].lower()
    ext = file_info['ext']
    
    # Temp files
    if any(p in name_lower for p in TEMP_PATTERNS):
        return 'temp', 'cleanup'
    
    # Reports (by name)
    if any(p in name_lower for p in REPORT_PATTERNS) and ext in ('.md', '.txt', '.pdf', '.html'):
        return 'reports', infer_topic(name_lower)
    
    # By extension
    for cat, exts in CATEGORIES.items():
        if ext in exts:
            return cat, infer_topic(name_lower)
    
    return 'other', 'uncategorized'

def infer_topic(name):
    # Common topic keywords
    topics = {
        'data':       ['data', 'dataset', 'csv', 'raw', 'clean', 'processed'],
        'analysis':   ['analysis', 'analyze', 'analys', 'eda', 'explore'],
        'model':      ['model', 'train', 'predict', 'ml', 'ai', 'neural'],
        'api':        ['api', 'endpoint', 'route', 'server', 'http'],
        'test':       ['test', 'spec', 'mock', 'fixture'],
        'config':     ['config', 'settings', 'env', 'setup'],
        'docs':       ['doc', 'readme', 'wiki', 'guide', 'manual'],
        'output':     ['output', 'result', 'final', 'export', 'deliverable'],
    }
    for topic, keywords in topics.items():
        if any(k in name for k in keywords):
            return topic
    return 'general'
```

### Phase 3 — Detect Issues

**Duplicates (by content hash):**
```python
from collections import defaultdict
hash_groups = defaultdict(list)
for f in inventory:
    hash_groups[f['md5_prefix']].append(f)
duplicates = {h: files for h, files in hash_groups.items() if len(files) > 1}
```

**Large files (>10MB):**
```python
large_files = [f for f in inventory if f['size_bytes'] > 10 * 1024 * 1024]
```

**Empty files:**
```python
empty_files = [f for f in inventory if f['size_bytes'] == 0]
```

**Very old files (>90 days):**
```python
from datetime import datetime, timedelta
cutoff = datetime.now() - timedelta(days=90)
old_files = [f for f in inventory if datetime.fromisoformat(f['modified']) < cutoff]
```

**Naming inconsistencies:**
```python
# Mixed naming: some files use camelCase, others snake_case or kebab-case
# Detect and flag (don't auto-rename without user input)
```

### Phase 4 — Propose Structure
Design a clean layout based on what's in the folder:

```
<task_folder>/
├── README.md               ← index (generated)
├── data/
│   ├── raw/                ← original input files (never modified)
│   └── processed/          ← cleaned/transformed versions
├── analysis/
│   ├── reports/            ← .md/.pdf reports
│   └── charts/             ← .png/.svg visualizations
├── code/
│   ├── scripts/            ← .sh shell scripts
│   └── modules/            ← .py Python modules
├── docs/                   ← .md/.txt notes and documentation
├── outputs/                ← final deliverables
├── config/                 ← config files (.yml, .toml, .env)
└── archive/                ← superseded/temp files (never deleted)
```

**Adapt based on content:**
- Only create folders that have matching files (no empty folders)
- If majority of files are one type → simplify structure accordingly
- If there's a clear project name → prefix folder names

### Phase 5 — Present Proposal to User
Before executing anything:
```
write_file("reorganization_plan.md", ...)

Proposed moves:
  data_raw.csv           → data/raw/data_raw.csv
  data_clean.csv         → data/processed/data_clean.csv
  analysis_report.md     → analysis/reports/analysis_report.md
  chart_correlation.png  → analysis/charts/chart_correlation.png
  run_analysis.sh        → code/scripts/run_analysis.sh
  notes.txt              → docs/notes.txt
  tmp_output.csv         → archive/tmp_output.csv  [TEMP FILE]
  data_clean_copy.csv    → archive/data_clean_copy.csv  [DUPLICATE of data_clean.csv]

Issues found:
  - 2 duplicate file pairs (moved to archive)
  - 3 empty files (moved to archive)
  - 1 large file: model_weights.pkl (245MB) — kept in place, symlink from outputs/
```

### Phase 6 — Execute Reorganization
```python
import shutil, os
from pathlib import Path

def move_file(src, dst, dry_run=False):
    dst_path = Path(dst)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Handle name collision
    if dst_path.exists():
        stem, ext = dst_path.stem, dst_path.suffix
        counter = 1
        while dst_path.exists():
            dst_path = dst_path.parent / f"{stem}_{counter}{ext}"
            counter += 1
    
    if dry_run:
        print(f"  [DRY-RUN] {src} → {dst_path}")
    else:
        shutil.move(str(src), str(dst_path))
        print(f"  Moved: {src} → {dst_path}")

# Execute all planned moves
for src, dst in planned_moves:
    move_file(src, dst)
```

Then `list_files("")` to verify the result.

### Phase 7 — Generate README Index
`write_file("README.md", ...)`:

```markdown
# Task Workspace Index
**Last organized:** 2025-03-13  
**Total files:** 47  **Total size:** 124 MB

---

## 📁 Structure
```
<tree view of new structure>
```

## 🎯 Key Deliverables
| File | Description | Size | Modified |
|------|-------------|------|----------|
| `outputs/final_report.pdf` | Main analysis deliverable | 2.4 MB | 2025-03-12 |
| `data/processed/data_clean.csv` | Cleaned dataset (4,823 rows) | 890 KB | 2025-03-11 |
| `analysis/charts/correlation_heatmap.png` | Key visualization | 245 KB | 2025-03-11 |

## 📊 Workspace Summary
| Category | Files | Size |
|----------|-------|------|
| Data files | 8 | 45 MB |
| Reports & docs | 12 | 8 MB |
| Code & scripts | 6 | 120 KB |
| Charts | 15 | 70 MB |
| Archive | 6 | 1 MB |

## 🗃️ Archive Contents
Files moved to `archive/` (safe to review and delete):
- `tmp_output.csv` — temporary file (0 KB)
- `data_clean_copy.csv` — duplicate of `data/processed/data_clean.csv`
- `analysis_v1.md` — superseded by `analysis_v3.md`

## 📋 Reorganization Log
- Moved 41 files to organized structure
- Archived 6 temp/duplicate files
- Created 4 new subdirectories
- No files were deleted
```

### Phase 8 — Final Report
`write_file("organization_report.md", ...)` — brief summary:
- Before/after file counts per directory
- Issues resolved (duplicates found, large files flagged, empties archived)
- Files requiring user attention (very large files, unknown types, conflicts)

## Key rules
- **Never delete files** — only move. `archive/` folder holds everything that would be deleted.
- **Propose before executing** — always write `reorganization_plan.md` and confirm before moving.
- **Handle collisions** — if destination exists, add `_1`, `_2` suffix; never overwrite.
- **Preserve timestamps** — use `shutil.move` (preserves metadata), not copy+delete.
- **Don't create empty folders** — only create folders that have files going into them.
- **Symlinks** — if present, don't follow or move; note them separately.
- **Hidden files** (`.env`, `.gitignore`) — leave in place unless explicitly told to move them.

## Edge Cases to Handle
- File with no extension → classify by content (read first 512 bytes, detect magic bytes)
- Same filename in multiple subdirectories → keep both, add path context to README
- Git repository in workspace → do not reorganize `.git/`; respect `.gitignore`
- Very large folder (>500 files) → process in batches; produce summary by category, not file-by-file
- Binary files (pickle, npy, models) → categorize as 'data' or 'model', never read content
- Folder with only 1-2 files → skip reorganization, just generate README
- Circular symlinks → detect and skip gracefully
- Files locked by another process → catch `PermissionError`, skip and report
- Config files at root (`.env`, `pyproject.toml`) → note but leave in place

## Example invocations
- "Organize this task folder — it's a mess after all those runs"
- "Clean up my workspace and create a README index"
- "Find and archive the duplicate files in this folder"
- "Restructure all these output files into a proper layout"
- "What's in this folder? Create an index"
- "Standardize the file naming in this project"

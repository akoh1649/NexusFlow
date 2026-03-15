---
name: dependency-auditor
description: Full-spectrum dependency audit for Python and Node.js projects. Scans for CVE vulnerabilities (pip-audit, npm audit, OSV API fallback), identifies outdated packages, detects unused dependencies, checks license compliance, flags abandoned packages, analyzes transitive dependency chains, and generates a prioritized security and maintenance report. No external API required for core functionality.
---

# Dependency Auditor Skill

## When to use
Activate when the user wants any of the following:
- Security audit: "Are there any CVEs in my dependencies?"
- Outdated package check: "What needs updating?"
- License compliance: "Do any packages have problematic licenses?"
- Dependency cleanup: "What am I importing but not using?"
- Pre-deployment safety check
- Supply chain risk assessment
- "Audit my dependencies" (general)

Supports: Python (pip), Node.js (npm/yarn), and hybrid projects.

## Workflow

### Phase 1 — Discover Project Structure
1. `list_files("")` recursively to find:
   - Python: `requirements*.txt`, `pyproject.toml`, `setup.cfg`, `setup.py`, `Pipfile`, `Pipfile.lock`
   - Node.js: `package.json`, `package-lock.json`, `yarn.lock`
   - Docker: `Dockerfile` (extract base image + pip/npm install commands)
2. Identify whether it's Python, Node.js, or both.
3. Note: presence of lock files (more precise) vs just spec files.

### Phase 2 — Extract Declared Dependencies
```python
# Parse requirements.txt
def parse_requirements(path):
    pkgs = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#') or line.startswith('-'):
                continue
            # Handle: package==1.0, package>=1.0, package[extra], git+https://...
            import re
            m = re.match(r'^([A-Za-z0-9_\-\.]+)', line)
            if m:
                pkgs.append({'name': m.group(1).lower(), 'spec': line})
    return pkgs

# Parse pyproject.toml
import tomllib  # Python 3.11+; fallback: tomli
with open('pyproject.toml', 'rb') as f:
    data = tomllib.load(f)
deps = data.get('project', {}).get('dependencies', [])
deps += data.get('tool', {}).get('poetry', {}).get('dependencies', {})
```

### Phase 3 — Run Vulnerability Scanners

**Python — pip-audit (preferred):**
```bash
pip-audit -r requirements.txt --format=json --progress-spinner off 2>/dev/null
```

**Python — fallback (pip list + manual OSV lookup):**
```bash
pip list --format=json 2>/dev/null
# Then cross-reference with OSV (open-source, no API key):
# Download: https://osv-vulnerabilities.storage.googleapis.com/PyPI/all.zip
# Or query: https://api.osv.dev/v1/query (POST, no auth required)
```

```python
# OSV API query (no auth needed)
import urllib.request, json
def check_osv(package, version):
    payload = json.dumps({"version": version, "package": {"name": package, "ecosystem": "PyPI"}}).encode()
    req = urllib.request.Request("https://api.osv.dev/v1/query",
                                  data=payload, headers={"Content-Type": "application/json"})
    try:
        resp = urllib.request.urlopen(req, timeout=10)
        return json.loads(resp.read()).get("vulns", [])
    except: return []
```

**Node.js — npm audit:**
```bash
cd <project_dir> && npm audit --json 2>/dev/null
```
```bash
# yarn
yarn audit --json 2>/dev/null
```

### Phase 4 — Check for Outdated Versions

**Python:**
```bash
pip index versions <package> 2>/dev/null | head -3
# Or:
pip install --dry-run --upgrade <package> 2>&1 | grep "Collecting"
```
```bash
# Batch check (slower but thorough):
pip list --outdated --format=json 2>/dev/null
```

**Node.js:**
```bash
npm outdated --json 2>/dev/null
```

### Phase 5 — Detect Unused Dependencies
```python
import os, re, ast

# Collect all import statements from .py files
used_modules = set()
for root, dirs, files in os.walk('.'):
    dirs[:] = [d for d in dirs if d not in ('venv', '.venv', '__pycache__', 'node_modules', '.git')]
    for fname in files:
        if fname.endswith('.py'):
            try:
                src = open(os.path.join(root, fname)).read()
                tree = ast.parse(src)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            used_modules.add(alias.name.split('.')[0].lower())
                    elif isinstance(node, ast.ImportFrom):
                        if node.module:
                            used_modules.add(node.module.split('.')[0].lower())
            except: pass

# Map package names to import names (some differ: Pillow → PIL, scikit-learn → sklearn)
name_map = {'pillow': 'pil', 'scikit-learn': 'sklearn', 'opencv-python': 'cv2',
            'pyyaml': 'yaml', 'beautifulsoup4': 'bs4', 'python-dateutil': 'dateutil'}
            
declared_pkgs = [p['name'] for p in parse_requirements('requirements.txt')]
unused = []
for pkg in declared_pkgs:
    import_name = name_map.get(pkg, pkg.replace('-', '_'))
    if import_name not in used_modules:
        unused.append(pkg)
```

### Phase 6 — License Compliance Check
```python
# pip-licenses (if available)
# pip install pip-licenses
```
```bash
pip-licenses --format=json 2>/dev/null
```
```python
# Flag problematic licenses for commercial use
risky_licenses = ['GPL', 'LGPL', 'AGPL', 'SSPL', 'CDDL', 'MPL', 'EUPL']
# Categorize: 'permissive' (MIT, Apache, BSD), 'copyleft' (GPL family), 'proprietary'
```

### Phase 7 — Flag Abandoned Packages
```python
# Heuristics for "abandoned" (no pip-audit metadata needed):
# - Last release > 3 years ago
# - Explicitly deprecated on PyPI
# - Known successors (e.g., "use 'requests' instead of 'urllib2'")
known_deprecated = {
    'nose': 'Use pytest instead',
    'mock': 'Use unittest.mock (stdlib since Python 3.3)',
    'typing_extensions': 'May be reducible for Python 3.10+',
    'six': 'Python 2/3 compat layer — not needed for Python 3-only projects',
    'distutils': 'Removed in Python 3.12 — migrate to setuptools',
}
```

### Phase 8 — Build Prioritized Report
`write_file("dependency_audit.md", ...)`:

```markdown
# Dependency Audit Report
**Project:** <name>  **Generated:** <date>  **Scanner:** pip-audit / npm audit / OSV API

## Executive Summary
- 🔴 **2 Critical CVEs** requiring immediate patching
- 🟡 **4 packages outdated** by 2+ major versions  
- 🟢 **3 potentially unused** packages (safe to remove)
- ⚠️ **1 license concern** (AGPL in commercial project)

---

## 🔴 Critical Vulnerabilities

| Package | Installed | Fixed Version | CVE | CVSS | Description |
|---------|-----------|---------------|-----|------|-------------|
| cryptography | 3.4.7 | 41.0.3 | CVE-2023-49083 | 9.1 | Null pointer dereference in PKCS12 parsing |

**Remediation:** `pip install --upgrade cryptography==41.0.3`

---

## 🟡 High / Medium Vulnerabilities
...

## 📦 Outdated Packages (no known CVE)
| Package | Installed | Latest | Major Versions Behind | Notes |
|---------|-----------|--------|----------------------|-------|
| django | 3.2.18 | 5.0.2 | 2 | EOL in April 2024 |

## 🗑️ Potentially Unused Dependencies
| Package | Import Name | Confidence | Recommendation |
|---------|-------------|------------|----------------|
| boto3 | boto3 | High | Not imported in any .py file |

## ⚖️ License Concerns
| Package | License | Risk | Notes |
|---------|---------|------|-------|
| package-x | AGPL-3.0 | HIGH | Requires open-sourcing if used in commercial SaaS |

## 📋 Transitive Risk Summary
- 3 of your direct deps have transitive dependencies with vulnerabilities
- Highest risk chain: your_app → requests → urllib3 (CVE-2023-43804)

## ✅ Remediation Checklist
- [ ] `pip install --upgrade cryptography==41.0.3` (Critical CVE)
- [ ] `pip install --upgrade django==4.2.9` (Supported LTS)
- [ ] Consider removing: boto3, mock, six
- [ ] Review AGPL license for package-x with legal team

## Full Package Inventory
| Package | Version | License | Last Updated | Status |
...
```

## Key rules
- **Always show the fixed version** alongside the vulnerable version.
- **CVSS score takes priority** — sort Critical first, then High, Medium, Low.
- **Don't suggest removing** a package without confirming it's not imported anywhere.
- **OSV API fallback** — if pip-audit unavailable AND network blocked, note that and use manual version cross-reference from pip list.
- **Lock files take precedence** over spec files for exact version information.
- **Transitive deps** — mention high-risk transitive dependencies even if not directly in requirements.

## Edge Cases to Handle
- No lock file present → note versions may differ from spec; recommend `pip freeze`
- Private packages or git+https:// dependencies → skip CVE check, note in report
- Monorepo with multiple requirements files → audit each, produce combined report
- `pip-audit` not installed → try OSV API directly; if network blocked, use `pip list --outdated` only
- Package name normalization (PyPI canonical form vs import name) → handle underscore/dash equivalence
- Virtual env not activated → warn user that installed versions may differ
- Docker base images → extract FROM line and note it separately as additional attack surface

## Example invocations
- "Audit my requirements.txt for security issues"
- "Check if any of my npm packages have CVEs"
- "Find outdated and unused dependencies in this project"
- "Is this project safe to deploy? Check all dependencies"
- "Do any of my packages have GPL licenses that could be a problem?"
- "Give me a full SBOM and security report"

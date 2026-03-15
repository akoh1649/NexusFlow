"""
ExtractFileContent — robust file content extraction for NexusFlow.

Supports: PDF, Word (docx), Excel/CSV, JSON, Markdown, plain text,
          images (path + metadata note), and source/config files.

Key design:
- Accepts ABSOLUTE paths or paths relative to WorkDatabase/
- Returns a structured dict with rich metadata + content
- Type-aware extraction: CSV/Excel includes statistics, PDF includes page count
- Images return a path note (for vision tools) instead of binary garbage
- `extract_text()` preserved as backward-compat shim
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import core.logger as logger

_WORK_DB_ROOT = Path("./WorkDatabase").resolve()

_TEXT_EXTENSIONS = {
    ".txt", ".md", ".rst", ".log",
    ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".c", ".cpp", ".h", ".cs",
    ".go", ".rb", ".php", ".swift", ".kt", ".rs", ".r", ".sql",
    ".sh", ".bat", ".ps1",
    ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".env",
    ".html", ".htm", ".css", ".xml", ".svg",
    ".csv",
}

_IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".ico", ".tiff", ".tif",
}

_BINARY_EXTENSIONS = {
    ".mp4", ".avi", ".mov", ".mkv", ".mp3", ".wav", ".ogg",
    ".zip", ".tar", ".gz", ".7z", ".rar",
    ".exe", ".dll", ".so", ".dylib",
}


def _resolve_path(path) -> Path:
    p = Path(path)
    if p.is_absolute():
        return p
    return (_WORK_DB_ROOT / p).resolve()


def _extract_pdf(path: Path, max_chars: int):
    meta = {"page_count": 0}
    try:
        import fitz
        parts = []
        with fitz.open(str(path)) as doc:
            meta["page_count"] = len(doc)
            for page in doc:
                t = page.get_text()
                if t:
                    parts.append(t)
        full = "\n".join(parts).strip()
        return (full[:max_chars] if full else "[PDF contains no extractable text]"), meta
    except ImportError:
        return "[PyMuPDF not installed]", meta
    except Exception as e:
        return f"[PDF error: {e}]", meta


def _extract_docx(path: Path, max_chars: int):
    meta = {"paragraph_count": 0, "table_count": 0, "headings": []}
    try:
        import docx
        doc = docx.Document(str(path))
        headings = [p.text for p in doc.paragraphs
                    if p.style.name.startswith("Heading") and p.text.strip()]
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
                if row_text:
                    parts.append(row_text)
        meta["paragraph_count"] = len(parts)
        meta["table_count"] = len(doc.tables)
        meta["headings"] = headings[:10]
        return "\n".join(parts)[:max_chars], meta
    except ImportError:
        return "[python-docx not installed]", meta
    except Exception as e:
        return f"[DOCX error: {e}]", meta


def _extract_excel(path: Path, max_chars: int):
    meta = {"sheets": [], "total_rows": 0}
    try:
        import pandas as pd
        xl = pd.ExcelFile(str(path))
        parts = []
        for sheet in xl.sheet_names:
            df = xl.parse(sheet)
            rows, cols = df.shape
            meta["total_rows"] += rows
            sheet_info = {
                "name": sheet, "rows": rows, "cols": cols,
                "columns": list(df.columns.astype(str)),
            }
            parts.append(f"=== Sheet: {sheet} ===")
            parts.append(f"Shape: {rows} rows x {cols} columns")
            parts.append(f"Columns: {', '.join(str(c) for c in df.columns)}")
            num_cols = df.select_dtypes(include=["number"]).columns.tolist()
            if num_cols:
                stats = df[num_cols].describe().round(2)
                parts.append("Numeric statistics:")
                parts.append(stats.to_string())
                sheet_info["numeric_columns"] = num_cols
            preview = min(10, rows)
            parts.append(f"\nFirst {preview} rows:")
            parts.append(df.head(preview).to_string(index=False))
            if rows > preview:
                parts.append(f"... [{rows - preview} more rows]")
            parts.append("")
            meta["sheets"].append(sheet_info)
        return "\n".join(parts)[:max_chars], meta
    except ImportError:
        return "[pandas not installed]", meta
    except Exception as e:
        return f"[Excel error: {e}]", meta


def _extract_csv(path: Path, max_chars: int):
    meta = {"rows": 0, "cols": 0, "columns": []}
    try:
        import pandas as pd
        try:
            df = pd.read_csv(str(path), encoding="utf-8")
        except UnicodeDecodeError:
            df = pd.read_csv(str(path), encoding="gbk", errors="replace")
        rows, cols = df.shape
        meta["rows"] = rows
        meta["cols"] = cols
        meta["columns"] = list(df.columns.astype(str))
        parts = [
            f"Shape: {rows} rows x {cols} columns",
            f"Columns: {', '.join(str(c) for c in df.columns)}",
            f"Column types: {', '.join(f'{c}({df[c].dtype})' for c in df.columns)}",
        ]
        num_cols = df.select_dtypes(include=["number"]).columns.tolist()
        if num_cols:
            meta["numeric_columns"] = num_cols
            stats = df[num_cols].describe().round(4)
            parts.append("\nNumeric statistics:")
            parts.append(stats.to_string())
        nulls = df.isnull().sum()
        has_nulls = nulls[nulls > 0]
        if not has_nulls.empty:
            parts.append(f"\nMissing values: {', '.join(f'{c}:{v}' for c,v in has_nulls.items())}")
        preview = min(10, rows)
        parts.append(f"\nFirst {preview} rows:")
        parts.append(df.head(preview).to_string(index=False))
        if rows > preview:
            parts.append(f"... [{rows - preview} more rows]")
        return "\n".join(parts)[:max_chars], meta
    except ImportError:
        raw, _ = _extract_plain_text(path, max_chars)
        return raw, meta
    except Exception as e:
        return f"[CSV error: {e}]", meta


def _extract_json(path: Path, max_chars: int):
    meta = {}
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
        try:
            obj = json.loads(raw)
            if isinstance(obj, list):
                meta["type"] = "array"
                meta["length"] = len(obj)
            elif isinstance(obj, dict):
                meta["type"] = "object"
                meta["keys"] = list(obj.keys())[:20]
            pretty = json.dumps(obj, ensure_ascii=False, indent=2)
            if len(pretty) > max_chars:
                return pretty[:max_chars] + "\n... [truncated]", meta
            return pretty, meta
        except json.JSONDecodeError:
            return raw[:max_chars], meta
    except Exception as e:
        return f"[JSON error: {e}]", meta


def _extract_plain_text(path: Path, max_chars: int):
    meta = {}
    try:
        for enc in ("utf-8", "gbk", "latin-1"):
            try:
                content = path.read_text(encoding=enc, errors="strict")
                meta["encoding"] = enc
                break
            except (UnicodeDecodeError, LookupError):
                continue
        else:
            content = path.read_text(encoding="utf-8", errors="replace")
            meta["encoding"] = "utf-8 (lossy)"
        meta["line_count"] = content.count("\n") + 1
        if len(content) > max_chars:
            return content[:max_chars] + f"\n... [truncated, {len(content)} chars total]", meta
        return content, meta
    except Exception as e:
        return f"[Text read error: {e}]", meta


# ── Main public API ──────────────────────────────────────────────────────────

def extract_file_content(path, max_chars: int = 10000) -> dict:
    """
    Extract content from any file.
    Returns dict: path, name, ext, size_bytes, content, truncated, error, metadata
    """
    resolved = _resolve_path(path)
    result = {
        "path":       str(resolved),
        "name":       resolved.name,
        "ext":        resolved.suffix.lower(),
        "size_bytes": 0,
        "content":    "",
        "truncated":  False,
        "error":      None,
        "metadata":   {},
    }

    if not resolved.exists():
        result["error"] = f"File not found: {resolved}"
        logger.warning(f"[ExtractFileContent] {result['error']}")
        return result

    if not resolved.is_file():
        result["error"] = f"Not a file: {resolved}"
        return result

    result["size_bytes"] = resolved.stat().st_size
    ext = result["ext"]

    if ext in _IMAGE_EXTENSIONS:
        result["content"] = (
            f"[Image file: {resolved.name}  ({result['size_bytes'] / 1024:.1f} KB)]\n"
            f"Absolute path: {resolved}\n"
            f"To analyse this image, use the analyze_local_image tool with this path."
        )
        result["metadata"] = {"type": "image", "format": ext.lstrip(".")}
        return result

    if ext in _BINARY_EXTENSIONS:
        result["content"] = (
            f"[Binary file: {resolved.name} ({result['size_bytes']} bytes) — no text content]"
        )
        return result

    raw = ""
    meta = {}
    try:
        if ext == ".pdf":
            raw, meta = _extract_pdf(resolved, max_chars)
        elif ext in (".docx", ".doc"):
            raw, meta = _extract_docx(resolved, max_chars)
        elif ext in (".xlsx", ".xls", ".xlsm"):
            raw, meta = _extract_excel(resolved, max_chars)
        elif ext == ".csv":
            raw, meta = _extract_csv(resolved, max_chars)
        elif ext == ".json":
            raw, meta = _extract_json(resolved, max_chars)
        elif ext in _TEXT_EXTENSIONS or result["size_bytes"] < 512_000:
            raw, meta = _extract_plain_text(resolved, max_chars)
        else:
            raw = f"[Cannot read: {resolved.name} ({result['size_bytes']} bytes)]"
    except Exception as e:
        raw = f"[Exception: {e}]"
        result["error"] = str(e)

    raw = re.sub(r"[ \t]{3,}", "  ", raw)
    raw = re.sub(r"\n{3,}", "\n\n", raw).strip()
    result["content"]  = raw
    result["metadata"] = meta
    result["truncated"] = len(raw) >= max_chars
    return result


def smart_file_summary(path, max_chars: int = 10000) -> str:
    """
    Build a rich, human-readable block describing a file for agent prompt injection.
    Includes type-specific metadata lines (page count, column names, statistics).
    """
    info = extract_file_content(path, max_chars=max_chars)
    name = info["name"]
    size_kb = info["size_bytes"] / 1024
    ext = info["ext"]
    meta = info["metadata"]

    lines = [f"╔═ {name}  ({size_kb:.1f} KB)"]

    if ext == ".pdf" and meta.get("page_count"):
        lines.append(f"║  Type: PDF  |  Pages: {meta['page_count']}")
    elif ext in (".xlsx", ".xls", ".xlsm") and meta.get("sheets"):
        sheet_info = "  ".join(
            f"{s['name']} ({s['rows']}x{s['cols']})" for s in meta["sheets"]
        )
        lines.append(f"║  Type: Excel  |  Sheets: {sheet_info}")
    elif ext == ".csv" and meta.get("columns"):
        lines.append(f"║  Type: CSV  |  {meta.get('rows','?')} rows x {meta.get('cols','?')} columns")
        lines.append(f"║  Columns: {', '.join(str(c) for c in meta['columns'])}")
    elif ext in (".docx", ".doc"):
        lines.append(f"║  Type: Word document")
        if meta.get("headings"):
            lines.append(f"║  Sections: {' > '.join(meta['headings'][:5])}")
    elif ext in _IMAGE_EXTENSIONS or meta.get("type") == "image":
        lines.append(f"║  Type: Image ({ext.lstrip('.')})  |  Use analyze_local_image(path) to analyse")
    elif ext == ".json" and meta.get("type"):
        if meta["type"] == "array":
            lines.append(f"║  Type: JSON array  |  {meta.get('length','?')} items")
        else:
            keys = meta.get("keys", [])
            lines.append(f"║  Type: JSON object  |  Keys: {', '.join(str(k) for k in keys[:8])}")
    elif meta.get("line_count"):
        lines.append(f"║  Type: {ext.lstrip('.') or 'text'} file  |  {meta['line_count']} lines")

    if info.get("error"):
        lines.append(f"║  WARNING: {info['error']}")

    lines.append("╠═ Content:")
    if info["content"]:
        for line in info["content"].splitlines():
            lines.append("║  " + line)
    else:
        lines.append("║  [No extractable content]")

    if info["truncated"]:
        lines.append("║  ... [truncated — call read_uploaded_file() for full content]")

    lines.append("╚═")
    return "\n".join(lines)


def get_uploads_summary(filenames=None, max_chars_per_file: int = 6000) -> str:
    """Build formatted content blocks for upload filenames. filenames=None = all uploads."""
    uploads_dir = _WORK_DB_ROOT / "uploads"
    if not uploads_dir.exists():
        return ""

    if filenames:
        paths = [uploads_dir / fn for fn in filenames if (uploads_dir / fn).is_file()]
    else:
        paths = sorted(
            [p for p in uploads_dir.iterdir() if p.is_file()],
            key=lambda p: p.stat().st_mtime, reverse=True,
        )

    if not paths:
        return ""

    return "\n\n".join(smart_file_summary(p, max_chars=max_chars_per_file) for p in paths)


def list_uploads_metadata() -> list:
    """Return a list of metadata dicts for each uploaded file."""
    uploads_dir = _WORK_DB_ROOT / "uploads"
    if not uploads_dir.exists():
        return []
    result = []
    for p in sorted(uploads_dir.iterdir(), key=lambda x: -x.stat().st_mtime if x.is_file() else 0):
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        entry = {
            "name":    p.name,
            "ext":     ext,
            "size_kb": round(p.stat().st_size / 1024, 1),
            "path":    str(p.resolve()),
        }
        if ext == ".pdf":
            entry["type"] = "PDF document"
        elif ext in (".xlsx", ".xls", ".xlsm"):
            entry["type"] = "Excel spreadsheet"
        elif ext == ".csv":
            entry["type"] = "CSV data file"
        elif ext in (".docx", ".doc"):
            entry["type"] = "Word document"
        elif ext in _IMAGE_EXTENSIONS:
            entry["type"] = "Image"
        elif ext in _TEXT_EXTENSIONS:
            entry["type"] = "Text/code file"
        else:
            entry["type"] = "Binary file"
        result.append(entry)
    return result


# ── Backward-compat shim ─────────────────────────────────────────────────────

def extract_text(file_path: str):
    """Legacy function — accepts path relative to WorkDatabase/, returns str or None."""
    result = extract_file_content(file_path)
    if result["error"] or not result["content"]:
        logger.warning(f"[extract_text] failed for '{file_path}': {result.get('error')}")
        return None
    return result["content"]

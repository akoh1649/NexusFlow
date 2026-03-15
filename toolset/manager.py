"""
ToolsetManager — Persistent tool registry with semantic similarity search.

Architecture:
  WorkDatabase/
    memory/
      toolset/
        _registry.json          ← tool metadata index
        _embeddings.json        ← word-frequency vectors for similarity search
        search/                 ← tool scripts by category
        analysis/
        report/
        ...

Key features:
  • Search tools by semantic similarity (pure Python cosine, no external deps)
  • Auto-categorises tools by domain
  • Tracks quality scores and usage statistics
  • Versioned tool updates with change log
  • SQLite backend for fast indexed lookup
"""

import json
import math
import re
import sqlite3
import time
import hashlib
from collections import Counter
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import logging

logger = logging.getLogger(__name__)

# ── Paths ──────────────────────────────────────────────────────────────────────
_ROOT        = Path(__file__).resolve().parent.parent
_WORK_DB     = _ROOT / "WorkDatabase"
_MEMORY_DIR  = _WORK_DB / "memory"
_TOOLSET_DIR = _MEMORY_DIR / "toolset"
_DB_PATH     = _TOOLSET_DIR / "_registry.db"
_EMB_PATH    = _TOOLSET_DIR / "_embeddings.json"

# Similarity thresholds
REUSE_THRESHOLD   = 0.85   # directly reuse existing tool
MODIFY_THRESHOLD  = 0.60   # modify existing tool
NEW_THRESHOLD     = 0.60   # below this: write from scratch

# ── Data structures ────────────────────────────────────────────────────────────
@dataclass
class ToolRecord:
    id: str
    name: str
    description: str
    category: str
    language: str               # python | typescript | bash
    file_path: str              # relative to _TOOLSET_DIR
    created_at: float
    updated_at: float
    use_count: int = 0
    quality_score: float = 0.5  # 0.0 – 1.0
    success_count: int = 0
    failure_count: int = 0
    version: int = 1
    tags: List[str] = field(default_factory=list)
    dependencies: List[str] = field(default_factory=list)
    change_log: List[str] = field(default_factory=list)


@dataclass
class ToolMatch:
    tool: ToolRecord
    similarity: float           # 0.0 – 1.0
    recommendation: str         # "reuse" | "modify" | "new"
    reason: str


# ── Vector utilities (pure Python, no external deps) ──────────────────────────
_STOPWORDS = {
    "a","an","the","is","are","was","were","be","been","being",
    "have","has","had","do","does","did","will","would","could","should",
    "may","might","shall","must","can","need","dare","ought","used",
    "i","me","my","myself","we","our","ours","ourselves","you","your",
    "yours","yourself","he","him","his","she","her","hers","it","its",
    "itself","they","them","their","theirs","themselves",
    "what","which","who","whom","this","that","these","those","am",
    "for","in","on","at","by","with","about","against","between",
    "into","through","during","before","after","above","below","to",
    "from","up","down","out","off","over","under","again","further",
    "then","once","here","there","when","where","why","how","all",
    "both","each","few","more","most","other","some","such","no",
    "nor","not","only","own","same","so","than","too","very","just",
    "because","as","until","while","of","and","but","or","nor",
    "if","else","return","import","from","class","def","pass",
    "true","false","none","self","cls",
}


def _tokenise(text: str) -> List[str]:
    """Lowercase word tokens, strip punctuation, remove stopwords."""
    text = text.lower()
    words = re.findall(r"[a-z][a-z0-9_]*", text)
    return [w for w in words if w not in _STOPWORDS and len(w) > 1]


def _build_vector(text: str) -> Dict[str, float]:
    """Build a TF-IDF-like term frequency vector from text."""
    tokens = _tokenise(text)
    if not tokens:
        return {}
    counts = Counter(tokens)
    total  = sum(counts.values())
    return {tok: cnt / total for tok, cnt in counts.items()}


def _cosine(v1: Dict[str, float], v2: Dict[str, float]) -> float:
    """Cosine similarity between two sparse vectors."""
    if not v1 or not v2:
        return 0.0
    common = set(v1) & set(v2)
    if not common:
        return 0.0
    dot    = sum(v1[k] * v2[k] for k in common)
    norm1  = math.sqrt(sum(x*x for x in v1.values()))
    norm2  = math.sqrt(sum(x*x for x in v2.values()))
    if norm1 == 0 or norm2 == 0:
        return 0.0
    return dot / (norm1 * norm2)


def _tool_id(name: str, created_at: float) -> str:
    raw = f"{name}_{created_at}"
    return hashlib.sha256(raw.encode()).hexdigest()[:12]


# ── ToolsetManager ─────────────────────────────────────────────────────────────
class ToolsetManager:
    """
    Manages a persistent library of reusable tool scripts.

    Usage (in worker agent before writing code):
        mgr     = get_toolset_manager()
        matches = mgr.search_tools("read and parse CSV file into pandas dataframe")
        if matches and matches[0].recommendation == "reuse":
            code = mgr.load_tool_code(matches[0].tool.id)
        else:
            # generate new code, then save it
            mgr.save_tool("csv_reader", description, code, tags=["csv","pandas"])
    """

    def __init__(self):
        _TOOLSET_DIR.mkdir(parents=True, exist_ok=True)
        self._db = self._init_db()
        self._embeddings: Dict[str, Dict[str, float]] = self._load_embeddings()

    # ── Database ──────────────────────────────────────────────────────────────
    def _init_db(self) -> sqlite3.Connection:
        db = sqlite3.connect(str(_DB_PATH), check_same_thread=False)
        db.row_factory = sqlite3.Row
        db.execute("""
            CREATE TABLE IF NOT EXISTS tools (
                id            TEXT PRIMARY KEY,
                name          TEXT NOT NULL,
                description   TEXT NOT NULL,
                category      TEXT NOT NULL DEFAULT 'general',
                language      TEXT NOT NULL DEFAULT 'python',
                file_path     TEXT NOT NULL,
                created_at    REAL NOT NULL,
                updated_at    REAL NOT NULL,
                use_count     INTEGER NOT NULL DEFAULT 0,
                quality_score REAL    NOT NULL DEFAULT 0.5,
                success_count INTEGER NOT NULL DEFAULT 0,
                failure_count INTEGER NOT NULL DEFAULT 0,
                version       INTEGER NOT NULL DEFAULT 1,
                tags          TEXT NOT NULL DEFAULT '[]',
                dependencies  TEXT NOT NULL DEFAULT '[]',
                change_log    TEXT NOT NULL DEFAULT '[]'
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_category ON tools(category)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_quality  ON tools(quality_score DESC)")
        db.commit()
        return db

    def _load_embeddings(self) -> Dict[str, Dict[str, float]]:
        if _EMB_PATH.exists():
            try:
                return json.loads(_EMB_PATH.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}

    def _save_embeddings(self):
        _EMB_PATH.write_text(
            json.dumps(self._embeddings, ensure_ascii=False),
            encoding="utf-8"
        )

    # ── CRUD ──────────────────────────────────────────────────────────────────
    def save_tool(
        self,
        name: str,
        description: str,
        code: str,
        language: str = "python",
        tags: Optional[List[str]] = None,
        dependencies: Optional[List[str]] = None,
        category: Optional[str] = None,
    ) -> ToolRecord:
        """
        Save a new tool to the registry and write its code to disk.

        Returns the created ToolRecord. If a tool with same name exists,
        creates a new version.
        """
        now      = time.time()
        tool_id  = _tool_id(name, now)
        cat      = category or self._infer_category(name, description, tags or [])
        cat_dir  = _TOOLSET_DIR / cat
        cat_dir.mkdir(parents=True, exist_ok=True)

        # Determine file extension
        ext_map = {"python": ".py", "typescript": ".ts", "bash": ".sh"}
        ext     = ext_map.get(language, ".py")
        fname   = f"{name}_{tool_id[:6]}{ext}"
        fpath   = cat_dir / fname
        fpath.write_text(code, encoding="utf-8")

        record = ToolRecord(
            id=tool_id, name=name, description=description,
            category=cat, language=language,
            file_path=str(fpath.relative_to(_TOOLSET_DIR)),
            created_at=now, updated_at=now,
            tags=tags or [], dependencies=dependencies or [],
            change_log=[f"v1 created at {time.strftime('%Y-%m-%d %H:%M')}"],
        )
        self._db_insert(record)

        # Update embedding index
        combined = f"{name} {description} {' '.join(tags or [])}"
        self._embeddings[tool_id] = _build_vector(combined)
        self._save_embeddings()

        logger.info(f"[ToolsetManager] Saved tool '{name}' (id={tool_id[:8]}, cat={cat})")
        return record

    def update_tool(self, tool_id: str, new_code: str, change_note: str = "") -> bool:
        """Update the code of an existing tool, incrementing version."""
        row = self._db_get(tool_id)
        if not row:
            return False

        fpath = _TOOLSET_DIR / row["file_path"]
        fpath.write_text(new_code, encoding="utf-8")

        now      = time.time()
        version  = row["version"] + 1
        log_list = json.loads(row["change_log"])
        note     = change_note or f"v{version} updated at {time.strftime('%Y-%m-%d %H:%M')}"
        log_list.append(note)

        self._db.execute(
            "UPDATE tools SET updated_at=?, version=?, change_log=? WHERE id=?",
            (now, version, json.dumps(log_list), tool_id)
        )
        self._db.commit()
        logger.info(f"[ToolsetManager] Updated tool id={tool_id[:8]} → v{version}")
        return True

    def get_tool(self, tool_id: str) -> Optional[ToolRecord]:
        row = self._db_get(tool_id)
        return self._row_to_record(row) if row else None

    def load_tool_code(self, tool_id: str) -> Optional[str]:
        """Return the source code of a tool, or None if not found."""
        row = self._db_get(tool_id)
        if not row:
            return None
        fpath = _TOOLSET_DIR / row["file_path"]
        if not fpath.exists():
            return None
        try:
            code = fpath.read_text(encoding="utf-8")
            # Record usage
            self._db.execute(
                "UPDATE tools SET use_count = use_count + 1, updated_at=? WHERE id=?",
                (time.time(), tool_id)
            )
            self._db.commit()
            return code
        except Exception:
            return None

    def record_result(self, tool_id: str, success: bool, execution_time_s: float = 0.0):
        """Update quality score based on execution outcome."""
        row = self._db_get(tool_id)
        if not row:
            return
        sc = row["success_count"] + (1 if success else 0)
        fc = row["failure_count"] + (0 if success else 1)
        total = sc + fc
        # Weighted quality: 70% success rate + 30% stability bonus
        success_rate = sc / total if total > 0 else 0.5
        stability    = min(1.0, total / 20)   # grows with more data
        quality      = 0.7 * success_rate + 0.3 * stability
        self._db.execute(
            "UPDATE tools SET success_count=?, failure_count=?, quality_score=? WHERE id=?",
            (sc, fc, round(quality, 3), tool_id)
        )
        self._db.commit()

    # ── Search ────────────────────────────────────────────────────────────────
    def search_tools(
        self,
        query: str,
        top_k: int = 5,
        min_similarity: float = 0.25,
        category: Optional[str] = None,
    ) -> List[ToolMatch]:
        """
        Find the most similar tools for the given task description.

        Returns a ranked list of ToolMatch objects with recommendation labels:
          • "reuse"   (similarity ≥ 0.85) — use the existing tool directly
          • "modify"  (similarity ≥ 0.60) — adapt the existing tool
          • "new"     (similarity <  0.60) — write a new tool from scratch
        """
        if not self._embeddings:
            return []

        query_vec = _build_vector(query)
        if not query_vec:
            return []

        # Optionally filter by category
        if category:
            ids_in_cat = {
                row["id"] for row in
                self._db.execute("SELECT id FROM tools WHERE category=?", (category,))
            }
        else:
            ids_in_cat = None

        scores: List[Tuple[str, float]] = []
        for tool_id, tool_vec in self._embeddings.items():
            if ids_in_cat is not None and tool_id not in ids_in_cat:
                continue
            sim = _cosine(query_vec, tool_vec)
            if sim >= min_similarity:
                scores.append((tool_id, sim))

        scores.sort(key=lambda x: x[1], reverse=True)
        scores = scores[:top_k]

        matches: List[ToolMatch] = []
        for tool_id, sim in scores:
            row = self._db_get(tool_id)
            if not row:
                continue
            record = self._row_to_record(row)

            if sim >= REUSE_THRESHOLD:
                rec    = "reuse"
                reason = f"High similarity ({sim:.2f}). Reuse directly — quality score: {record.quality_score:.2f}"
            elif sim >= MODIFY_THRESHOLD:
                rec    = "modify"
                reason = f"Moderate similarity ({sim:.2f}). Adapt this tool for your task."
            else:
                rec    = "new"
                reason = f"Low similarity ({sim:.2f}). Existing tools are too different; write a new one."

            matches.append(ToolMatch(tool=record, similarity=round(sim, 3),
                                     recommendation=rec, reason=reason))

        return matches

    def list_tools(self, category: Optional[str] = None, min_quality: float = 0.0) -> List[ToolRecord]:
        """List tools, optionally filtered by category and minimum quality score."""
        if category:
            rows = self._db.execute(
                "SELECT * FROM tools WHERE category=? AND quality_score >= ? ORDER BY quality_score DESC",
                (category, min_quality)
            ).fetchall()
        else:
            rows = self._db.execute(
                "SELECT * FROM tools WHERE quality_score >= ? ORDER BY quality_score DESC",
                (min_quality,)
            ).fetchall()
        return [self._row_to_record(r) for r in rows]

    def get_stats(self) -> Dict:
        """Return registry statistics."""
        row = self._db.execute(
            "SELECT COUNT(*) as total, AVG(quality_score) as avg_q, "
            "SUM(use_count) as total_uses FROM tools"
        ).fetchone()
        categories = self._db.execute(
            "SELECT category, COUNT(*) as n FROM tools GROUP BY category"
        ).fetchall()
        return {
            "total_tools": row["total"],
            "avg_quality": round(row["avg_q"] or 0.0, 3),
            "total_uses":  row["total_uses"] or 0,
            "categories":  {r["category"]: r["n"] for r in categories},
        }

    def format_search_results(self, matches: List[ToolMatch]) -> str:
        """Format search results as a readable string for injection into agent prompts."""
        if not matches:
            return "🔍 Toolset search: No similar tools found. Please write new code."

        lines = ["🔍 TOOLSET SEARCH RESULTS (search before writing code):", ""]
        for i, m in enumerate(matches, 1):
            icon = {"reuse": "♻️", "modify": "🔧", "new": "📝"}.get(m.recommendation, "📎")
            lines += [
                f"{icon} Match #{i}: {m.tool.name} (similarity: {m.similarity:.0%})",
                f"   Recommendation: {m.recommendation.upper()} — {m.reason}",
                f"   Description: {m.tool.description}",
                f"   Category: {m.tool.category} | Language: {m.tool.language}",
                f"   Quality: {m.tool.quality_score:.2f} | Used: {m.tool.use_count}x | Tags: {', '.join(m.tool.tags)}",
                f"   Tool ID: {m.tool.id}",
                "",
            ]

        top = matches[0]
        if top.recommendation == "reuse":
            lines.append(f"✅ ACTION: Load and use tool '{top.tool.name}' (id={top.tool.id})")
            lines.append("   Call: load_tool_code(tool_id) to get the source code")
        elif top.recommendation == "modify":
            lines.append(f"🔧 ACTION: Adapt tool '{top.tool.name}' (id={top.tool.id}) for this task")
            lines.append("   Call: load_tool_code(tool_id) to get source, then modify and save_tool()")
        else:
            lines.append("📝 ACTION: No suitable existing tool. Write new code from scratch.")
            lines.append("   After writing, call: save_tool() to add it to the toolset")

        return "\n".join(lines)

    # ── Private helpers ────────────────────────────────────────────────────────
    def _infer_category(self, name: str, description: str, tags: List[str]) -> str:
        """Infer the tool category from its name, description, and tags."""
        text = f"{name} {description} {' '.join(tags)}".lower()
        category_keywords = {
            "search":   ["search", "query", "find", "lookup", "fetch", "web", "api"],
            "analysis": ["analyz", "statistic", "chart", "plot", "visual", "metric", "pandas"],
            "file":     ["file", "read", "write", "csv", "excel", "pdf", "docx", "json", "path"],
            "report":   ["report", "document", "markdown", "summary", "generate", "template"],
            "code":     ["code", "script", "execute", "run", "compile", "debug", "test"],
            "data":     ["data", "database", "sql", "sqlite", "transform", "clean", "process"],
            "network":  ["http", "request", "url", "scrape", "download", "api", "endpoint"],
            "util":     ["util", "helper", "format", "parse", "convert", "validate"],
        }
        best_cat, best_score = "general", 0
        for cat, keywords in category_keywords.items():
            score = sum(1 for kw in keywords if kw in text)
            if score > best_score:
                best_score, best_cat = score, cat
        return best_cat

    def _db_insert(self, r: ToolRecord):
        self._db.execute(
            """INSERT OR REPLACE INTO tools
               (id,name,description,category,language,file_path,
                created_at,updated_at,use_count,quality_score,
                success_count,failure_count,version,tags,dependencies,change_log)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (r.id, r.name, r.description, r.category, r.language, r.file_path,
             r.created_at, r.updated_at, r.use_count, r.quality_score,
             r.success_count, r.failure_count, r.version,
             json.dumps(r.tags), json.dumps(r.dependencies), json.dumps(r.change_log))
        )
        self._db.commit()

    def _db_get(self, tool_id: str) -> Optional[sqlite3.Row]:
        return self._db.execute(
            "SELECT * FROM tools WHERE id=?", (tool_id,)
        ).fetchone()

    def _row_to_record(self, row: sqlite3.Row) -> ToolRecord:
        return ToolRecord(
            id=row["id"], name=row["name"], description=row["description"],
            category=row["category"], language=row["language"],
            file_path=row["file_path"], created_at=row["created_at"],
            updated_at=row["updated_at"], use_count=row["use_count"],
            quality_score=row["quality_score"], success_count=row["success_count"],
            failure_count=row["failure_count"], version=row["version"],
            tags=json.loads(row["tags"]), dependencies=json.loads(row["dependencies"]),
            change_log=json.loads(row["change_log"]),
        )


# ── Singleton ──────────────────────────────────────────────────────────────────
_manager: Optional[ToolsetManager] = None
_manager_init_failed: bool = False

def get_toolset_manager() -> ToolsetManager:
    global _manager, _manager_init_failed
    if _manager_init_failed:
        raise RuntimeError("ToolsetManager init previously failed — search unavailable")
    if _manager is None:
        try:
            _manager = ToolsetManager()
        except Exception as e:
            _manager_init_failed = True
            import core.logger as _log
            _log.warning(f"[Toolset] Manager init failed: {e}")
            raise
    return _manager


# ── Tool functions (callable by agents) ───────────────────────────────────────

def search_toolset(task_description: str) -> str:
    """
    Search the tool memory for existing reusable code that matches the given task.

    ALWAYS call this BEFORE writing new code. Returns ranked matches with recommendations.

    Parameters:
        task_description: Natural language description of what the code should do.
                         Example: "parse a CSV file and calculate column statistics"
    Returns:
        Formatted string with search results and recommendations (reuse/modify/write new)
    """
    import concurrent.futures
    import threading

    def _do_search():
        mgr     = get_toolset_manager()
        matches = mgr.search_tools(task_description, top_k=3)
        return mgr.format_search_results(matches)

    # Run with a 12-second hard timeout so a slow/locked SQLite on first init
    # never stalls the entire Worker LLM call indefinitely.
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
            future = ex.submit(_do_search)
            try:
                return future.result(timeout=12)
            except concurrent.futures.TimeoutError:
                return (
                    "Toolset search timed out (12s). "
                    "Proceed with writing new code — save it afterwards with save_to_toolset()."
                )
    except Exception as e:
        return f"Toolset search failed: {e}. Proceed with writing new code."


def save_to_toolset(
    name: str,
    description: str,
    code: str,
    language: str = "python",
    tags: str = "",
    dependencies: str = "",
) -> str:
    """
    Save newly written code to the tool memory for future reuse.

    Call this AFTER successfully writing and testing new code.

    Parameters:
        name:         Short camelCase or snake_case tool name, e.g. "csv_column_stats"
        description:  What this tool does and when to use it (1-2 sentences)
        code:         The complete source code
        language:     "python" | "typescript" | "bash"  (default: "python")
        tags:         Comma-separated tags, e.g. "csv,pandas,statistics"
        dependencies: Comma-separated Python packages, e.g. "pandas,numpy"
    Returns:
        Confirmation message with tool ID
    """
    try:
        mgr    = get_toolset_manager()
        tag_list  = [t.strip() for t in tags.split(",") if t.strip()]
        dep_list  = [d.strip() for d in dependencies.split(",") if d.strip()]
        record = mgr.save_tool(name, description, code, language, tag_list, dep_list)
        return (
            f"✅ Tool saved to memory successfully!\n"
            f"   Name: {record.name}\n"
            f"   ID: {record.id}\n"
            f"   Category: {record.category}\n"
            f"   File: {record.file_path}\n"
            f"   This tool will be found in future searches for similar tasks."
        )
    except Exception as e:
        return f"Failed to save tool: {e}"


def load_tool_code(tool_id: str) -> str:
    """
    Load the source code of a tool from memory by its ID.

    Use this after search_toolset() returns a 'reuse' or 'modify' recommendation.

    Parameters:
        tool_id: The tool ID from search results (12-character hex string)
    Returns:
        The complete source code of the tool, or an error message
    """
    try:
        mgr  = get_toolset_manager()
        code = mgr.load_tool_code(tool_id)
        if code is None:
            return f"Tool with id='{tool_id}' not found in toolset."
        tool = mgr.get_tool(tool_id)
        header = (
            f"# Tool: {tool.name if tool else 'Unknown'}\n"
            f"# Description: {tool.description if tool else ''}\n"
            f"# Quality Score: {tool.quality_score:.2f if tool else 'N/A'} | "
            f"Used: {tool.use_count if tool else 0}x\n"
            f"# ─────────────────────────────────────────────\n"
        ) if tool else ""
        return header + code
    except Exception as e:
        return f"Failed to load tool: {e}"


def list_toolset_stats() -> str:
    """
    Get an overview of the tool memory — total tools, categories, quality stats.

    Use this to understand what tools are available before starting a complex task.
    """
    try:
        mgr   = get_toolset_manager()
        stats = mgr.get_stats()
        lines = [
            "📦 TOOL MEMORY STATS",
            f"   Total tools: {stats['total_tools']}",
            f"   Average quality: {stats['avg_quality']:.2f}",
            f"   Total uses: {stats['total_uses']}",
            "",
            "   By category:",
        ]
        for cat, n in sorted(stats["categories"].items()):
            lines.append(f"     {cat}: {n} tool(s)")
        return "\n".join(lines)
    except Exception as e:
        return f"Failed to get toolset stats: {e}"


# ── Toolset tools list (add to workers_tools) ──────────────────────────────────
toolset_tools = [search_toolset, save_to_toolset, load_tool_code, list_toolset_stats]

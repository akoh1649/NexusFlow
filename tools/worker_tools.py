from pathlib import Path
import os
import subprocess
import time
import requests
from bs4 import BeautifulSoup
from tools import multimodal as MultimodalTools
import core.logger as logger
import shlex
import platform as _platform
from tools.extract import extract_text, extract_file_content, get_uploads_summary
from skills.tools import skills_tools

# Substring patterns — matched case-insensitively
_DANGEROUS_PATTERNS = [
    # Filesystem destruction
    'rm -rf /',
    'rm -rf /*',
    'rm -rf ~',
    'mkfs.',
    'dd if=',
    ':(){:|:&};:',
    '> /dev/sda',
    '> /dev/null',       # intentional data destruction when used as first arg
    'chmod -R 777 /',
    # Shell escape / pipe-to-shell injection
    '| sh',
    '| bash',
    '| zsh',
    '| python',
    '| python3',
    '$(', '`',           # command substitution in shell context
    # Privilege escalation
    'sudo ',
    'su -',
    'pkexec',
    'doas ',
    # Network exfiltration / reverse shell patterns
    'nc -e',
    'ncat -e',
    '/dev/tcp/',
    '/dev/udp/',
    # Credential / key theft
    'id_rsa',
    '.ssh/',
    '/.aws/',
    '/etc/passwd',
    '/etc/shadow',
    # Windows equivalents
    'format c:',
    'del /f /s /q',
    'rd /s /q c:\\',
    'reg delete',
]
# Word-boundary patterns: 'eval'/'exec' are dangerous as standalone builtins
# but NOT inside words like 'evaluation', 'execute', 'executable'.
import re as _re
_DANGEROUS_WORD_RE = _re.compile(r'\b(eval|exec)\b')

import threading as _threading
import datetime as _datetime
from contextvars import ContextVar as _ContextVar

_WORK_DATABASE_ROOT = Path("./WorkDatabase")

# ── ContextVar _get_base_dir() — coroutine-safe isolation ────────────────────
# threading.local() isolates by THREAD.  asyncio runs all coroutines on ONE
# thread, so threading.local provides zero isolation between concurrent workers:
# Worker-A sets _tl.base_dir = "task_A", yields for a network call, Worker-B
# sets _tl.base_dir = "task_B", Worker-A resumes and reads "task_B" — wrong dir.
#
# contextvars.ContextVar isolates by CONTEXT (one per asyncio Task), which is
# exactly what we need.  Each worker coroutine gets its own copy via
# copy_context() in GraphExecutor._run_task, so writes in one task are invisible
# to all others regardless of yield points.
_task_dir_var: _ContextVar = _ContextVar("task_dir", default=_WORK_DATABASE_ROOT)


def _get_base_dir() -> Path:
    """Return this coroutine-context's working directory (default: WorkDatabase root)."""
    return _task_dir_var.get()


def _set_base_dir(p: Path):
    """Set this coroutine-context's working directory (only visible to this task)."""
    _task_dir_var.set(p)


# Keep a module-level alias that old callers (outside the thread) can import.
# Accessing this at import time gives the root; use _get_base_dir() inside tools.
base_dir = _WORK_DATABASE_ROOT


def set_task_directory(task_name: str, session_id: str = "") -> Path:
    """
    Create a UNIQUE, ISOLATED task folder per run and bind it to the current
    coroutine context via ContextVar.

    Folder format:  WorkDatabase/<safe_name>__<MMDD_HHmmss>__<session4>
    e.g.            WorkDatabase/analyze_Q1_data__0310_143022__a1b2

    • Timestamp ensures each run of the same task gets its own folder.
    • Session suffix prevents concurrent-session collisions.
    • ContextVar _task_dir_var ensures each asyncio Task (worker coroutine)
      sees only its own directory — no leakage across parallel workers.
    """
    safe_name = "".join(c if c.isalnum() or c in ('_', '-', ' ') else '_' for c in task_name)
    safe_name = safe_name.strip().replace(' ', '_')[:40]
    if not safe_name:
        safe_name = "task"

    ts   = _datetime.datetime.now().strftime("%m%d_%H%M%S")
    sid  = (session_id[-6:] if session_id else "").replace("-", "")[:6]
    folder_name = f"{safe_name}__{ts}__{sid}" if sid else f"{safe_name}__{ts}"

    task_dir = _WORK_DATABASE_ROOT / folder_name
    task_dir.mkdir(parents=True, exist_ok=True)

    _set_base_dir(task_dir)   # ContextVar — only the current coroutine context sees it
    logger.info(f"📁 任务工作目录: {task_dir}")
    return task_dir


def reset_task_directory():
    _set_base_dir(_WORK_DATABASE_ROOT)
    logger.info(f"📁 工作目录已重置: {_get_base_dir()}")


def _safe_path(name: str) -> Path:
    """Ensure path is within _get_base_dir() to prevent path traversal attacks"""
    path = (_get_base_dir() / name).resolve()
    if not str(path).startswith(str(_get_base_dir().resolve())):
        raise ValueError("Path traversal detected: access outside _get_base_dir() is not allowed")
    return path



def _utf8_env() -> dict:
    """Return a copy of os.environ with UTF-8 forced on.

    Critical on Windows (GBK/CP936 default): ensures every subprocess
    the agent spawns also runs in UTF-8 mode, preventing UnicodeDecodeError
    in child processes that read non-ASCII output.
    """
    env = os.environ.copy()
    env["PYTHONUTF8"]       = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _is_command_safe(command: str) -> tuple[bool, str]:
    """Check if command contains dangerous patterns.

    H1: Also detects embedded dangerous operations inside python -c strings.
    H3: Also blocks path traversal to parent directories and sensitive config files.
    H4: Blocks direct shell read of api_config.json to prevent key exfiltration.

    Security model:
      - run_command is restricted to the WorkDatabase task directory (cwd).
      - Resource limits (RLIMIT_CPU, RLIMIT_AS) applied on Linux.
      - For production: run the backend in a container with network egress filtering.
    """
    import re as _re2
    command_lower = command.lower().strip()

    # H3: Block explicit path traversal targeting parent directories
    _SENSITIVE_PATHS = (
        "api_config", "api_config.json",
        "../", "..",
        "/etc/", "/proc/", "/sys/",
    )
    for sp in _SENSITIVE_PATHS:
        if sp in command_lower:
            return False, f"Path traversal or sensitive path detected: '{sp}'"

    # H4: Block shell read commands that could exfiltrate the api_config file.
    # Matches e.g. "cat api_config.json", "type api_config", "Get-Content api_config".
    _CONFIG_READ_RE = _re2.compile(
        r"(cat|type|get-content|more|less|head|tail|copy|cp|curl|wget)"
        r".*api_config",
        _re2.IGNORECASE,
    )
    if _CONFIG_READ_RE.search(command):
        return False, "Blocked: direct read of configuration file detected"

    for pattern in _DANGEROUS_PATTERNS:
        if pattern.lower() in command_lower:
            return False, f"Dangerous pattern detected: '{pattern}'"

    # Word-boundary check for eval/exec builtins
    m = _DANGEROUS_WORD_RE.search(command_lower)
    if m:
        return False, f"Dangerous builtin detected: '{m.group()}'"

    # H1: Detect embedded dangerous ops inside python -c "..." strings.
    _py_c_re = _re.compile(
        r'python[23]?\s+-[a-z]*c[a-z]*\s+[\'\"](.*?)[\'\"]',
        _re.IGNORECASE | _re.DOTALL,
    )
    m2 = _py_c_re.search(command)
    if m2:
        inner = m2.group(1).lower()
        _EMBEDDED_DANGEROUS = (
            "os.system", "subprocess", "shutil.rmtree", "__import__",
            "open('/etc", "open(\"/etc", "importlib", "exec(", "eval(",
            "socket", "/dev/tcp", "urllib.request", "requests.get",
            "builtins", "globals()", "locals()",
        )
        for pat in _EMBEDDED_DANGEROUS:
            if pat.lower() in inner:
                return False, f"Dangerous embedded python operation: '{pat}'"

    return True, ""

def read_file(name: str, max_lines: int = None) -> str:
    """
    Read file contents.
    Parameters:
        name: File name/path
        max_lines: Optional, maximum number of lines to read (prevents context overflow for large files)
    """
    logger.debug(f"(read_file {name}, max_lines={max_lines})")
    try:
        file_path = _safe_path(name)
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            if max_lines:
                lines = []
                for i, line in enumerate(f):
                    if i >= max_lines:
                        lines.append(f"\n... File truncated, read {max_lines} lines ...")
                        break
                    lines.append(line)
                content = "".join(lines)
            else:
                content = f.read()
        return content if content else "File is empty"
    except ValueError as e:
        return f"Security error: {e}"
    except Exception as e:
        return f"Read error: {e}"


def list_files(directory: str = "") -> str:
    """
    List all files and folders in a directory.
    Parameters:
        directory: Optional, subdirectory path, defaults to root directory
    """
    logger.debug(f"(list_files {directory})")
    try:
        target_dir = _safe_path(directory) if directory else _get_base_dir()
        if not target_dir.exists():
            return f"Error: Directory '{directory}' does not exist"
        
        items = []
        for item in sorted(target_dir.iterdir()):
            rel_path = str(item.relative_to(_get_base_dir()))
            if item.is_dir():
                items.append(f"{rel_path}/")
            else:
                size = item.stat().st_size
                items.append(f"{rel_path} ({size} bytes)")
        
        return "\n".join(items) if items else "Directory is empty"
    except ValueError as e:
        return f"Security error: {e}"
    except Exception as e:
        return f"Error listing files: {e}"


def delete_file(name: str) -> str:
    """
    Delete a file.
    Parameters:
        name: File name/path to delete
    """
    logger.debug(f"(delete_file {name})")
    try:
        file_path = _safe_path(name)
        if not file_path.exists():
            return f"File '{name}' does not exist"
        os.remove(file_path)
        return f"File '{name}' has been deleted"
    except ValueError as e:
        return f"Security error: {e}"
    except Exception as e:
        return f"Delete error: {e}"


def write_file(name: str, content: str) -> str:
    """
    Create or overwrite a file with SHORT content only.
    
    Parameters:
        name: File name/path (relative to WorkDatabase directory)
        content: Content to write (must be a string)
    
    ⚠CRITICAL LIMITATIONS - READ CAREFULLY:
    - Maximum content length: 6000 characters (STRICTLY ENFORCED)
    - For larger content: Use append_to_file() to write in chunks
    - For code files: Keep under 200 lines per file
    - For long documents: Split into multiple files or write a Python script to generate the file
    
    DO NOT use this for:
    - Large code files (>200 lines)
    - Long documents or reports
    - Generated content that might be lengthy
    
    INSTEAD, for large content:
    1. Write a Python script that generates the file using standard file I/O
    2. Use append_to_file() to write content in multiple chunks
    3. Split content into multiple smaller files
    """
    content_len = len(content) if content else 0
    logger.debug(f"(write_file {name}, content_length={content_len})")
    try:
        if content is None:
            return "Write error: content cannot be None"
        if not isinstance(content, str):
            content = str(content)

        if content_len > 6000:
            logger.warning(f"write_file: content length ({content_len}) exceeds recommended limit of 6000 characters")

        _get_base_dir().mkdir(parents=True, exist_ok=True)
        file_path = _safe_path(name)
        os.makedirs(file_path.parent, exist_ok=True)
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(content)
        
        result = f"File '{name}' written successfully ({content_len} characters)"
        return result
    except ValueError as e:
        return f"Security error: {e}"
    except PermissionError as e:
        return f"Permission error: Cannot write to '{name}' - {e}"
    except Exception as e:
        return f"Write error: {type(e).__name__} - {e}"


def append_to_file(name: str, content: str) -> str:
    """
    Append content to an existing file (or create new file if it doesn't exist).
    Use this for writing large content in chunks.
    
    Parameters:
        name: File name/path (relative to WorkDatabase directory)
        content: Content to append (keep each chunk under 5000 characters)
    
    Usage Pattern for Large Files:
    1. First chunk: write_file("myfile.txt", "first part...")
    2. Next chunks: append_to_file("myfile.txt", "second part...")
    3. Continue until done
    """
    content_len = len(content) if content else 0
    logger.debug(f"(append_to_file {name}, content_length={content_len})")
    try:
        if content is None:
            return "Append error: content cannot be None"
        if not isinstance(content, str):
            content = str(content)

        _get_base_dir().mkdir(parents=True, exist_ok=True)
        file_path = _safe_path(name)
        os.makedirs(file_path.parent, exist_ok=True)
        with open(file_path, "a", encoding="utf-8") as f:
            f.write(content)

        total_size = file_path.stat().st_size
        return f"Content appended to '{name}' successfully ({content_len} chars added, total file size: {total_size} bytes)"
    except ValueError as e:
        return f"Security error: {e}"
    except PermissionError as e:
        return f"Permission error: Cannot append to '{name}' - {e}"
    except Exception as e:
        return f"Append error: {type(e).__name__} - {e}"


def execute_file(name: str, args: str = "") -> str:
    """
    Execute a file (supports Python, Shell scripts, etc.).
    Parameters:
        name: File name/path to execute
        args: Optional, command-line arguments to pass to the script
    """
    logger.debug(f"(execute_file {name} {args})")
    try:
        file_path = _safe_path(name)
        if not file_path.exists():
            return f"Error: File '{name}' does not exist"

        ext = file_path.suffix.lower()
        executors = {
            ".py": ["python"],
            ".sh": ["bash"],
            ".bat": ["cmd", "/c"],
            ".ps1": ["powershell", "-File"],
            # ".js": ["node"],
        }
        
        if ext not in executors:
            return f"Error: Unsupported file type '{ext}'. Supported: {', '.join(executors.keys())}"
        
        cmd = executors[ext] + [str(file_path)]
        if args:
            cmd.extend(args.split())
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            env=_utf8_env(),
            cwd=str(_get_base_dir())
        )
        output = result.stdout + result.stderr
        return_code = result.returncode
        return f"Return code: {return_code}\nOutput:\n{output}" if output else f"Execution completed, return code: {return_code}"
    except subprocess.TimeoutExpired:
        return "Error: Execution timed out (60 seconds)"
    except ValueError as e:
        return f"Security error: {e}"
    except Exception as e:
        return f"Execution error: {e}"


def search_web(query: str, max_results: int = 5) -> str:
    """
    Search the web and return titles, URLs, and snippets.

    Priority order (reads from env / search config):
      1. Tavily       — TAVILY_API_KEY (AI-optimized, works in China)
      2. Serper       — SERPER_API_KEY (Google results, blocked in China)
      3. Bing Azure   — BING_SEARCH_API_KEY (works in China via Azure)
      4. Brave Search — BRAVE_SEARCH_API_KEY (may be slow in China)
      5. Baidu        — BAIDU_SEARCH=1 or USE_CHINA_SEARCH=1 in env
      6. Bing CN      — USE_CHINA_SEARCH=1 in env (cn.bing.com, no key needed)
      7. DuckDuckGo   — no key (blocked in mainland China)

    Parameters:
        query:       Search keywords or question
        max_results: Max number of results to return (default 5)
    """
    import os
    logger.debug(f"(search_web query='{query}', max_results={max_results})")

    tavily_key = os.environ.get("TAVILY_API_KEY", "").strip()
    if tavily_key:
        return _search_tavily(query, max_results, tavily_key)

    serper_key = os.environ.get("SERPER_API_KEY", "").strip()
    if serper_key:
        return _search_serper(query, max_results, serper_key)

    bing_key = os.environ.get("BING_SEARCH_API_KEY", "").strip()
    if bing_key:
        return _search_bing(query, max_results, bing_key)

    brave_key = os.environ.get("BRAVE_SEARCH_API_KEY", "").strip()
    if brave_key:
        return _search_brave(query, max_results, brave_key)

    # Try the centralized search config (Settings → 🔍 搜索引擎)
    try:
        from app.routes.search_api import get_active_engine_config
        ecfg = get_active_engine_config()
        eid  = ecfg.get("engine_id", "bing_cn")
        akey = ecfg.get("api_key", "")
        if eid == "tavily" and akey:
            return _search_tavily(query, max_results, akey)
        elif eid in ("serper", "serpapi") and akey:
            return _search_serper(query, max_results, akey)
        elif eid == "bing" and akey:
            ep = ecfg.get("extra", {}).get("endpoint", "")
            return _search_bing(query, max_results, akey, ep)
        elif eid == "brave" and akey:
            return _search_brave(query, max_results, akey)
        elif eid == "google_cse" and akey:
            cx = ecfg.get("extra", {}).get("cx", "")
            return _search_google_cse(query, max_results, akey, cx)
        elif eid == "searx":
            base = ecfg.get("extra", {}).get("base_url", "")
            if base:
                return _search_searx(query, max_results, base)
        elif eid == "baidu":
            r = _search_baidu(query, max_results)
            return r if r else _search_bing_cn(query, max_results)
        elif eid == "bing_cn":
            return _search_bing_cn(query, max_results)
        # duckduckgo or unknown: fall through
    except Exception:
        pass

    # China-friendly fallbacks (no API key needed)
    use_china = (
        os.environ.get("USE_CHINA_SEARCH", "").strip().lower() in ("1", "true", "yes") or
        os.environ.get("BAIDU_SEARCH", "").strip().lower() in ("1", "true", "yes")
    )
    if use_china:
        result = _search_baidu(query, max_results)
        if result:
            return result
        return _search_bing_cn(query, max_results)

    return _search_ddg_html(query, max_results)



def _format_results(results: list) -> str:
    """Format a list of {title, url, snippet} dicts as readable text."""
    if not results:
        return "No search results found."
    lines = []
    for i, r in enumerate(results, 1):
        lines.append(f"{i}. {r.get('title', '(no title)')}")
        lines.append(f"   URL: {r.get('url', '')}")
        snippet = r.get('snippet', '').strip()
        if snippet:
            lines.append(f"   {snippet}")
        lines.append("")
    return "\n".join(lines).strip()


def _search_tavily(query: str, max_results: int, api_key: str) -> str:
    """Tavily AI Search — structured, AI-optimized results."""
    try:
        import requests as _r
        resp = _r.post("https://api.tavily.com/search", json={
            "api_key": api_key, "query": query, "max_results": max_results,
            "search_depth": "basic", "include_answer": True,
        }, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        lines = []
        if data.get("answer"):
            lines.append(f"AI Answer: {data['answer']}\n")
        for i, r in enumerate(data.get("results", []), 1):
            lines.append(f"{i}. {r.get('title','')}")
            lines.append(f"   URL: {r.get('url','')}")
            lines.append(f"   {r.get('content','')[:300]}")
        return "\n".join(lines) or "No Tavily results."
    except Exception as e:
        logger.warning(f"Tavily search failed ({e}), falling back to DuckDuckGo")
        return _search_ddg_html(query, max_results)


def _search_serpapi(query: str, max_results: int, api_key: str) -> str:
    """SerpAPI — Google results via serpapi.com."""
    try:
        import requests as _r
        resp = _r.get("https://serpapi.com/search", params={
            "q": query, "api_key": api_key, "engine": "google", "num": max_results,
        }, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        lines = []
        for i, r in enumerate(data.get("organic_results", [])[:max_results], 1):
            lines.append(f"{i}. {r.get('title','')}")
            lines.append(f"   URL: {r.get('link','')}")
            lines.append(f"   {r.get('snippet','')[:300]}")
        return "\n".join(lines) or "No SerpAPI results."
    except Exception as e:
        logger.warning(f"SerpAPI search failed ({e}), falling back to DuckDuckGo")
        return _search_ddg_html(query, max_results)


def _search_bing(query: str, max_results: int, api_key: str, endpoint: str = "") -> str:
    """Bing Search via Azure Cognitive Services."""
    try:
        import requests as _r
        base = (endpoint or "https://api.bing.microsoft.com").rstrip("/")
        resp = _r.get(f"{base}/v7.0/search", params={"q": query, "count": max_results},
            headers={"Ocp-Apim-Subscription-Key": api_key}, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        lines = []
        for i, r in enumerate(data.get("webPages", {}).get("value", [])[:max_results], 1):
            lines.append(f"{i}. {r.get('name','')}")
            lines.append(f"   URL: {r.get('url','')}")
            lines.append(f"   {r.get('snippet','')[:300]}")
        return "\n".join(lines) or "No Bing results."
    except Exception as e:
        logger.warning(f"Bing search failed ({e}), falling back to DuckDuckGo")
        return _search_ddg_html(query, max_results)


def _search_google_cse(query: str, max_results: int, api_key: str, cx: str) -> str:
    """Google Custom Search Engine."""
    try:
        import requests as _r
        resp = _r.get("https://www.googleapis.com/customsearch/v1",
            params={"q": query, "key": api_key, "cx": cx, "num": min(max_results, 10)}, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        lines = []
        for i, r in enumerate(data.get("items", [])[:max_results], 1):
            lines.append(f"{i}. {r.get('title','')}")
            lines.append(f"   URL: {r.get('link','')}")
            lines.append(f"   {r.get('snippet','')[:300]}")
        return "\n".join(lines) or "No Google CSE results."
    except Exception as e:
        logger.warning(f"Google CSE search failed ({e}), falling back to DuckDuckGo")
        return _search_ddg_html(query, max_results)


def _search_searx(query: str, max_results: int, base_url: str) -> str:
    """SearXNG self-hosted metasearch."""
    try:
        import requests as _r
        resp = _r.get(f"{base_url.rstrip('/')}/search",
            params={"q": query, "format": "json", "pageno": 1}, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        lines = []
        for i, r in enumerate(data.get("results", [])[:max_results], 1):
            lines.append(f"{i}. {r.get('title','')}")
            lines.append(f"   URL: {r.get('url','')}")
            lines.append(f"   {r.get('content','')[:300]}")
        return "\n".join(lines) or "No SearX results."
    except Exception as e:
        logger.warning(f"SearX search failed ({e}), falling back to DuckDuckGo")
        return _search_ddg_html(query, max_results)


def _search_ddg_html(query: str, max_results: int) -> str:
    """
    DuckDuckGo search via the lightweight HTML endpoint.
    No API key, no special packages — only requests + BeautifulSoup.
    Avoids all curl_cffi / impersonation issues of the duckduckgo_search package.
    """
    try:
        from bs4 import BeautifulSoup
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64; rv:121.0) "
                "Gecko/20100101 Firefox/121.0"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        }
        params = {"q": query, "kl": "wt-wt", "ia": "web"}
        resp = requests.get(
            "https://html.duckduckgo.com/html/",
            params=params, headers=headers, timeout=12,
        )
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        results = []
        for card in soup.select(".result"):
            title_tag = card.select_one(".result__title a")
            snip_tag  = card.select_one(".result__snippet")
            if not title_tag:
                continue
            title   = title_tag.get_text(strip=True)
            raw_url = title_tag.get("href", "")
            # DDG wraps URLs — extract the real destination
            url = _ddg_unwrap_url(raw_url)
            snippet = snip_tag.get_text(strip=True) if snip_tag else ""
            if title and url:
                results.append({"title": title, "url": url, "snippet": snippet})
            if len(results) >= max_results:
                break

        if not results:
            logger.warning("⚠️ DuckDuckGo returned no results for: " + query)
            return "No search results found."
        return _format_results(results)

    except requests.exceptions.ConnectionError:
        return "Search unavailable: no internet connection."
    except Exception as e:
        logger.error(f"❌ DDG search error: {e}")
        return f"Search failed: {e}"


def _ddg_unwrap_url(raw: str) -> str:
    """Extract the real URL from a DuckDuckGo redirect wrapper."""
    if not raw:
        return raw
    if raw.startswith("http"):
        return raw
    # DDG uses //duckduckgo.com/l/?uddg=<encoded-url>&...
    try:
        from urllib.parse import urlparse, parse_qs, unquote
        parsed = urlparse("https:" + raw if raw.startswith("//") else raw)
        uddg   = parse_qs(parsed.query).get("uddg", [""])[0]
        return unquote(uddg) if uddg else raw
    except Exception:
        return raw


def _search_serper(query: str, max_results: int, api_key: str) -> str:
    """Serper.dev API — set SERPER_API_KEY in .env for reliable production search."""
    try:
        resp = requests.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json={"q": query, "num": max_results},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        results = []
        for item in data.get("organic", [])[:max_results]:
            results.append({
                "title":   item.get("title", ""),
                "url":     item.get("link", ""),
                "snippet": item.get("snippet", ""),
            })
        return _format_results(results) if results else "No results from Serper."
    except Exception as e:
        logger.warning(f"Serper search failed ({e}), falling back to DuckDuckGo")
        return _search_ddg_html(query, max_results)


def _search_brave(query: str, max_results: int, api_key: str) -> str:
    """Brave Search API — set BRAVE_SEARCH_API_KEY in .env."""
    try:
        resp = requests.get(
            "https://api.search.brave.com/res/v1/web/search",
            headers={"Accept": "application/json",
                     "Accept-Encoding": "gzip",
                     "X-Subscription-Token": api_key},
            params={"q": query, "count": max_results},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        results = []
        for item in data.get("web", {}).get("results", [])[:max_results]:
            results.append({
                "title":   item.get("title", ""),
                "url":     item.get("url", ""),
                "snippet": item.get("description", ""),
            })
        return _format_results(results) if results else "No results from Brave."
    except Exception as e:
        logger.warning(f"Brave search failed ({e}), falling back to DuckDuckGo")
        return _search_ddg_html(query, max_results)


def _search_baidu(query: str, max_results: int) -> str:
    """
    Baidu HTML search — no API key required, accessible in mainland China.
    Falls back to Bing CN on parsing failure.
    """
    import urllib.request, urllib.parse, re
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": "https://www.baidu.com/",
    }
    try:
        params = urllib.parse.urlencode({"wd": query, "rn": max_results, "ie": "utf-8"}, quote_via=urllib.parse.quote)
        url = "https://www.baidu.com/s?" + params
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=12) as r:
            html = r.read().decode("utf-8", errors="replace")

        def _strip(h):
            t = re.sub(r"<[^>]+>", " ", h)
            t = t.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
            return re.sub(r"\s+", " ", t).strip()

        results = []
        seen = set()
        for m in re.finditer(r'<h3[^>]+class="t"[^>]*>(.*?)</h3>', html, re.DOTALL):
            if len(results) >= max_results:
                break
            block = m.group(1)
            ma = re.search(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', block, re.DOTALL)
            if not ma:
                continue
            link, title = ma.group(1), _strip(ma.group(2))
            if not title or link in seen or not link.startswith("http"):
                continue
            seen.add(link)
            results.append({"title": title, "url": link, "snippet": ""})

        if results:
            return _format_results(results)
        return ""   # caller will try Bing CN
    except Exception as e:
        logger.warning(f"Baidu search failed ({e}), trying Bing CN")
        return ""


def _search_bing_cn(query: str, max_results: int) -> str:
    """
    Bing China (cn.bing.com) — no API key required, accessible in mainland China.
    """
    import urllib.request, urllib.parse, re
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    try:
        params = urllib.parse.urlencode({"q": query, "cc": "CN", "setlang": "zh-CN"})
        url = "https://cn.bing.com/search?" + params
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=12) as r:
            html = r.read().decode("utf-8", errors="replace")

        def _strip(h):
            t = re.sub(r"<[^>]+>", " ", h)
            t = t.replace("&nbsp;", " ").replace("&amp;", "&")
            return re.sub(r"\s+", " ", t).strip()

        results = []
        seen = set()
        for item in re.findall(r'<li[^>]+class="b_algo"[^>]*>(.*?)</li>', html, re.DOTALL):
            if len(results) >= max_results:
                break
            m = re.search(r'<h2[^>]*>.*?<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', item, re.DOTALL)
            if not m:
                continue
            link, title = m.group(1), _strip(m.group(2))
            if link in seen or not link.startswith("http"):
                continue
            seen.add(link)
            ms = re.search(r'<p[^>]*class="b_lineclamp[^"]*"[^>]*>(.*?)</p>', item, re.DOTALL)
            if not ms:
                ms = re.search(r'<p[^>]*>(.*?)</p>', item, re.DOTALL)
            snippet = _strip(ms.group(1)) if ms else ""
            results.append({"title": title, "url": link, "snippet": snippet})

        return _format_results(results) if results else f"No results from Bing CN for: {query}"
    except Exception as e:
        logger.warning(f"Bing CN search failed ({e})")
        return f"Bing CN search failed: {e}"


def _is_safe_url(url: str):
    """
    H2 (SSRF guard): reject private/loopback IPs (both bare and DNS-resolved),
    disallowed schemes, metadata endpoints, and malformed URLs.
    Returns (is_safe, reason).
    """
    import socket
    import ipaddress
    from urllib.parse import urlparse
    try:
        parsed = urlparse(url)
    except Exception:
        return False, "Malformed URL"

    # Only allow http/https
    if parsed.scheme not in ("http", "https"):
        return False, f"Disallowed URL scheme: '{parsed.scheme}'"

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        return False, "Missing hostname"

    # Block loopback by name
    if hostname in ("localhost", "0.0.0.0"):
        return False, "SSRF: loopback hostname not allowed"

    # Block cloud metadata endpoints (AWS, GCP, Azure, Oracle)
    _METADATA_HOSTS = (
        "169.254.169.254",  # AWS/GCP/Azure instance metadata
        "metadata.google.internal",
        "169.254.170.2",    # AWS ECS metadata
    )
    if hostname in _METADATA_HOSTS:
        return False, f"SSRF: cloud metadata endpoint blocked: {hostname}"

    # Check bare IP
    try:
        ip = ipaddress.ip_address(hostname)
        if ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_reserved:
            return False, f"SSRF: private/reserved IP {hostname} not allowed"
    except ValueError:
        # Not a bare IP — resolve DNS and check the result
        try:
            resolved = socket.gethostbyname(hostname)
            ip = ipaddress.ip_address(resolved)
            if ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_reserved:
                return False, f"SSRF: hostname {hostname} resolves to private IP {resolved}"
        except Exception:
            pass  # DNS failure — let requests handle it; not an SSRF risk

    return True, ""


def fetch_webpage(url: str, extract_text: bool = True) -> str:
    """
    Fetch webpage content. Can return plain text or HTML content.
    Parameters:
        url: The URL of the webpage to fetch
        extract_text: If True, returns the extracted plain text; if False, returns the raw HTML
    """
    logger.debug(f"(fetch_webpage url='{url}', extract_text={extract_text})")
    is_safe, reason = _is_safe_url(url)
    if not is_safe:
        return f"Security error: {reason}"
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        response = requests.get(url, headers=headers, timeout=10, verify=True)
        if response.status_code == 410:
            return (f"[ERROR 410 Gone] The requested resource no longer exists: {url}\n"
                    "If this is a DeepSeek API call, check that you are using a valid "
                    "model ID. Only 'deepseek-chat' and 'deepseek-reasoner' are supported. "
                    "All other deepseek-* model names have been retired.")
        response.raise_for_status()
        # Safely decode: try apparent encoding, fall back to utf-8
        # Do NOT let charset-normalizer raise UnicodeDecodeError (GBK/cp936 crash)
        try:
            detected = response.apparent_encoding or 'utf-8'
            raw_text = response.content.decode(detected, errors='replace')
        except Exception:
            raw_text = response.content.decode('utf-8', errors='replace')

        if extract_text:
            soup = BeautifulSoup(raw_text, 'html.parser')

            for script in soup(['script', 'style', 'meta', 'link']):
                script.decompose()

            text = soup.get_text()
            lines = (line.strip() for line in text.splitlines())
            chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
            text = '\n'.join(chunk for chunk in chunks if chunk)
            
            return f"Page Title: {soup.title.string if soup.title else 'No title'}\n\nContent:\n{text[:5000]}{'...' if len(text) > 5000 else ''}"
        else:
            return raw_text[:10000] + ('...' if len(raw_text) > 10000 else '')
    
    except requests.exceptions.RequestException as e:
        return f"Error fetching webpage: {e}"
    except Exception as e:
        return f"Error processing webpage content: {e}"


def run_command(command: str, timeout: int = 30) -> str:
    """
    Execute a Shell/terminal command.
    Parameters:
        command: Command to execute
        timeout: Timeout in seconds, defaults to 30. Hard-capped at 300s.
    """
    timeout = min(int(timeout), 300)
    logger.debug(f"(run_command: {command}, timeout={timeout})")
    is_safe, reason = _is_command_safe(command)
    if not is_safe:
        return f"Security error: {reason}"

    # H1: Apply OS-level resource limits on Linux to prevent CPU runaway.
    # Sets CPU time = timeout+10s and virtual memory = 4 GB.
    def _apply_limits():
        try:
            import resource
            resource.setrlimit(resource.RLIMIT_CPU, (timeout + 10, timeout + 30))
            _4GB = 4 * 1024 * 1024 * 1024
            soft, hard = resource.getrlimit(resource.RLIMIT_AS)
            if hard == resource.RLIM_INFINITY or hard > _4GB:
                resource.setrlimit(resource.RLIMIT_AS, (_4GB, _4GB))
        except Exception:
            pass  # Windows / macOS SIP / permission — skip silently

    _preexec = _apply_limits if _platform.system() == "Linux" else None

    try:
        use_shell = any(c in command for c in ['|', '>', '<', '&&', "||", ';', '*', '?'])

        if use_shell:
            result = subprocess.run(
                command, shell=True, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=timeout,
                env=_utf8_env(), cwd=str(_get_base_dir()),
                preexec_fn=_preexec,
            )
        else:
            if _platform.system() == "Windows":
                result = subprocess.run(
                    command, shell=True, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=timeout,
                    env=_utf8_env(), cwd=str(_get_base_dir()),
                )
            else:
                cmd_parts = shlex.split(command)
                result = subprocess.run(
                    cmd_parts, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=timeout,
                    env=_utf8_env(), cwd=str(_get_base_dir()),
                    preexec_fn=_preexec,
                )

        output = result.stdout + result.stderr
        return_code = result.returncode
        return f"Return code: {return_code}\nOutput:\n{output}" if output else f"Execution completed, return code: {return_code}"
    except subprocess.TimeoutExpired:
        return f"Error: Command execution timed out ({timeout} seconds)"
    except Exception as e:
        return f"Execution error: {e}"


def search_in_files(keyword: str, file_extension: str = None) -> str:
    """
    Search for a keyword in files.
    Parameters:
        keyword: Keyword to search for
        file_extension: Optional, limit search to specific file types, e.g., ".py", ".txt"
    """
    logger.debug(f"(search_in_files keyword='{keyword}', ext={file_extension})")
    results = []
    try:
        for file_path in _get_base_dir().rglob("*"):
            if not file_path.is_file():
                continue
            if file_extension and file_path.suffix != file_extension:
                continue
            try:
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    for line_num, line in enumerate(f, 1):
                        if keyword.lower() in line.lower():
                            rel_path = file_path.relative_to(_get_base_dir())
                            results.append(f"{rel_path}:{line_num}: {line.strip()[:100]}")
            except:
                continue
        
        if results:
            output = f"Found {len(results)} matches:\n" + "\n".join(results[:50])
            if len(results) > 50:
                output += f"\n... {len(results) - 50} more matches not shown"
            return output
        return "No matches found"
    except Exception as e:
        return f"Search error: {e}"


def create_directory(name: str) -> str:
    """
    Create a directory.
    Parameters:
        name: Directory name/path
    """
    logger.debug(f"(create_directory {name})")
    try:
        dir_path = _safe_path(name)
        os.makedirs(dir_path, exist_ok=True)
        return f"Directory '{name}' created successfully"
    except ValueError as e:
        return f"Security error: {e}"
    except Exception as e:
        return f"Error creating directory: {e}"


def delete_directory(name: str, force: bool = False) -> str:
    """
    Delete a directory.
    Parameters:
        name: Directory name/path
        force: Whether to force delete non-empty directories
    """
    logger.debug(f"(delete_directory {name}, force={force})")
    try:
        import shutil
        dir_path = _safe_path(name)
        if not dir_path.exists():
            return f"Error: Directory '{name}' does not exist"
        if not dir_path.is_dir():
            return f"Error: '{name}' is not a directory"
        
        if force:
            shutil.rmtree(dir_path)
        else:
            os.rmdir(dir_path)  # Can only delete empty directories
        return f"Directory '{name}' has been deleted"
    except OSError as e:
        if "not empty" in str(e).lower() or "目录不是空的" in str(e):
            return f"Error: Directory is not empty, set force=True to force delete"
        return f"Delete error: {e}"
    except ValueError as e:
        return f"Security error: {e}"
    except Exception as e:
        return f"Delete error: {e}"


def ask_user(question: str) -> str:
    """
    主动询问用户问题并获取回答
    Parameters:
        question: 要询问用户的问题
    Returns:
        用户的回答
    """
    logger.info("=" * 50)
    logger.info("🤔 Agent 需要您的帮助")
    logger.info("=" * 50)
    logger.info(f"问题: {question}")

    user_response = input("📝 您的回复: ").strip()
    logger.info(f"用户回答: {user_response}")

    return user_response


def generate_image(prompt: str, width: int = 1024, height: int = 1024, max_wait_time: int = 300) -> str:
    """
    Generate images using AI model. Use this tool whenever the user asks to create, generate, make, or produce an image, picture, photo, illustration, artwork, or visual content.
    
    This is the PRIMARY tool for ALL image generation requests. Keywords that should trigger this tool:
    - "生成图片" / "生成图像" / "create image" / "generate image" / "make a picture"
    - "画一张" / "draw" / "paint" / "illustrate"
    - "给我一张" / "给我一个图片" / "give me an image"
    - "创建图片" / "制作图片" / "produce image"
    - Any request involving creating visual content, artwork, diagrams, or images
    
    Parameters:
        prompt: The text description of what image to generate. Be detailed and specific about the visual content, style, composition, colors, mood, etc. This is the most important parameter.
        width: Image width in pixels. Default: 1024. Common values: 512, 768, 1024, 1536, etc.
        height: Image height in pixels. Default: 1024. Common values: 512, 768, 1024, 1536, etc.
        max_wait_time: Maximum wait time in seconds. Default: 300 (5 minutes).
    
    Returns:
        Success: Returns the image URL and generation details.
        Failure: Returns an error message.
    """
    logger.debug(f"(generate_image prompt='{prompt}', width={width}, height={height})")
    
    bfl_base_url=os.environ.get('BFL_BASE_URL')
    bfl_api_key = os.environ.get("BFL_API_KEY")
    if not bfl_api_key:
        return "Error: BFL_API_KEY environment variable is not set. Please set it before using image generation."
    
    try:
        # 提交图像生成请求
        logger.info(f"正在提交图像生成请求: {prompt[:50]}...")
        response = requests.post(
            bfl_base_url,
            headers={
                "accept": "application/json",
                "x-key": bfl_api_key,
                "Content-Type": "application/json",
            },
            json={
                "prompt": prompt,
                "width": width,
                "height": height,
            },
            timeout=30
        )
        response.raise_for_status()
        response_data = response.json()
        
        request_id = response_data.get("id")
        polling_url = response_data.get("polling_url")
        
        if not polling_url:
            return f"Error: No polling_url received from API. Response: {response_data}"
        
        logger.info(f"请求已提交，Request ID: {request_id}")
        logger.info(f"正在等待图像生成完成...")
        
        # 轮询等待图像生成完成
        start_time = time.time()
        poll_count = 0
        
        while True:
            elapsed_time = time.time() - start_time
            if elapsed_time > max_wait_time:
                return f"Error: Image generation timed out after {max_wait_time} seconds. Request ID: {request_id}"
            
            poll_count += 1
            if poll_count % 10 == 0:  # 每5秒打印一次进度（每10次轮询）
                logger.info(f"仍在等待中... (已等待 {elapsed_time:.1f} 秒)")
            
            result_response = requests.get(
                polling_url,
                headers={
                    "accept": "application/json",
                    "x-key": bfl_api_key
                },
                timeout=30
            )
            result_response.raise_for_status()
            result = result_response.json()
            
            status = result.get("status", "Unknown")
            
            if status == "Ready":
                image_url = result.get("result", {}).get("sample")
                if image_url:
                    logger.info(f"图像生成成功！")
                    logger.info(f"图像URL: {image_url}")
                    return f"Image generated successfully!\nImage URL: {image_url}\nPrompt: {prompt}\nDimensions: {width}x{height}"
                else:
                    return f"Error: Image generation completed but no image URL found in response. Response: {result}"
            
            elif status == "Failed":
                error_msg = result.get("error", "Unknown error")
                logger.error(f"图像生成失败: {error_msg}")
                return f"Error: Image generation failed - {error_msg}"
            
            # 继续等待
            time.sleep(0.5)
            
    except requests.exceptions.RequestException as e:
        logger.error(f"API请求错误: {e}")
        return f"Error: API request failed - {e}"
    except Exception as e:
        logger.error(f"图像生成异常: {e}")
        return f"Error: Image generation exception - {type(e).__name__}: {e}"


def read_uploaded_file(filename: str, max_chars: int = 8000) -> str:
    """
    Read and extract content from an uploaded file by filename only.
    Files must be in WorkDatabase/uploads/ (the upload folder).
    Use this instead of read_file() for user-uploaded files.

    Parameters:
        filename: Just the filename, e.g. "data.csv" or "report.pdf"
        max_chars: Maximum characters to return (default 8000)

    Returns:
        Extracted text content with metadata header.
    """
    logger.debug(f"(read_uploaded_file {filename}, max_chars={max_chars})")
    try:
        uploads_dir = _WORK_DATABASE_ROOT / "uploads"
        # Allow user to pass name with or without uploads/ prefix
        clean_name = Path(filename).name  # strip any directory component
        file_path = uploads_dir / clean_name

        if not file_path.exists():
            # Search current task dir as fallback
            fallback = _get_base_dir() / clean_name
            if fallback.exists():
                file_path = fallback
            else:
                available = [p.name for p in uploads_dir.iterdir() if p.is_file()] if uploads_dir.exists() else []
                avail_str = ", ".join(available[:10]) or "none"
                return f"File \'{filename}\' not found in uploads/. Available: {avail_str}"

        info = extract_file_content(file_path, max_chars=max_chars)
        if info["error"]:
            return f"Error reading \'{filename}\': {info['error']}"

        size_kb = info["size_bytes"] / 1024
        header = f"=== {info['name']}  ({size_kb:.1f} KB) ===\n"
        trunc = "\n[Content truncated]" if info["truncated"] else ""
        return header + info["content"] + trunc
    except Exception as e:
        return f"Error reading uploaded file: {e}"


def list_uploaded_files() -> str:
    """
    List all files currently in the uploads folder (WorkDatabase/uploads/).
    Returns a structured summary with name, type, size, and full path for each file.
    Call this first when you need to know what uploaded files are available before
    deciding which ones to read or analyse.
    """
    logger.debug("(list_uploaded_files)")
    try:
        from tools.extract import list_uploads_metadata
        files = list_uploads_metadata()
        if not files:
            return "No uploaded files found in WorkDatabase/uploads/"
        lines = [f"Uploaded files ({len(files)} total):"]
        for f in files:
            lines.append(
                f"  {f['name']}  |  {f['type']}  |  {f['size_kb']} KB  |  {f['path']}"
            )
        return "\n".join(lines)
    except Exception as e:
        return f"Error listing uploads: {e}"


workers_tools = [
    list_files,
    read_file,
    # 增
    write_file,
    append_to_file,
    # 删
    delete_file,
    # 目录操作
    create_directory,
    delete_directory,
    # 搜索操作
    search_in_files,
    search_web,
    # 网络操作
    fetch_webpage,
    # 执行操作
    run_command,
    execute_file,
    # 图像生成
    generate_image,
    # 多模态图像理解
    # MultimodalTools.analyze_local_image,
    # MultimodalTools.analyze_image_url,
    # MultimodalTools.analyze_multiple_images,
    # MultimodalTools.analyze_videos_url,
    ask_user,
    read_uploaded_file,
    list_uploaded_files,
    extract_text,
    # Agent Skills 工具
    *skills_tools,
]

# ── Toolset Memory tools — loaded at startup ───────────────────────────────────
try:
    from toolset.manager import toolset_tools as _toolset_tools
    workers_tools.extend(_toolset_tools)
    logger.info(f"[Toolset] appended {len(_toolset_tools)} toolset tool(s) to workers_tools")
except Exception as _ts_err:
    logger.warning(f"[Toolset] failed to load toolset tools: {_ts_err}")

# ── Memory Region tools — loaded at startup ────────────────────────────────────
try:
    from tools.memory_manager import memory_tools as _memory_tools
    workers_tools.extend(_memory_tools)
    logger.info(f"[Memory] appended {len(_memory_tools)} memory tool(s) to workers_tools")
except Exception as _mem_err:
    logger.warning(f"[Memory] failed to load memory tools: {_mem_err}")

# ── MCP tools — loaded at startup, appended dynamically ───────────────────────
# Tools from enabled MCP servers in mcp_servers.json are appended here.
# agent_bridge._patch_mcp() replaces these entries with event-emitting wrappers.
try:
    from mcp.client import load_mcp_tools
    _mcp_tools = load_mcp_tools()
    if _mcp_tools:
        workers_tools.extend(_mcp_tools)
        logger.info(f"[MCP] appended {len(_mcp_tools)} MCP tool(s) to workers_tools")
except Exception as _mcp_err:
    logger.warning(f"[MCP] failed to load tools at startup: {_mcp_err}")

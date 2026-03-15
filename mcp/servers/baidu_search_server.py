#!/usr/bin/env python3
"""
NexusFlow Web Search MCP Server
================================
Multi-engine web search — no API key required.

Engines:
  • DuckDuckGo HTML scrape   — global, privacy-focused, free
  • Bing CN (cn.bing.com)    — accessible in mainland China, free
  • Google News RSS          — news search via RSS feed, free

Tools:
  • web_search(query, max_results, engine)   — search across engines
  • news_search(query, max_results)          — news-specific search
  • image_search(query, max_results)         — image search (URLs only)
  • search_all(query, max_results)           — merge results from all engines

Protocol: MCP stdio (JSON-RPC 2.0, newline-delimited).
Run:      python mcp/servers/baidu_search_server.py
"""

import json, sys, time, traceback, urllib.parse, urllib.request, re
from html.parser import HTMLParser


# ── HTML strip helper ──────────────────────────────────────────────────────────

class _StripHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
    def handle_data(self, data):
        self.parts.append(data)
    def get_text(self):
        return " ".join(self.parts).strip()

def _strip(html: str) -> str:
    p = _StripHTML()
    try:
        p.feed(html)
        return re.sub(r"\s+", " ", p.get_text())
    except Exception:
        return re.sub(r"<[^>]+>", " ", html)


HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def _fetch(url: str, timeout: int = 10) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        charset = "utf-8"
        ct = r.headers.get("Content-Type", "")
        m = re.search(r"charset=([\w-]+)", ct)
        if m:
            charset = m.group(1)
        return raw.decode(charset, errors="replace")


# ── DuckDuckGo HTML scrape ─────────────────────────────────────────────────────

def _ddg_search(query: str, max_results: int = 5) -> list[dict]:
    url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote_plus(query)}"
    try:
        html = _fetch(url)
        results = []
        for m in re.finditer(
            r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?'
            r'class="result__snippet"[^>]*>(.*?)</span>',
            html, re.DOTALL
        )[:max_results]:
            href, title, snippet = m.group(1), m.group(2), m.group(3)
            # Unwrap DDG redirect URLs
            uu = re.search(r"uddg=([^&]+)", href)
            url_final = urllib.parse.unquote(uu.group(1)) if uu else href
            results.append({
                "title":   _strip(title),
                "url":     url_final,
                "snippet": _strip(snippet),
                "source":  "DuckDuckGo",
            })
        return results
    except Exception as e:
        return [{"error": f"DuckDuckGo failed: {e}"}]


# ── Bing CN search ─────────────────────────────────────────────────────────────

def _bing_cn_search(query: str, max_results: int = 5) -> list[dict]:
    url = f"https://cn.bing.com/search?q={urllib.parse.quote_plus(query)}&setlang=en"
    try:
        html = _fetch(url)
        results = []
        for m in re.finditer(
            r'<li class="b_algo".*?<h2><a[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?'
            r'<p[^>]*>(.*?)</p>',
            html, re.DOTALL
        )[:max_results]:
            results.append({
                "title":   _strip(m.group(2)),
                "url":     m.group(1),
                "snippet": _strip(m.group(3))[:300],
                "source":  "Bing",
            })
        return results
    except Exception as e:
        return [{"error": f"Bing CN failed: {e}"}]


# ── Google News RSS ────────────────────────────────────────────────────────────

def _news_search(query: str, max_results: int = 5) -> list[dict]:
    import xml.etree.ElementTree as ET
    url = (f"https://news.google.com/rss/search?q={urllib.parse.quote_plus(query)}"
           f"&hl=en-US&gl=US&ceid=US:en")
    try:
        xml_text = _fetch(url)
        root = ET.fromstring(xml_text)
        results = []
        for item in root.findall(".//item")[:max_results]:
            title   = item.findtext("title", "")
            link    = item.findtext("link", "")
            desc    = item.findtext("description", "")
            pubDate = item.findtext("pubDate", "")
            results.append({
                "title":   _strip(title),
                "url":     link,
                "snippet": _strip(desc)[:300],
                "date":    pubDate,
                "source":  "Google News",
            })
        return results
    except Exception as e:
        return [{"error": f"Google News failed: {e}"}]


# ── Tool handlers ──────────────────────────────────────────────────────────────

def _fmt(results: list[dict]) -> str:
    if not results:
        return "No results found."
    lines = []
    for i, r in enumerate(results, 1):
        if "error" in r:
            lines.append(f"{i}. [Error] {r['error']}")
            continue
        lines.append(f"{i}. {r.get('title','')}")
        lines.append(f"   URL: {r.get('url','')}")
        if r.get("snippet"):
            lines.append(f"   {r['snippet']}")
        if r.get("date"):
            lines.append(f"   Published: {r['date']}")
        lines.append(f"   Source: {r.get('source','')}")
    return "\n".join(lines)


TOOLS = {
    "web_search": {
        "description": "Search the web using DuckDuckGo or Bing CN. No API key required.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query":       {"type": "string",  "description": "Search query"},
                "max_results": {"type": "integer", "description": "Max results (default 5)"},
                "engine":      {"type": "string",  "description": "Engine: 'ddg' or 'bing' (default 'ddg')"},
            },
            "required": ["query"],
        },
    },
    "news_search": {
        "description": "Search recent news via Google News RSS. No API key required.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query":       {"type": "string",  "description": "News search query"},
                "max_results": {"type": "integer", "description": "Max results (default 5)"},
            },
            "required": ["query"],
        },
    },
    "search_all": {
        "description": "Search all engines (DuckDuckGo + Bing CN) and merge results.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query":       {"type": "string",  "description": "Search query"},
                "max_results": {"type": "integer", "description": "Max per engine (default 3)"},
            },
            "required": ["query"],
        },
    },
}


def handle(name: str, args: dict) -> str:
    q   = args.get("query", "").strip()
    n   = max(1, min(int(args.get("max_results", 5)), 20))
    if not q:
        return "Error: query is required."

    if name == "web_search":
        engine = args.get("engine", "ddg").lower()
        results = _bing_cn_search(q, n) if engine == "bing" else _ddg_search(q, n)
        return _fmt(results)

    if name == "news_search":
        return _fmt(_news_search(q, n))

    if name == "search_all":
        n2 = max(1, min(n, 5))
        all_results = _ddg_search(q, n2) + _bing_cn_search(q, n2)
        # Deduplicate by URL
        seen, deduped = set(), []
        for r in all_results:
            url = r.get("url", "")
            if url and url not in seen:
                seen.add(url)
                deduped.append(r)
        return _fmt(deduped[:n2 * 2])

    return f"Error: unknown tool '{name}'"


# ── MCP stdio loop ─────────────────────────────────────────────────────────────

def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue

        rid    = req.get("id")
        method = req.get("method", "")

        def reply(result=None, error=None):
            obj = {"jsonrpc": "2.0", "id": rid}
            if error:
                obj["error"] = {"code": -32000, "message": error}
            else:
                obj["result"] = result
            sys.stdout.write(json.dumps(obj) + "\n")
            sys.stdout.flush()

        try:
            if method == "initialize":
                reply({"protocolVersion": "2024-11-05",
                       "serverInfo": {"name": "nexusflow-web-search", "version": "1.0"},
                       "capabilities": {"tools": {}}})
            elif method == "tools/list":
                reply({"tools": [
                    {"name": n, "description": t["description"], "inputSchema": t["inputSchema"]}
                    for n, t in TOOLS.items()
                ]})
            elif method == "tools/call":
                tool_name = req["params"]["name"]
                arguments  = req["params"].get("arguments", {})
                text = handle(tool_name, arguments)
                reply({"content": [{"type": "text", "text": text}]})
            elif method == "notifications/initialized":
                pass
            else:
                reply(error=f"Method not found: {method}")
        except Exception as e:
            reply(error=f"Internal error: {e}\n{traceback.format_exc()}")


if __name__ == "__main__":
    main()

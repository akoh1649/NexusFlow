#!/usr/bin/env python3
"""
NexusFlow Wikipedia MCP Server
================================
Free Wikipedia knowledge search — no API key required.

Uses the Wikipedia REST API (en.wikipedia.org/api/rest_v1) which is
fully open and requires no authentication.

Tools:
  • search_wikipedia(query, max_results)  — full-text article search
  • get_article(title)                    — fetch full article text
  • get_summary(title)                    — fetch article summary (~500 chars)
  • search_wikidata(query, max_results)   — Wikidata entity search
  • get_entity_facts(entity_id)           — Wikidata entity facts (Q-ID)

Protocol: MCP stdio (JSON-RPC 2.0, newline-delimited).
"""

import json, sys, traceback, urllib.parse, urllib.request, re


HEADERS = {
    "User-Agent": "NexusFlow/1.0 (https://github.com/nexusflow; contact@nexusflow.ai)",
    "Accept": "application/json",
}


def _get(url: str, timeout: int = 12) -> dict | list:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _strip_wikitext(text: str) -> str:
    """Remove basic wikitext markup."""
    text = re.sub(r"\[\[(?:[^|\]]+\|)?([^\]]+)\]\]", r"\1", text)  # [[link|text]]
    text = re.sub(r"\{\{[^}]+\}\}", "", text)    # {{templates}}
    text = re.sub(r"==+([^=]+)==+", r"\1", text)  # headings
    text = re.sub(r"'{2,3}", "", text)             # bold/italic
    text = re.sub(r"\s+", " ", text)
    return text.strip()


# ── Tool implementations ───────────────────────────────────────────────────────

def search_wikipedia(query: str, max_results: int = 5) -> str:
    url = (f"https://en.wikipedia.org/w/api.php?action=search&srsearch="
           f"{urllib.parse.quote_plus(query)}&srlimit={max_results}"
           f"&format=json&utf8=1&srprop=snippet|titlesnippet")
    try:
        data = _get(url)
        items = data.get("query", {}).get("search", [])
        if not items:
            return "No Wikipedia articles found."
        lines = [f"Wikipedia search results for: {query}\n"]
        for i, item in enumerate(items, 1):
            title   = item.get("title", "")
            snippet = re.sub(r"<[^>]+>", "", item.get("snippet", ""))
            lines.append(f"{i}. {title}")
            lines.append(f"   {snippet}")
            lines.append(f"   URL: https://en.wikipedia.org/wiki/{urllib.parse.quote(title)}")
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


def get_summary(title: str) -> str:
    url = (f"https://en.wikipedia.org/api/rest_v1/page/summary/"
           f"{urllib.parse.quote(title.replace(' ', '_'))}")
    try:
        data = _get(url)
        summary  = data.get("extract", "No summary available.")
        desc     = data.get("description", "")
        page_url = data.get("content_urls", {}).get("desktop", {}).get("page", "")
        return (
            f"# {data.get('title', title)}\n\n"
            f"**Description:** {desc}\n\n"
            f"{summary}\n\n"
            f"URL: {page_url}"
        )
    except Exception as e:
        return f"Error fetching summary for '{title}': {e}"


def get_article(title: str) -> str:
    # Use the parse API to get sections
    url = (f"https://en.wikipedia.org/w/api.php?action=parse&page="
           f"{urllib.parse.quote(title)}&prop=wikitext&format=json&utf8=1")
    try:
        data = _get(url)
        wikitext = data.get("parse", {}).get("wikitext", {}).get("*", "")
        if not wikitext:
            return f"Article '{title}' not found."
        # Clean and truncate to 6000 chars
        text = _strip_wikitext(wikitext)
        if len(text) > 6000:
            text = text[:6000] + "\n\n[... article truncated — use get_summary for a concise version]"
        page_url = f"https://en.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ','_'))}"
        return f"# {title}\n{page_url}\n\n{text}"
    except Exception as e:
        return f"Error fetching article '{title}': {e}"


def search_wikidata(query: str, max_results: int = 5) -> str:
    url = (f"https://www.wikidata.org/w/api.php?action=wbsearchentities"
           f"&search={urllib.parse.quote_plus(query)}&language=en"
           f"&limit={max_results}&format=json&utf8=1")
    try:
        data = _get(url)
        items = data.get("search", [])
        if not items:
            return "No Wikidata entities found."
        lines = [f"Wikidata entities for: {query}\n"]
        for i, item in enumerate(items, 1):
            qid    = item.get("id", "")
            label  = item.get("label", "")
            desc   = item.get("description", "No description")
            lines.append(f"{i}. [{qid}] {label}")
            lines.append(f"   {desc}")
            lines.append(f"   URL: https://www.wikidata.org/wiki/{qid}")
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


def get_entity_facts(entity_id: str) -> str:
    """Fetch basic facts for a Wikidata entity by Q-ID (e.g. Q42)."""
    url = (f"https://www.wikidata.org/wiki/Special:EntityData/"
           f"{entity_id.upper()}.json")
    try:
        data  = _get(url)
        ents  = data.get("entities", {})
        ent   = ents.get(entity_id.upper(), {})
        label = ent.get("labels", {}).get("en", {}).get("value", entity_id)
        desc  = ent.get("descriptions", {}).get("en", {}).get("value", "")
        aliases = [a["value"] for a in ent.get("aliases", {}).get("en", [])][:5]
        claims = ent.get("claims", {})
        lines = [
            f"# {label} ({entity_id.upper()})",
            f"Description: {desc}",
        ]
        if aliases:
            lines.append(f"Also known as: {', '.join(aliases)}")
        lines.append(f"\nKey properties ({len(claims)} total):")
        for prop, values in list(claims.items())[:10]:
            try:
                v = values[0]["mainsnak"]["datavalue"]["value"]
                if isinstance(v, dict):
                    v = v.get("text") or v.get("id") or str(v)
                lines.append(f"  {prop}: {str(v)[:80]}")
            except Exception:
                pass
        lines.append(f"\nURL: https://www.wikidata.org/wiki/{entity_id.upper()}")
        return "\n".join(lines)
    except Exception as e:
        return f"Error fetching entity {entity_id}: {e}"


# ── MCP schema + dispatch ──────────────────────────────────────────────────────

TOOLS = {
    "search_wikipedia": {
        "description": "Full-text search of Wikipedia articles. Returns titles, snippets, and URLs. No API key required.",
        "inputSchema": {"type":"object","properties":{
            "query":       {"type":"string",  "description":"Search query"},
            "max_results": {"type":"integer", "description":"Max results (default 5, max 10)"},
        },"required":["query"]},
    },
    "get_summary": {
        "description": "Get a concise Wikipedia summary (~500 chars) for a specific article title.",
        "inputSchema": {"type":"object","properties":{
            "title": {"type":"string","description":"Exact Wikipedia article title"},
        },"required":["title"]},
    },
    "get_article": {
        "description": "Fetch the full text of a Wikipedia article (up to 6000 chars).",
        "inputSchema": {"type":"object","properties":{
            "title": {"type":"string","description":"Wikipedia article title"},
        },"required":["title"]},
    },
    "search_wikidata": {
        "description": "Search Wikidata entities. Returns entity IDs (Q-IDs), labels and descriptions.",
        "inputSchema": {"type":"object","properties":{
            "query":       {"type":"string",  "description":"Entity search query"},
            "max_results": {"type":"integer", "description":"Max results (default 5)"},
        },"required":["query"]},
    },
    "get_entity_facts": {
        "description": "Get structured facts for a Wikidata entity by Q-ID (e.g. 'Q42' for Douglas Adams).",
        "inputSchema": {"type":"object","properties":{
            "entity_id": {"type":"string","description":"Wikidata Q-ID (e.g. Q42)"},
        },"required":["entity_id"]},
    },
}


DISPATCH = {
    "search_wikipedia": lambda a: search_wikipedia(a["query"], int(a.get("max_results",5))),
    "get_summary":      lambda a: get_summary(a["title"]),
    "get_article":      lambda a: get_article(a["title"]),
    "search_wikidata":  lambda a: search_wikidata(a["query"], int(a.get("max_results",5))),
    "get_entity_facts": lambda a: get_entity_facts(a["entity_id"]),
}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        rid, method = req.get("id"), req.get("method","")

        def reply(result=None, error=None):
            obj = {"jsonrpc":"2.0","id":rid}
            if error:
                obj["error"] = {"code":-32000,"message":error}
            else:
                obj["result"] = result
            sys.stdout.write(json.dumps(obj)+"\n"); sys.stdout.flush()

        try:
            if method == "initialize":
                reply({"protocolVersion":"2024-11-05","serverInfo":{"name":"nexusflow-wikipedia","version":"1.0"},"capabilities":{"tools":{}}})
            elif method == "tools/list":
                reply({"tools":[{"name":n,"description":t["description"],"inputSchema":t["inputSchema"]} for n,t in TOOLS.items()]})
            elif method == "tools/call":
                name = req["params"]["name"]
                args = req["params"].get("arguments",{})
                fn   = DISPATCH.get(name)
                text = fn(args) if fn else f"Unknown tool: {name}"
                reply({"content":[{"type":"text","text":text}]})
            elif method == "notifications/initialized":
                pass
            else:
                reply(error=f"Method not found: {method}")
        except Exception as e:
            reply(error=f"Internal error: {e}\n{traceback.format_exc()}")


if __name__ == "__main__":
    main()

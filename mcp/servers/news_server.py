#!/usr/bin/env python3
"""
NexusFlow News MCP Server
==========================
Real-time news aggregator via free RSS feeds — no API key required.

Sources (all free, no auth):
  • Google News RSS  — search any topic + top headlines by category
  • BBC News         — world, tech, business, science sections
  • Hacker News      — front-page tech/startup stories
  • Ars Technica     — in-depth tech reporting
  • Reuters          — global news wire

Tools exposed:
  • search_news(query, max_items)         — keyword search via Google News RSS
  • get_top_headlines(category, max_items)— top stories by category
  • get_source_feed(source, max_items)    — named source feed
  • get_trending_topics(max_items)        — aggregate trends from all sources
  • get_news_summary(query, max_items)    — search + extract + summarise

Protocol: MCP stdio (JSON-RPC 2.0, newline-delimited).
Run:      python mcp_servers/news_server.py
"""

import json
import sys
import time
import traceback
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus, urlencode

# ── HTTP ───────────────────────────────────────────────────────────────────────
try:
    import requests
    _REQUESTS_OK = True
except ImportError:
    _REQUESTS_OK = False

# ── Strip HTML helper ──────────────────────────────────────────────────────────
class _HTMLStripper(HTMLParser):
    def __init__(self):
        super().__init__()
        self._parts: List[str] = []

    def handle_data(self, data: str):
        self._parts.append(data)

    @classmethod
    def strip(cls, html: str) -> str:
        s = cls()
        s.feed(html or "")
        return " ".join(s._parts).strip()


# ── RSS feed definitions ───────────────────────────────────────────────────────
FEEDS: Dict[str, Dict[str, str]] = {
    # Google News (supports ?q= search and topic tokens)
    "google_news_world":    "https://news.google.com/rss?topic=w&hl=en-US&gl=US&ceid=US:en",
    "google_news_tech":     "https://news.google.com/rss?topic=tc&hl=en-US&gl=US&ceid=US:en",
    "google_news_business": "https://news.google.com/rss?topic=b&hl=en-US&gl=US&ceid=US:en",
    "google_news_science":  "https://news.google.com/rss?topic=snc&hl=en-US&gl=US&ceid=US:en",
    "google_news_health":   "https://news.google.com/rss?topic=m&hl=en-US&gl=US&ceid=US:en",
    # BBC sections
    "bbc_world":            "https://feeds.bbci.co.uk/news/world/rss.xml",
    "bbc_tech":             "https://feeds.bbci.co.uk/news/technology/rss.xml",
    "bbc_business":         "https://feeds.bbci.co.uk/news/business/rss.xml",
    "bbc_science":          "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
    # Tech-focused
    "hackernews":           "https://hnrss.org/frontpage",
    "ars_technica":         "https://feeds.arstechnica.com/arstechnica/index",
    "techcrunch":           "https://techcrunch.com/feed/",
    # Finance
    "reuters_business":     "https://feeds.reuters.com/reuters/businessNews",
    "reuters_tech":         "https://feeds.reuters.com/reuters/technologyNews",
}

CATEGORY_FEEDS: Dict[str, List[str]] = {
    "general":   ["google_news_world", "bbc_world"],
    "tech":      ["google_news_tech", "bbc_tech", "hackernews", "ars_technica"],
    "business":  ["google_news_business", "bbc_business", "reuters_business"],
    "science":   ["google_news_science", "bbc_science"],
    "health":    ["google_news_health"],
    "startup":   ["hackernews", "techcrunch"],
    "finance":   ["reuters_business", "google_news_business"],
}

_REQUEST_TIMEOUT = 12   # seconds per feed fetch
_USER_AGENT = (
    "Mozilla/5.0 (compatible; NexusFlow/1.0; "
    "+https://github.com/swufe/nexusflow)"
)


# ── Feed fetcher ───────────────────────────────────────────────────────────────

def _fetch_rss(url: str, max_items: int = 10) -> List[Dict[str, str]]:
    """Fetch and parse an RSS/Atom feed, return list of article dicts."""
    if not _REQUESTS_OK:
        return [{"error": "requests library not available"}]

    headers = {
        "User-Agent":      _USER_AGENT,
        "Accept":          "application/rss+xml, application/xml, text/xml, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Cache-Control":   "no-cache",
    }

    try:
        resp = requests.get(url, headers=headers, timeout=_REQUEST_TIMEOUT)
        resp.raise_for_status()
        content = resp.content
    except requests.RequestException as e:
        return [{"error": f"HTTP error fetching {url}: {e}"}]

    try:
        root = ET.fromstring(content)
    except ET.ParseError as e:
        # Try stripping encoding declaration if any
        try:
            text = content.decode("utf-8", errors="replace")
            text = text.replace('<?xml version="1.0" encoding="UTF-8"?>', "")
            root = ET.fromstring(text.encode("utf-8"))
        except ET.ParseError:
            return [{"error": f"XML parse error: {e}"}]

    # Handle both RSS <item> and Atom <entry>
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    items = root.findall(".//item") or root.findall(".//atom:entry", ns)

    articles = []
    for item in items[:max_items]:
        def _t(tag: str) -> str:
            el = item.find(tag)
            if el is None:
                return ""
            return _HTMLStripper.strip(el.text or "")

        title       = _t("title") or _t("atom:title")
        link_el     = item.find("link")
        link        = ""
        if link_el is not None:
            link = (link_el.text or "").strip() or link_el.get("href", "")
        desc        = _t("description") or _t("atom:summary") or _t("atom:content")
        pub_date    = _t("pubDate") or _t("published") or _t("updated") or ""
        source_tag  = item.find("source")
        source_name = (source_tag.text if source_tag is not None else "") or ""

        if not title:
            continue

        articles.append({
            "title":   title[:200],
            "link":    link,
            "summary": desc[:400] if desc else "",
            "date":    pub_date[:50],
            "source":  source_name[:60],
        })

    return articles


def _google_news_search(query: str, max_items: int = 10) -> List[Dict[str, str]]:
    """Search Google News RSS for a query string."""
    q = quote_plus(query)
    url = f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
    return _fetch_rss(url, max_items)


def _format_articles(articles: List[Dict], source_label: str = "") -> str:
    """Format article list into readable plain text."""
    if not articles:
        return "No articles found."

    if len(articles) == 1 and "error" in articles[0]:
        return f"Feed error: {articles[0]['error']}"

    lines = []
    for i, a in enumerate(articles, 1):
        title  = a.get("title", "(no title)")
        link   = a.get("link", "")
        date   = a.get("date", "")
        src    = a.get("source", source_label) or source_label
        summ   = a.get("summary", "")

        header = f"{i}. {title}"
        if date:
            header += f"  [{date[:16]}]"
        if src:
            header += f"  — {src}"
        lines.append(header)
        if link:
            lines.append(f"   🔗 {link}")
        if summ:
            lines.append(f"   {summ[:250]}")
        lines.append("")

    return "\n".join(lines).strip()


# ── Tool implementations ───────────────────────────────────────────────────────

def search_news(query: str, max_items: int = 10) -> str:
    """
    Search recent news for a topic or keyword using Google News RSS.

    Args:
        query:     Search terms, e.g. "AI regulation" or "Fed interest rates"
        max_items: Number of articles to return (1-30, default 10)

    Returns:
        Numbered list of recent news articles with titles, dates, sources, and links.
    """
    max_items = min(max(1, int(max_items)), 30)
    articles  = _google_news_search(query, max_items)
    result    = _format_articles(articles, "Google News")
    return f"=== News search: '{query}' ({len(articles)} results) ===\n\n{result}"


def get_top_headlines(category: str = "general", max_items: int = 10) -> str:
    """
    Get top headlines for a category from multiple curated RSS sources.

    Args:
        category:  One of: general, tech, business, science, health, startup, finance
        max_items: Articles per source (1-15, default 10)

    Returns:
        Top stories grouped by source.
    """
    max_items = min(max(1, int(max_items)), 15)
    category  = category.lower().strip()
    feed_keys = CATEGORY_FEEDS.get(category, CATEGORY_FEEDS["general"])

    sections = []
    for key in feed_keys:
        url = FEEDS.get(key)
        if not url:
            continue
        articles = _fetch_rss(url, max_items)
        if articles and "error" not in articles[0]:
            label    = key.replace("_", " ").title()
            sections.append(f"--- {label} ---\n{_format_articles(articles, label)}")

    if not sections:
        return f"Could not fetch headlines for category '{category}'."

    return f"=== Top headlines: {category} ===\n\n" + "\n\n".join(sections)


def get_source_feed(source: str, max_items: int = 10) -> str:
    """
    Get latest articles from a named news source.

    Args:
        source:    One of: bbc_world, bbc_tech, bbc_business, bbc_science,
                   hackernews, ars_technica, techcrunch, reuters_business,
                   reuters_tech, google_news_world, google_news_tech,
                   google_news_business, google_news_science, google_news_health
        max_items: Number of articles (1-20, default 10)

    Returns:
        Latest articles from the requested source.
    """
    max_items   = min(max(1, int(max_items)), 20)
    source      = source.lower().strip().replace(" ", "_").replace("-", "_")
    url         = FEEDS.get(source)

    if not url:
        available = ", ".join(sorted(FEEDS.keys()))
        return f"Unknown source '{source}'. Available: {available}"

    articles  = _fetch_rss(url, max_items)
    label     = source.replace("_", " ").title()
    result    = _format_articles(articles, label)
    return f"=== {label} — latest {len(articles)} articles ===\n\n{result}"


def get_trending_topics(max_items: int = 5) -> str:
    """
    Identify trending topics by sampling top headlines from all major sources.
    Counts title word frequency to surface emerging stories.

    Args:
        max_items: Articles per source to sample (1-10, default 5)

    Returns:
        Trending keywords + representative headlines for each.
    """
    import re
    from collections import Counter

    max_items = min(max(1, int(max_items)), 10)

    # Sample a broad set of sources
    sample_feeds = [
        "google_news_world", "google_news_tech", "google_news_business",
        "bbc_world", "hackernews", "reuters_business",
    ]

    all_articles: List[Dict] = []
    for key in sample_feeds:
        url = FEEDS.get(key, "")
        if url:
            arts = _fetch_rss(url, max_items)
            for a in arts:
                if "error" not in a:
                    a["_feed"] = key
                    all_articles.append(a)

    if not all_articles:
        return "Could not fetch feeds for trending analysis."

    # Stopwords to exclude from frequency count
    STOP = {
        "the","a","an","in","of","to","and","for","on","is","are","at","by",
        "with","as","it","its","be","was","has","he","she","they","from","that",
        "this","not","but","or","so","if","had","have","will","been","which",
        "their","his","her","we","you","can","also","after","more","about","new",
        "over","into","out","up","says","said","s","–","—","|", "us","un","eu",
    }

    word_counts: Counter = Counter()
    word_to_articles:  Dict[str, List[str]] = {}

    for a in all_articles:
        title = a.get("title", "")
        words = re.findall(r"[A-Za-z]{3,}", title)
        seen  = set()
        for w in words:
            wl = w.lower()
            if wl in STOP or len(wl) < 4:
                continue
            word_counts[wl] += 1
            if wl not in seen:
                word_to_articles.setdefault(wl, []).append(title[:80])
                seen.add(wl)

    if not word_counts:
        return "No significant trending terms found."

    top = word_counts.most_common(15)
    lines = [f"=== Trending Topics ({len(all_articles)} articles sampled) ===\n"]
    for i, (word, count) in enumerate(top, 1):
        examples = word_to_articles.get(word, [])[:2]
        example_str = "; ".join(f'"{e}"' for e in examples)
        lines.append(f"{i:2}. {word.capitalize():20s}  ({count}×)  e.g. {example_str}")

    return "\n".join(lines)


def get_news_summary(query: str, max_items: int = 8) -> str:
    """
    Search news for a topic and return a structured digest with key points.
    Combines Google News search with BBC and HackerNews for breadth.

    Args:
        query:     Topic to research, e.g. "OpenAI GPT-5" or "China economy 2025"
        max_items: Articles to include (1-20, default 8)

    Returns:
        Structured news digest: total count, date range, titles with sources,
        key entities mentioned, and suggested follow-up searches.
    """
    import re
    from collections import Counter

    max_items = min(max(1, int(max_items)), 20)

    # Primary: Google News search
    articles = _google_news_search(query, max_items)
    # Supplement with BBC search
    bbc_q    = quote_plus(query)
    bbc_url  = f"https://feeds.bbci.co.uk/news/rss.xml?limit=10"
    bbc_arts = _fetch_rss(bbc_url, 5)

    combined = [a for a in articles if "error" not in a]
    combined += [a for a in bbc_arts if "error" not in a
                 and query.lower() in (a.get("title","") + a.get("summary","")).lower()]
    combined = combined[:max_items]

    if not combined:
        return f"No recent news found for '{query}'."

    # Date range
    dates = [a["date"][:10] for a in combined if a.get("date")]
    date_range = f"{min(dates)} → {max(dates)}" if dates else "unknown"

    # Entity extraction (capitalized words/phrases, crude NER)
    entity_counts: Counter = Counter()
    for a in combined:
        text   = (a.get("title","") + " " + a.get("summary",""))
        caps   = re.findall(r'\b[A-Z][a-z]{2,}(?:\s[A-Z][a-z]{2,})*\b', text)
        for e in caps:
            if e.lower() not in {"the","and","for","that","with","this","from"}:
                entity_counts[e] += 1

    top_entities = [e for e, _ in entity_counts.most_common(8)]

    lines = [
        f"=== News Digest: '{query}' ===",
        f"Articles found : {len(combined)}",
        f"Date range     : {date_range}",
        f"Key entities   : {', '.join(top_entities) or 'n/a'}",
        "",
        "── Headlines ──────────────────────────────────────────",
    ]

    for i, a in enumerate(combined, 1):
        src   = a.get("source","") or "unknown"
        date  = a.get("date","")[:10]
        lines.append(f"{i:2}. [{date}] {a['title'][:120]}  — {src}")
        if a.get("link"):
            lines.append(f"     🔗 {a['link']}")
        if a.get("summary"):
            lines.append(f"     {a['summary'][:200]}")

    # Suggest follow-ups
    if top_entities:
        follow = " OR ".join(f'"{e}"' for e in top_entities[:3])
        lines += ["", f"── Suggested follow-up search: {follow}"]

    return "\n".join(lines)


# ── MCP JSON-RPC 2.0 stdio server ─────────────────────────────────────────────

TOOL_REGISTRY = {
    "search_news":       {
        "fn": search_news,
        "description": (
            "Search recent news articles by keyword/topic using Google News RSS. "
            "Returns titles, dates, sources, links, and summaries. "
            "Use for any topic like 'AI regulation', 'Federal Reserve', 'TSMC earnings', etc."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query":     {"type": "string",  "description": "Search terms, e.g. 'OpenAI GPT-5 release'"},
                "max_items": {"type": "integer", "description": "Number of articles to return (1-30)", "default": 10},
            },
            "required": ["query"],
        },
    },
    "get_top_headlines": {
        "fn": get_top_headlines,
        "description": (
            "Get current top headlines from curated multi-source RSS feeds. "
            "Categories: general, tech, business, science, health, startup, finance. "
            "Aggregates BBC, Google News, HackerNews, Ars Technica, Reuters."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": "Category: general | tech | business | science | health | startup | finance",
                    "default": "general",
                },
                "max_items": {"type": "integer", "description": "Articles per source (1-15)", "default": 10},
            },
            "required": [],
        },
    },
    "get_source_feed":   {
        "fn": get_source_feed,
        "description": (
            "Fetch latest articles from a specific named source. "
            "Sources: bbc_world, bbc_tech, bbc_business, bbc_science, "
            "hackernews, ars_technica, techcrunch, reuters_business, reuters_tech, "
            "google_news_world, google_news_tech, google_news_business."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "source":    {"type": "string",  "description": "Source name, e.g. 'bbc_tech' or 'hackernews'"},
                "max_items": {"type": "integer", "description": "Number of articles (1-20)", "default": 10},
            },
            "required": ["source"],
        },
    },
    "get_trending_topics": {
        "fn": get_trending_topics,
        "description": (
            "Identify trending topics by sampling top headlines from all sources. "
            "Returns ranked keywords with frequency counts and representative headlines. "
            "Useful for discovering what's in the news right now without a specific query."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "max_items": {"type": "integer", "description": "Articles per source to sample (1-10)", "default": 5},
            },
            "required": [],
        },
    },
    "get_news_summary":  {
        "fn": get_news_summary,
        "description": (
            "Deep news digest for a topic: searches Google News + BBC, extracts key entities, "
            "returns structured summary with headline list, date range, entities, and follow-up queries. "
            "Best for research tasks needing a full picture of a topic."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query":     {"type": "string",  "description": "Topic to research"},
                "max_items": {"type": "integer", "description": "Articles to include (1-20)", "default": 8},
            },
            "required": ["query"],
        },
    },
}


def _send(obj: Any):
    """Write a JSON-RPC object to stdout and flush."""
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _handle(msg: Dict) -> Optional[Dict]:
    """Dispatch a single JSON-RPC message, return response or None (for notifications)."""
    msg_id  = msg.get("id")
    method  = msg.get("method", "")
    params  = msg.get("params", {})

    # ── Notifications (no id, no response) ────────────────────────────────────
    if msg_id is None:
        return None

    # ── initialize ─────────────────────────────────────────────────────────────
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id":      msg_id,
            "result":  {
                "protocolVersion": "2024-11-05",
                "capabilities":    {"tools": {}},
                "serverInfo":      {"name": "nexus-news-mcp", "version": "1.0.0"},
            },
        }

    # ── tools/list ─────────────────────────────────────────────────────────────
    if method == "tools/list":
        tools = []
        for name, meta in TOOL_REGISTRY.items():
            tools.append({
                "name":        name,
                "description": meta["description"],
                "inputSchema": meta["inputSchema"],
            })
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": tools}}

    # ── tools/call ─────────────────────────────────────────────────────────────
    if method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments", {})

        if tool_name not in TOOL_REGISTRY:
            return {
                "jsonrpc": "2.0",
                "id":      msg_id,
                "error":   {"code": -32601, "message": f"Unknown tool: {tool_name}"},
            }

        try:
            fn     = TOOL_REGISTRY[tool_name]["fn"]
            result = fn(**tool_args)
            return {
                "jsonrpc": "2.0",
                "id":      msg_id,
                "result":  {
                    "content": [{"type": "text", "text": str(result)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            tb = traceback.format_exc()
            return {
                "jsonrpc": "2.0",
                "id":      msg_id,
                "result":  {
                    "content": [{"type": "text", "text": f"Tool error: {exc}\n{tb}"}],
                    "isError": True,
                },
            }

    # ── Unknown method ──────────────────────────────────────────────────────────
    return {
        "jsonrpc": "2.0",
        "id":      msg_id,
        "error":   {"code": -32601, "message": f"Method not found: {method}"},
    }


def main():
    """Main stdio loop — read JSON-RPC messages line by line from stdin."""
    # Force UTF-8 on Windows where stdout may default to cp1252
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stdin.reconfigure(encoding="utf-8")
        except Exception:
            pass

    for raw_line in sys.stdin:
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        try:
            msg      = json.loads(raw_line)
            response = _handle(msg)
            if response is not None:
                _send(response)
        except json.JSONDecodeError as e:
            _send({
                "jsonrpc": "2.0",
                "id":      None,
                "error":   {"code": -32700, "message": f"Parse error: {e}"},
            })
        except Exception as e:
            _send({
                "jsonrpc": "2.0",
                "id":      None,
                "error":   {"code": -32603, "message": f"Internal error: {e}"},
            })


if __name__ == "__main__":
    main()

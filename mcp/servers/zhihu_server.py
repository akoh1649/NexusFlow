#!/usr/bin/env python3
"""
NexusFlow Tech Community MCP Server
======================================
Developer and tech community content — no API key required.

Sources (all free, public RSS/APIs):
  • Hacker News API     — top stories, best stories, new stories, comments
  • Dev.to API          — developer blog posts, trending articles
  • GitHub Trending     — trending repositories by language/period
  • Reddit RSS          — r/programming, r/MachineLearning, r/webdev, etc.
  • Stack Overflow      — unanswered hot questions by tag

Tools:
  • get_hackernews(type, max)           — top/best/new HN stories
  • get_hackernews_story(story_id)      — full story + top comments
  • get_devto_articles(tag, max)        — Dev.to articles by tag
  • get_github_trending(language, period) — trending repos
  • get_reddit_posts(subreddit, max)    — subreddit posts via RSS
  • search_stackoverflow(query, tag)    — Stack Overflow questions

Protocol: MCP stdio (JSON-RPC 2.0, newline-delimited).
"""

import json, sys, traceback, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone


HEADERS = {
    "User-Agent": "NexusFlow/1.0 (tech community reader)",
    "Accept": "application/json, text/html, text/xml;q=0.9",
}


def _get(url: str, timeout: int = 12, accept_json: bool = True) -> dict | str:
    h = dict(HEADERS)
    if not accept_json:
        h["Accept"] = "text/html,application/xhtml+xml"
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read().decode("utf-8")
        ct = r.headers.get("Content-Type","")
        if "json" in ct:
            return json.loads(data)
        return data


def _ago(ts: int) -> str:
    try:
        delta = int(datetime.now(timezone.utc).timestamp()) - ts
        if delta < 3600: return f"{delta//60}m ago"
        if delta < 86400: return f"{delta//3600}h ago"
        return f"{delta//86400}d ago"
    except Exception:
        return ""


# ── Hacker News ───────────────────────────────────────────────────────────────

def get_hackernews(story_type: str = "top", max_results: int = 10) -> str:
    types = {"top":"topstories","best":"beststories","new":"newstories","ask":"askstories","show":"showstories"}
    endpoint = types.get(story_type.lower(), "topstories")
    try:
        ids   = _get(f"https://hacker-news.firebaseio.com/v0/{endpoint}.json")
        items = ids[:max_results]
        lines = [f"Hacker News {story_type.title()} Stories\n"]
        for i, sid in enumerate(items, 1):
            try:
                story = _get(f"https://hacker-news.firebaseio.com/v0/item/{sid}.json")
                title  = story.get("title","")
                url    = story.get("url","") or f"https://news.ycombinator.com/item?id={sid}"
                score  = story.get("score",0)
                comms  = story.get("descendants",0)
                by     = story.get("by","")
                time_  = _ago(story.get("time",0))
                lines.append(f"[{i}] {title}")
                lines.append(f"    ▲{score} · {comms} comments · by {by} · {time_}")
                lines.append(f"    {url}\n")
            except Exception:
                continue
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


def get_hackernews_story(story_id: int) -> str:
    try:
        story    = _get(f"https://hacker-news.firebaseio.com/v0/item/{story_id}.json")
        title    = story.get("title","")
        url      = story.get("url","") or f"https://news.ycombinator.com/item?id={story_id}"
        score    = story.get("score",0)
        by       = story.get("by","")
        text     = story.get("text","") or ""
        comm_ids = story.get("kids",[])[:5]
        lines = [f"# {title}", f"Score: ▲{score}  by: {by}", f"URL: {url}"]
        if text:
            import re
            lines.append(f"\n{re.sub('<[^>]+>',' ',text).strip()[:800]}")
        if comm_ids:
            lines.append("\nTop comments:")
            for cid in comm_ids:
                try:
                    c = _get(f"https://hacker-news.firebaseio.com/v0/item/{cid}.json")
                    if c.get("deleted") or c.get("dead"):
                        continue
                    import re
                    comment_text = re.sub("<[^>]+>"," ", c.get("text","")).strip()[:400]
                    lines.append(f"\n  [{c.get('by','')}]: {comment_text}")
                except Exception:
                    continue
        return "\n".join(lines)
    except Exception as e:
        return f"Error fetching story {story_id}: {e}"


# ── Dev.to ────────────────────────────────────────────────────────────────────

def get_devto_articles(tag: str = "programming", max_results: int = 5) -> str:
    url = f"https://dev.to/api/articles?tag={urllib.parse.quote(tag)}&per_page={max_results}&top=1"
    try:
        articles = _get(url)
        if not articles:
            return f"No Dev.to articles found for tag '{tag}'."
        lines = [f"Dev.to articles tagged #{tag}\n"]
        for i, a in enumerate(articles, 1):
            lines.append(f"[{i}] {a.get('title','')}")
            lines.append(f"    by {a.get('user',{}).get('name','')} · "
                         f"❤️ {a.get('positive_reactions_count',0)} · "
                         f"💬 {a.get('comments_count',0)}")
            if a.get("description"):
                lines.append(f"    {a['description'][:200]}")
            lines.append(f"    https://dev.to{a.get('path','')}\n")
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


# ── GitHub Trending ────────────────────────────────────────────────────────────

def get_github_trending(language: str = "", period: str = "daily") -> str:
    lang_param = f"&l={urllib.parse.quote(language)}" if language else ""
    url = f"https://github.com/trending{'/'+urllib.parse.quote(language) if language else ''}?since={period}"
    try:
        import re
        html = _get(url, accept_json=False)
        repos = re.findall(
            r'<h2[^>]*class="h3[^"]*"[^>]*>\s*<a[^>]+href="/([^"]+)"[^>]*>.*?</a>',
            html, re.DOTALL
        )[:10]
        stars = re.findall(r'aria-label="(\d[\d,]*) users starred', html)
        langs = re.findall(r'<span itemprop="programmingLanguage"[^>]*>([^<]+)</span>', html)
        descs = re.findall(r'<p class="col-9[^"]*"[^>]*>\s*(.*?)\s*</p>', html)
        if not repos:
            return "Could not parse GitHub trending. Try github.com/trending directly."
        lines = [f"GitHub Trending ({period}{' · '+language if language else ''})\n"]
        for i, repo in enumerate(repos[:10], 1):
            s = stars[i-1].replace(",","") if i-1 < len(stars) else "?"
            l = langs[i-1].strip() if i-1 < len(langs) else ""
            d = descs[i-1].strip()[:100] if i-1 < len(descs) else ""
            lines.append(f"[{i}] {repo}  ⭐{s}  {l}")
            if d:
                lines.append(f"    {d}")
            lines.append(f"    https://github.com/{repo}\n")
        return "\n".join(lines)
    except Exception as e:
        return f"Error fetching GitHub trending: {e}"


# ── Reddit RSS ─────────────────────────────────────────────────────────────────

def get_reddit_posts(subreddit: str = "programming", max_results: int = 5) -> str:
    url = f"https://www.reddit.com/r/{urllib.parse.quote(subreddit)}/.rss?limit={max_results}"
    try:
        xml_text = _get(url, accept_json=False)
        root = ET.fromstring(xml_text)
        ns   = {"atom": "http://www.w3.org/2005/Atom"}
        entries = root.findall("atom:entry", ns)
        if not entries:
            return f"No posts found in r/{subreddit}."
        lines = [f"r/{subreddit} — recent posts\n"]
        for i, e in enumerate(entries[:max_results], 1):
            title   = e.findtext("atom:title", "", ns)
            link    = e.find("atom:link", ns)
            link    = link.get("href","") if link is not None else ""
            updated = e.findtext("atom:updated","",ns)[:10]
            author  = e.find("{http://www.w3.org/2005/Atom}author")
            author  = author.findtext("{http://www.w3.org/2005/Atom}name","") if author else ""
            lines.append(f"[{i}] {title}  ({updated})")
            if author:
                lines.append(f"    by u/{author}")
            lines.append(f"    {link}\n")
        return "\n".join(lines)
    except Exception as e:
        return f"Error fetching r/{subreddit}: {e}"


# ── Stack Overflow ─────────────────────────────────────────────────────────────

def search_stackoverflow(query: str = "", tag: str = "python") -> str:
    params = {
        "site": "stackoverflow",
        "order": "desc",
        "sort": "hot",
        "pagesize": "5",
        "tagged": tag,
    }
    if query:
        params["intitle"] = query
    url = f"https://api.stackexchange.com/2.3/questions?{urllib.parse.urlencode(params)}"
    try:
        import gzip, io
        req = urllib.request.Request(url, headers={"Accept-Encoding": "gzip"})
        with urllib.request.urlopen(req, timeout=12) as r:
            raw = r.read()
            try:
                data = json.loads(gzip.decompress(raw).decode("utf-8"))
            except Exception:
                data = json.loads(raw.decode("utf-8"))
        items = data.get("items", [])
        if not items:
            return f"No Stack Overflow questions found for tag '{tag}'" + (f" and query '{query}'" if query else "") + "."
        lines = [f"Stack Overflow — tag: #{tag}" + (f" · query: {query}" if query else "") + "\n"]
        for i, q in enumerate(items, 1):
            title      = q.get("title","")
            ans_count  = q.get("answer_count",0)
            score      = q.get("score",0)
            answered   = "✓" if q.get("is_answered") else "○"
            link       = q.get("link","")
            lines.append(f"[{i}] {answered} {title}")
            lines.append(f"    ▲{score} · {ans_count} answers · {link}\n")
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


TOOLS = {
    "get_hackernews":       {"description":"Get Hacker News top/best/new/ask/show stories. Free, no API key.","inputSchema":{"type":"object","properties":{"type":{"type":"string","description":"Story type: top, best, new, ask, show (default: top)"},"max_results":{"type":"integer","description":"Max stories (default 10)"}},"required":[]}},
    "get_hackernews_story": {"description":"Get full details and top comments for a Hacker News story by ID.","inputSchema":{"type":"object","properties":{"story_id":{"type":"integer","description":"HN story ID"}},"required":["story_id"]}},
    "get_devto_articles":   {"description":"Get trending Dev.to articles by tag (e.g. python, javascript, ai, webdev).","inputSchema":{"type":"object","properties":{"tag":{"type":"string","description":"Tag to search (default: programming)"},"max_results":{"type":"integer","description":"Max articles (default 5)"}},"required":[]}},
    "get_github_trending":  {"description":"Get GitHub trending repositories. Optionally filter by programming language.","inputSchema":{"type":"object","properties":{"language":{"type":"string","description":"Programming language filter (optional, e.g. python, javascript)"},"period":{"type":"string","description":"Period: daily, weekly, monthly (default: daily)"}},"required":[]}},
    "get_reddit_posts":     {"description":"Get recent posts from any subreddit via RSS. No API key required.","inputSchema":{"type":"object","properties":{"subreddit":{"type":"string","description":"Subreddit name (default: programming)"},"max_results":{"type":"integer","description":"Max posts (default 5)"}},"required":[]}},
    "search_stackoverflow": {"description":"Search Stack Overflow questions by tag and optional keyword.","inputSchema":{"type":"object","properties":{"query":{"type":"string","description":"Title keyword search (optional)"},"tag":{"type":"string","description":"Stack Overflow tag (default: python)"}},"required":[]}},
}

DISPATCH = {
    "get_hackernews":       lambda a: get_hackernews(a.get("type","top"), int(a.get("max_results",10))),
    "get_hackernews_story": lambda a: get_hackernews_story(int(a["story_id"])),
    "get_devto_articles":   lambda a: get_devto_articles(a.get("tag","programming"), int(a.get("max_results",5))),
    "get_github_trending":  lambda a: get_github_trending(a.get("language",""), a.get("period","daily")),
    "get_reddit_posts":     lambda a: get_reddit_posts(a.get("subreddit","programming"), int(a.get("max_results",5))),
    "search_stackoverflow": lambda a: search_stackoverflow(a.get("query",""), a.get("tag","python")),
}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line: continue
        try: req = json.loads(line)
        except json.JSONDecodeError: continue
        rid, method = req.get("id"), req.get("method","")
        def reply(result=None, error=None):
            obj = {"jsonrpc":"2.0","id":rid}
            if error: obj["error"] = {"code":-32000,"message":error}
            else: obj["result"] = result
            sys.stdout.write(json.dumps(obj)+"\n"); sys.stdout.flush()
        try:
            if method == "initialize":
                reply({"protocolVersion":"2024-11-05","serverInfo":{"name":"nexusflow-tech-community","version":"1.0"},"capabilities":{"tools":{}}})
            elif method == "tools/list":
                reply({"tools":[{"name":n,"description":t["description"],"inputSchema":t["inputSchema"]} for n,t in TOOLS.items()]})
            elif method == "tools/call":
                name = req["params"]["name"]
                args = req["params"].get("arguments",{})
                fn = DISPATCH.get(name)
                text = fn(args) if fn else f"Unknown tool: {name}"
                reply({"content":[{"type":"text","text":text}]})
            elif method == "notifications/initialized": pass
            else: reply(error=f"Method not found: {method}")
        except Exception as e:
            reply(error=f"Internal error: {e}\n{traceback.format_exc()}")

if __name__ == "__main__":
    main()

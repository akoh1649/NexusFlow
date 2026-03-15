#!/usr/bin/env python3
"""
NexusFlow Academic Papers MCP Server
======================================
Free academic paper search — no API key required.

Sources:
  • Semantic Scholar API   — 200M+ papers, free, highly reliable
  • arXiv export API       — preprints across CS, Physics, Math, Biology, etc.
  • CrossRef               — peer-reviewed DOI metadata

Tools:
  • search_papers(query, max, year_from)    — multi-source paper search
  • get_paper(paper_id)                     — full metadata by Semantic Scholar / arXiv ID
  • get_recent_papers(category, max)        — latest arXiv papers by category
  • search_authors(name, max)               — author search via Semantic Scholar
  • get_citations(paper_id, max)            — papers that cite this paper
  • list_arxiv_categories()                 — all arXiv subject categories

Protocol: MCP stdio (JSON-RPC 2.0, newline-delimited).
"""

import json, sys, traceback, urllib.parse, urllib.request, re, time
import xml.etree.ElementTree as ET


HEADERS = {
    "User-Agent": "NexusFlow/1.0 (academic research tool; contact@nexusflow.ai)",
    "Accept": "application/json",
}


def _get(url: str, timeout: int = 15) -> dict | list | str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read().decode("utf-8")
        ct = r.headers.get("Content-Type", "")
        if "json" in ct:
            return json.loads(data)
        return data


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


# ── Semantic Scholar ──────────────────────────────────────────────────────────

def _ss_search(query: str, max_results: int, year_from: int = 0) -> list[dict]:
    fields = "title,authors,year,abstract,externalIds,url,citationCount,venue"
    url = (f"https://api.semanticscholar.org/graph/v1/paper/search"
           f"?query={urllib.parse.quote_plus(query)}"
           f"&limit={max_results}&fields={fields}")
    if year_from:
        url += f"&year={year_from}-"
    try:
        data = _get(url)
        return data.get("data", [])
    except Exception:
        return []


def _ss_paper(paper_id: str) -> dict:
    fields = "title,authors,year,abstract,externalIds,url,citationCount,venue,references"
    url = f"https://api.semanticscholar.org/graph/v1/paper/{paper_id}?fields={fields}"
    try:
        return _get(url)
    except Exception:
        return {}


# ── arXiv XML API ─────────────────────────────────────────────────────────────

def _arxiv_search(query: str, max_results: int, category: str = "") -> list[dict]:
    q = f"all:{query}"
    if category:
        q = f"cat:{category} AND {q}"
    url = (f"https://export.arxiv.org/api/query?search_query={urllib.parse.quote_plus(q)}"
           f"&start=0&max_results={max_results}&sortBy=submittedDate&sortOrder=descending")
    try:
        xml_text = _get(url)
        root = ET.fromstring(xml_text)
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        papers = []
        for entry in root.findall("atom:entry", ns):
            arxiv_id = entry.findtext("atom:id", "", ns).split("/abs/")[-1]
            papers.append({
                "paperId":      f"arXiv:{arxiv_id}",
                "title":        _clean(entry.findtext("atom:title", "", ns)),
                "abstract":     _clean(entry.findtext("atom:summary", "", ns)),
                "year":         entry.findtext("atom:published", "", ns)[:4],
                "authors":      [{"name": a.findtext("atom:name","",ns)} for a in entry.findall("atom:author",ns)],
                "url":          f"https://arxiv.org/abs/{arxiv_id}",
                "externalIds":  {"ArXiv": arxiv_id},
                "source":       "arXiv",
            })
        return papers
    except Exception:
        return []


def _arxiv_category(category: str, max_results: int) -> list[dict]:
    url = (f"https://export.arxiv.org/api/query?search_query=cat:{category}"
           f"&start=0&max_results={max_results}&sortBy=submittedDate&sortOrder=descending")
    try:
        xml_text = _get(url)
        root = ET.fromstring(xml_text)
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        papers = []
        for entry in root.findall("atom:entry", ns):
            arxiv_id = entry.findtext("atom:id","",ns).split("/abs/")[-1]
            papers.append({
                "paperId": f"arXiv:{arxiv_id}",
                "title":   _clean(entry.findtext("atom:title","",ns)),
                "abstract":_clean(entry.findtext("atom:summary","",ns))[:400],
                "year":    entry.findtext("atom:published","",ns)[:4],
                "authors": [a.findtext("atom:name","",ns) for a in entry.findall("atom:author",ns)][:3],
                "url":     f"https://arxiv.org/abs/{arxiv_id}",
            })
        return papers
    except Exception:
        return []


# ── Formatting helpers ────────────────────────────────────────────────────────

def _fmt_paper(p: dict) -> str:
    authors = p.get("authors", [])
    if authors and isinstance(authors[0], dict):
        author_str = ", ".join(a.get("name","") for a in authors[:5])
    else:
        author_str = ", ".join(str(a) for a in authors[:5])
    if len(authors) > 5:
        author_str += f" (+{len(authors)-5} more)"

    eids   = p.get("externalIds", {})
    arxiv  = eids.get("ArXiv","")
    doi    = eids.get("DOI","")
    venue  = p.get("venue","") or p.get("source","")
    cites  = p.get("citationCount","")
    url    = p.get("url","")
    if arxiv and not url:
        url = f"https://arxiv.org/abs/{arxiv}"

    lines = [
        f"Title: {p.get('title','')}",
        f"Authors: {author_str}",
        f"Year: {p.get('year','')}",
    ]
    if venue:
        lines.append(f"Venue: {venue}")
    if cites:
        lines.append(f"Citations: {cites}")
    if arxiv:
        lines.append(f"arXiv: {arxiv}")
    if doi:
        lines.append(f"DOI: {doi}")
    if url:
        lines.append(f"URL: {url}")
    abstract = p.get("abstract","")
    if abstract:
        lines.append(f"Abstract: {abstract[:500]}")
    return "\n".join(lines)


# ── Tool functions ────────────────────────────────────────────────────────────

def search_papers(query: str, max_results: int = 5, year_from: int = 0) -> str:
    ss = _ss_search(query, max_results, year_from)
    arxiv = []
    if len(ss) < max_results:
        arxiv = _arxiv_search(query, max_results - len(ss))
    papers = ss + arxiv
    if not papers:
        return "No papers found."
    lines = [f"Papers matching: {query}\n"]
    for i, p in enumerate(papers[:max_results], 1):
        lines.append(f"[{i}] {_fmt_paper(p)}")
        lines.append("")
    return "\n".join(lines)


def get_paper(paper_id: str) -> str:
    if paper_id.lower().startswith("arxiv:"):
        arxiv_id = paper_id[6:]
        url = f"https://export.arxiv.org/abs/{arxiv_id}"
        # Use Semantic Scholar to look up by arXiv ID
        paper = _ss_paper(f"arXiv:{arxiv_id}")
    else:
        paper = _ss_paper(paper_id)
    if not paper or "title" not in paper:
        return f"Paper '{paper_id}' not found."
    return _fmt_paper(paper)


def get_recent_papers(category: str = "cs.AI", max_results: int = 5) -> str:
    papers = _arxiv_category(category, max_results)
    if not papers:
        return f"No recent papers found in category '{category}'."
    lines = [f"Recent arXiv papers in {category}:\n"]
    for i, p in enumerate(papers, 1):
        authors = ", ".join(p.get("authors",[]))[:60]
        lines.append(f"[{i}] {p.get('title','')}  ({p.get('year','')})")
        lines.append(f"    Authors: {authors}")
        lines.append(f"    {p.get('abstract','')}...")
        lines.append(f"    {p.get('url','')}\n")
    return "\n".join(lines)


def search_authors(name: str, max_results: int = 5) -> str:
    url = (f"https://api.semanticscholar.org/graph/v1/author/search"
           f"?query={urllib.parse.quote_plus(name)}&limit={max_results}"
           f"&fields=name,affiliations,paperCount,citationCount,hIndex")
    try:
        data = _get(url)
        authors = data.get("data",[])
        if not authors:
            return "No authors found."
        lines = [f"Authors matching: {name}\n"]
        for i, a in enumerate(authors, 1):
            affs = ", ".join(a.get("affiliations",[]))
            lines.append(f"[{i}] {a.get('name','')}  (ID: {a.get('authorId','')})")
            if affs:
                lines.append(f"    Affiliation: {affs}")
            lines.append(f"    Papers: {a.get('paperCount',0)}  |  "
                         f"Citations: {a.get('citationCount',0)}  |  "
                         f"h-index: {a.get('hIndex',0)}")
            lines.append(f"    https://www.semanticscholar.org/author/{a.get('authorId','')}")
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


def get_citations(paper_id: str, max_results: int = 5) -> str:
    url = (f"https://api.semanticscholar.org/graph/v1/paper/{paper_id}/citations"
           f"?limit={max_results}&fields=title,authors,year,url")
    try:
        data = _get(url)
        cites = data.get("data",[])
        if not cites:
            return "No citations found or paper not indexed."
        lines = [f"Papers citing {paper_id}:\n"]
        for i, c in enumerate(cites, 1):
            p = c.get("citingPaper",{})
            authors = ", ".join(a.get("name","") for a in p.get("authors",[])[:3])
            lines.append(f"[{i}] {p.get('title','')}  ({p.get('year','')})")
            lines.append(f"    Authors: {authors}")
            lines.append(f"    {p.get('url','')}")
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


def list_arxiv_categories() -> str:
    cats = {
        "cs.AI":  "Artificial Intelligence",
        "cs.CL":  "Computation and Language (NLP)",
        "cs.CV":  "Computer Vision",
        "cs.LG":  "Machine Learning",
        "cs.RO":  "Robotics",
        "cs.SE":  "Software Engineering",
        "cs.CR":  "Cryptography and Security",
        "cs.DB":  "Databases",
        "cs.NE":  "Neural and Evolutionary Computing",
        "stat.ML":"Statistics — Machine Learning",
        "math.OC":"Optimization and Control",
        "physics.data-an": "Data Analysis (Physics)",
        "q-bio.GN": "Genomics",
        "econ.EM": "Econometrics",
        "quant-ph": "Quantum Physics",
    }
    lines = ["arXiv subject categories (use with get_recent_papers):\n"]
    for code, name in cats.items():
        lines.append(f"  {code:25s} — {name}")
    lines.append("\nFull list: https://arxiv.org/category_taxonomy")
    return "\n".join(lines)


# ── MCP plumbing ──────────────────────────────────────────────────────────────

TOOLS = {
    "search_papers":        {"description":"Search academic papers via Semantic Scholar (200M+ papers) and arXiv. No API key required.","inputSchema":{"type":"object","properties":{"query":{"type":"string","description":"Search query (title, keywords, author name)"},"max_results":{"type":"integer","description":"Max results (default 5)"},"year_from":{"type":"integer","description":"Filter from this year (0 = no filter)"}},"required":["query"]}},
    "get_paper":            {"description":"Get full metadata for a paper by its Semantic Scholar ID or arXiv ID (e.g. 'arXiv:2305.10601').","inputSchema":{"type":"object","properties":{"paper_id":{"type":"string","description":"Semantic Scholar paper ID or arXiv:XXXX.XXXXX"}},"required":["paper_id"]}},
    "get_recent_papers":    {"description":"Get the latest preprints from an arXiv category (e.g. cs.AI, cs.LG). No API key required.","inputSchema":{"type":"object","properties":{"category":{"type":"string","description":"arXiv category code (default: cs.AI)"},"max_results":{"type":"integer","description":"Max results (default 5)"}},"required":[]}},
    "search_authors":       {"description":"Search researchers by name via Semantic Scholar. Returns paper count, citations, and h-index.","inputSchema":{"type":"object","properties":{"name":{"type":"string","description":"Author name"},"max_results":{"type":"integer","description":"Max results (default 5)"}},"required":["name"]}},
    "get_citations":        {"description":"Get papers that cite a given paper (by Semantic Scholar ID).","inputSchema":{"type":"object","properties":{"paper_id":{"type":"string","description":"Semantic Scholar paper ID"},"max_results":{"type":"integer","description":"Max citations (default 5)"}},"required":["paper_id"]}},
    "list_arxiv_categories":{"description":"List available arXiv subject category codes for use with get_recent_papers.","inputSchema":{"type":"object","properties":{},"required":[]}},
}

DISPATCH = {
    "search_papers":        lambda a: search_papers(a["query"], int(a.get("max_results",5)), int(a.get("year_from",0))),
    "get_paper":            lambda a: get_paper(a["paper_id"]),
    "get_recent_papers":    lambda a: get_recent_papers(a.get("category","cs.AI"), int(a.get("max_results",5))),
    "search_authors":       lambda a: search_authors(a["name"], int(a.get("max_results",5))),
    "get_citations":        lambda a: get_citations(a["paper_id"], int(a.get("max_results",5))),
    "list_arxiv_categories":lambda a: list_arxiv_categories(),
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
                reply({"protocolVersion":"2024-11-05","serverInfo":{"name":"nexusflow-arxiv","version":"1.0"},"capabilities":{"tools":{}}})
            elif method == "tools/list":
                reply({"tools":[{"name":n,"description":t["description"],"inputSchema":t["inputSchema"]} for n,t in TOOLS.items()]})
            elif method == "tools/call":
                name = req["params"]["name"]
                args = req["params"].get("arguments",{})
                fn   = DISPATCH.get(name)
                text = fn(args) if fn else f"Unknown tool: {name}"
                reply({"content":[{"type":"text","text":text}]})
            elif method == "notifications/initialized": pass
            else: reply(error=f"Method not found: {method}")
        except Exception as e:
            reply(error=f"Internal error: {e}\n{traceback.format_exc()}")

if __name__ == "__main__":
    main()

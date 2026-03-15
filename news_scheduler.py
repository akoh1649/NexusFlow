#!/usr/bin/env python3
"""
news_scheduler.py — NexusFlow 新闻聚合定时任务
================================================
每小时自动采集全球 + 中国新闻，生成 Top-100 Markdown 报告。

用法:
    python news_scheduler.py            # 立即运行一次，然后每小时重复
    python news_scheduler.py --once     # 只运行一次，不循环
    python news_scheduler.py --interval 30   # 每 30 分钟运行一次

输出:
    WorkDatabase/news_reports/news_report_YYYYMMDD_HHMM.md
    WorkDatabase/news_reports/news_data_YYYYMMDD_HHMM.json
    WorkDatabase/news_reports/latest_report.md   (始终指向最新报告)

API Keys（可选，不设置则使用免费 RSS）:
    在项目根目录 .env 文件中添加：
    NEWS_API_KEY=your_newsapi_key      # https://newsapi.org/register
    GNEWS_API_KEY=your_gnews_key       # https://gnews.io/
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

# ── Load .env if present ──────────────────────────────────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ── Configuration ─────────────────────────────────────────────────────────────

OUTPUT_DIR = Path("WorkDatabase/news_reports")

RSS_SOURCES = {
    # International
    "BBC World":       "https://feeds.bbci.co.uk/news/world/rss.xml",
    "Reuters Top":     "https://feeds.reuters.com/reuters/topNews",
    "AP Top News":     "https://rsshub.app/apnews/topics/apf-topnews",
    "CNN World":       "https://rss.cnn.com/rss/edition_world.rss",
    "Al Jazeera":      "https://www.aljazeera.com/xml/rss/all.xml",
    "The Guardian":    "https://www.theguardian.com/world/rss",
    "DW News":         "https://rss.dw.com/rss/rss-en-world",
    "France24":        "https://www.france24.com/en/rss",
    # Chinese media
    "新华社 国内":      "https://www.xinhuanet.com/rss/news.xml",
    "新华社 国际":      "https://www.xinhuanet.com/rss/world.xml",
    "China Daily":     "https://www.chinadaily.com.cn/rss/cn_rss.xml",
    "人民网 国际":      "https://world.people.com.cn/rss/world.xml",
    "CGTN":            "https://www.cgtn.com/subscribe/rss/section/world.xml",
    "Global Times":    "https://www.globaltimes.cn/rss/outbrain.xml",
    # Finance/Tech
    "Bloomberg Mkts":  "https://feeds.bloomberg.com/markets/news.rss",
    "TechCrunch":      "https://techcrunch.com/feed/",
    "36Kr":            "https://36kr.com/feed",
}

CN_SOURCE_KEYWORDS = ["新华", "人民", "china", "global", "cgtn", "36kr", "凤凰", "澎湃"]

HIGH_IMPACT_KEYWORDS = [
    "breaking", "突发", "urgent", "紧急",
    "war", "战争", "attack", "袭击", "conflict", "冲突",
    "president", "总统", "prime minister", "首相", "summit", "峰会",
    "economy", "经济", "crisis", "危机", "recession", "衰退",
    "earthquake", "地震", "flood", "洪水", "disaster", "灾难",
    "election", "选举", "vote", "投票", "nuclear", "核",
    "trade", "贸易", "tariff", "关税", "sanction", "制裁",
    "ai", "人工智能", "technology", "科技", "breakthrough", "突破",
    "pandemic", "疫情", "virus", "病毒",
]

TIER1_SOURCES = ["reuters", "bbc", "ap ", "xinhua", "新华", "bloomberg", "ft "]
TIER2_SOURCES = ["guardian", "nyt", "cnn", "人民", "cgtn", "al jazeera", "france24"]


# ── RSS Fetching ──────────────────────────────────────────────────────────────

def fetch_rss(source_name: str, url: str, timeout: int = 12) -> list[dict]:
    """Fetch a single RSS feed. Returns list of article dicts."""
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; NexusFlowNewsBot/1.0)",
        "Accept": "application/rss+xml, application/xml, text/xml, */*",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=timeout)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
        ns = {"atom": "http://www.w3.org/2005/Atom"}

        items = root.findall(".//item") or root.findall(".//atom:entry", ns)
        is_cn = any(k in source_name.lower() for k in CN_SOURCE_KEYWORDS)

        results = []
        for item in items[:25]:
            title = (item.findtext("title") or
                     item.findtext("atom:title", namespaces=ns) or "").strip()
            link  = (item.findtext("link") or "").strip()
            if not link:
                el = item.find("atom:link", ns)
                link = (el.get("href", "") if el is not None else "")
            desc  = (item.findtext("description") or
                     item.findtext("atom:summary", namespaces=ns) or "").strip()
            pub   = (item.findtext("pubDate") or
                     item.findtext("atom:published", namespaces=ns) or "")

            desc = re.sub(r"<[^>]+>", " ", desc).strip()[:400]

            if title and link and link.startswith("http"):
                results.append({
                    "title":     title,
                    "url":       link,
                    "summary":   desc,
                    "published": pub,
                    "source":    source_name,
                    "region":    "CN" if is_cn else "INTL",
                })
        return results

    except requests.exceptions.ConnectionError:
        print(f"  ⚠ No connection for [{source_name}]")
        return []
    except Exception as e:
        print(f"  ⚠ RSS error [{source_name}]: {type(e).__name__}: {e}")
        return []


def fetch_all_rss(sources: dict) -> list[dict]:
    """Concurrently fetch all RSS sources."""
    all_items: list[dict] = []
    with ThreadPoolExecutor(max_workers=10) as exe:
        futures = {exe.submit(fetch_rss, name, url): name
                   for name, url in sources.items()}
        for fut in as_completed(futures):
            try:
                all_items.extend(fut.result())
            except Exception:
                pass
    return all_items


# ── NewsAPI ───────────────────────────────────────────────────────────────────

def fetch_newsapi(api_key: str, query: str = None,
                  country: str = None, category: str = "general",
                  page_size: int = 50) -> list[dict]:
    """Fetch from NewsAPI (newsapi.org). Register free at https://newsapi.org/register"""
    if not api_key:
        return []
    params = {"apiKey": api_key, "pageSize": min(page_size, 100)}
    if query:
        url = "https://newsapi.org/v2/everything"
        params.update({"q": query, "sortBy": "publishedAt"})
    else:
        url = "https://newsapi.org/v2/top-headlines"
        if country:
            params["country"] = country
        if category:
            params["category"] = category
    try:
        resp = requests.get(url, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        results = []
        for art in data.get("articles", []):
            t = art.get("title", "") or ""
            if not t or t == "[Removed]":
                continue
            results.append({
                "title":     t,
                "url":       art.get("url", ""),
                "summary":   (art.get("description") or "")[:400],
                "published": art.get("publishedAt", ""),
                "source":    art.get("source", {}).get("name", "NewsAPI"),
                "region":    "CN" if country == "cn" else "INTL",
            })
        return results
    except Exception as e:
        print(f"  ⚠ NewsAPI error: {e}")
        return []


def fetch_gnews(api_key: str, query: str = "world news",
                lang: str = "en", max_results: int = 10) -> list[dict]:
    """Fetch from GNews (gnews.io). Register free at https://gnews.io/"""
    if not api_key:
        return []
    try:
        resp = requests.get(
            "https://gnews.io/api/v4/search",
            params={"q": query, "lang": lang, "max": max_results, "token": api_key},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        results = []
        for art in data.get("articles", []):
            results.append({
                "title":     art.get("title", ""),
                "url":       art.get("url", ""),
                "summary":   (art.get("description") or "")[:400],
                "published": art.get("publishedAt", ""),
                "source":    art.get("source", {}).get("name", "GNews"),
                "region":    "CN" if lang == "zh" else "INTL",
            })
        return results
    except Exception as e:
        print(f"  ⚠ GNews error: {e}")
        return []


# ── Scoring & Dedup ───────────────────────────────────────────────────────────

def _age_penalty_bonus(pub_str: str) -> float:
    """Return a score delta based on article age."""
    if not pub_str:
        return 0.0
    try:
        from email.utils import parsedate_to_datetime
        try:
            pub_dt = parsedate_to_datetime(pub_str)
        except Exception:
            import dateutil.parser as _dp
            pub_dt = _dp.parse(pub_str)
        age_h = (datetime.now(timezone.utc) - pub_dt).total_seconds() / 3600
        if age_h < 1:   return +15.0
        if age_h < 3:   return +10.0
        if age_h < 6:   return  +5.0
        if age_h < 12:  return   0.0
        if age_h < 24:  return  -5.0
        return -15.0
    except Exception:
        return 0.0


def score_article(art: dict) -> float:
    score = 50.0
    title  = art.get("title", "").lower()
    source = art.get("source", "").lower()

    if any(k in source for k in TIER1_SOURCES):
        score += 20
    elif any(k in source for k in TIER2_SOURCES):
        score += 10

    kw_hits = sum(1 for k in HIGH_IMPACT_KEYWORDS if k in title)
    score += min(kw_hits * 5, 25)

    score += _age_penalty_bonus(art.get("published", ""))

    return min(100.0, max(0.0, score))


def _tokens(text: str) -> set:
    return set(re.sub(r"[^\w\s]", " ", text.lower()).split())


def deduplicate(articles: list[dict], threshold: float = 0.65) -> list[dict]:
    seen_tokens: list[set] = []
    seen_urls: set = set()
    unique: list[dict] = []
    for art in articles:
        url_h = hashlib.md5(art.get("url", "").encode()).hexdigest()
        if url_h in seen_urls:
            continue
        seen_urls.add(url_h)
        t = _tokens(art.get("title", ""))
        is_dup = any(
            len(t & s) / max(len(t | s), 1) > threshold
            for s in seen_tokens
        )
        if not is_dup:
            seen_tokens.append(t)
            unique.append(art)
    return unique


def get_top_news(articles: list[dict], top_n: int = 100) -> list[dict]:
    unique = deduplicate(articles)
    for art in unique:
        art["score"] = score_article(art)
    return sorted(unique, key=lambda x: x["score"], reverse=True)[:top_n]


# ── Report Generation ─────────────────────────────────────────────────────────

def generate_report(articles: list[dict], now: datetime) -> str:
    ts = now.strftime("%Y-%m-%d %H:%M")
    cn   = [a for a in articles if a.get("region") == "CN"]
    intl = [a for a in articles if a.get("region") != "CN"]

    def bar(s: float) -> str:
        filled = int(s / 10)
        return "█" * filled + "░" * (10 - filled)

    lines = [
        f"# 🌐 全球新闻日报 — Top {len(articles)}",
        f"",
        f"> **生成时间**: {ts}　|　**国内**: {len(cn)} 条　|　**国际**: {intl} 条",
        f"",
        f"---",
        f"",
        f"## 📋 今日要闻（Top 5）",
        f"",
    ]
    for i, a in enumerate(articles[:5], 1):
        lines.append(f"{i}. **{a['title']}**  \n   *{a['source']}* — 热度 {a['score']:.0f}/100")
    lines += ["", "---", ""]

    # CN section
    if cn:
        lines += [f"## 🇨🇳 中国新闻（{len(cn)} 条）", ""]
        for i, a in enumerate(cn, 1):
            lines += [
                f"### {i}. {a['title']}",
                f"- **来源**: {a['source']}　**热度**: `{bar(a['score'])}` {a['score']:.0f}/100",
                f"- **链接**: <{a['url']}>",
            ]
            if a.get("summary"):
                lines.append(f"- **摘要**: {a['summary'][:250]}")
            if a.get("published"):
                lines.append(f"- **时间**: {a['published'][:25]}")
            lines.append("")
        lines += ["---", ""]

    # INTL section
    if intl:
        lines += [f"## 🌍 国际新闻（{len(intl)} 条）", ""]
        for i, a in enumerate(intl, 1):
            lines += [
                f"### {i}. {a['title']}",
                f"- **来源**: {a['source']}　**热度**: `{bar(a['score'])}` {a['score']:.0f}/100",
                f"- **链接**: <{a['url']}>",
            ]
            if a.get("summary"):
                lines.append(f"- **摘要**: {a['summary'][:250]}")
            if a.get("published"):
                lines.append(f"- **时间**: {a['published'][:25]}")
            lines.append("")
        lines += ["---", ""]

    avg_score = sum(a["score"] for a in articles) / max(len(articles), 1)
    lines += [
        "## 📊 统计摘要",
        "",
        f"| 指标 | 数值 |",
        f"|------|------|",
        f"| 采集总量（去重后） | {len(articles)} 条 |",
        f"| 中国新闻 | {len(cn)} 条 |",
        f"| 国际新闻 | {len(intl)} 条 |",
        f"| 平均热度评分 | {avg_score:.1f} / 100 |",
        f"| 报告生成时间 | {ts} |",
        "",
        "---",
        "*由 NexusFlow news_scheduler.py 自动生成*",
    ]
    # Fix mistaken f-string using len(intl) as the value
    report = '\n'.join(lines)
    report = report.replace(f"> **生成时间**: {ts}　|　**国内**: {len(cn)} 条　|　**国际**: {intl} 条",
                             f"> **生成时间**: {ts}　|　**国内**: {len(cn)} 条　|　**国际**: {len(intl)} 条")
    return report


# ── Main Run ──────────────────────────────────────────────────────────────────

def run_once(top_n: int = 100) -> Path:
    now = datetime.now()
    print(f"\n{'='*60}")
    print(f"  📰 新闻采集开始  {now.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*60}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. RSS
    print("\n[1/4] 采集 RSS 源...")
    articles = fetch_all_rss(RSS_SOURCES)
    print(f"       RSS 采集: {len(articles)} 条原始数据")

    # 2. NewsAPI
    print("[2/4] 尝试 NewsAPI...")
    api_key = os.environ.get("NEWS_API_KEY", "").strip()
    if api_key:
        intl_api = fetch_newsapi(api_key, category="general", page_size=50)
        cn_api   = fetch_newsapi(api_key, country="cn", page_size=30)
        tech_api = fetch_newsapi(api_key, category="technology", page_size=20)
        articles.extend(intl_api + cn_api + tech_api)
        print(f"       NewsAPI:  +{len(intl_api)+len(cn_api)+len(tech_api)} 条")
    else:
        print("       NEWS_API_KEY 未配置，跳过（申请: https://newsapi.org/register）")

    # 3. GNews
    gnews_key = os.environ.get("GNEWS_API_KEY", "").strip()
    if gnews_key:
        g_intl = fetch_gnews(gnews_key, query="world news",  lang="en", max_results=10)
        g_cn   = fetch_gnews(gnews_key, query="中国新闻",    lang="zh", max_results=10)
        articles.extend(g_intl + g_cn)
        print(f"       GNews:    +{len(g_intl)+len(g_cn)} 条")

    # 4. Score & sort
    print(f"[3/4] 评分去重... (原始: {len(articles)} 条)")
    top = get_top_news(articles, top_n=top_n)
    print(f"       Top {len(top)} 条已选定")

    # 5. Save
    print("[4/4] 生成报告...")
    ts_str    = now.strftime("%Y%m%d_%H%M")
    md_path   = OUTPUT_DIR / f"news_report_{ts_str}.md"
    json_path = OUTPUT_DIR / f"news_data_{ts_str}.json"
    latest    = OUTPUT_DIR / "latest_report.md"

    report = generate_report(top, now)
    md_path.write_text(report, encoding="utf-8")
    json_path.write_text(json.dumps(top, ensure_ascii=False, indent=2), encoding="utf-8")
    # Overwrite latest symlink / copy
    latest.write_text(report, encoding="utf-8")

    print(f"\n✅ 完成！")
    print(f"   Markdown : {md_path}")
    print(f"   JSON     : {json_path}")
    print(f"   Latest   : {latest}")
    return md_path


def run_scheduler(interval_minutes: int = 60):
    """Run indefinitely, executing run_once every interval_minutes."""
    print(f"\n🕐 新闻调度器启动 — 每 {interval_minutes} 分钟运行一次")
    print(f"   按 Ctrl+C 停止\n")

    # Run immediately
    try:
        run_once()
    except KeyboardInterrupt:
        print("\n停止。")
        return
    except Exception as e:
        print(f"运行出错: {e}")

    # Then loop
    while True:
        next_run = time.time() + interval_minutes * 60
        remaining = interval_minutes * 60
        try:
            while remaining > 0:
                mins, secs = divmod(int(remaining), 60)
                print(f"\r  ⏳ 下次运行: {mins:02d}:{secs:02d}", end="", flush=True)
                time.sleep(min(30, remaining))
                remaining = next_run - time.time()
            print()
            run_once()
        except KeyboardInterrupt:
            print("\n\n🛑 调度器已停止。")
            break
        except Exception as e:
            print(f"\n运行出错（将在下一周期重试）: {e}")


# ── Entry Point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="NexusFlow 新闻聚合调度器 — 每小时生成 Top-100 新闻报告"
    )
    parser.add_argument("--once",     action="store_true",
                        help="只运行一次，不循环")
    parser.add_argument("--interval", type=int, default=60,
                        help="运行间隔（分钟，默认 60）")
    parser.add_argument("--top",      type=int, default=100,
                        help="报告包含的新闻数量（默认 100）")
    args = parser.parse_args()

    if args.once:
        run_once(top_n=args.top)
    else:
        run_scheduler(interval_minutes=args.interval)

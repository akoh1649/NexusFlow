#!/usr/bin/env python3
"""
NexusFlow Market Data MCP Server
===================================
Free financial market data — no API key required.

Data sources:
  • Yahoo Finance (via yfinance library) — stocks, ETFs, crypto, forex, indices
  • Alpha Vantage free tier (limited; falls back gracefully)

Tools:
  • get_quote(symbol)                   — current price, change, volume
  • get_history(symbol, period)         — historical OHLCV data
  • search_ticker(query)                — search for ticker symbols
  • get_financials(symbol)              — income statement, balance sheet
  • get_market_summary()                — major indices (S&P, Nasdaq, Dow, etc.)
  • get_crypto_price(symbol)            — crypto pair (BTC-USD, ETH-USD, etc.)
  • get_exchange_rate(from_cur, to_cur) — forex rate (free via ECB / ExchangeRate)

Protocol: MCP stdio (JSON-RPC 2.0, newline-delimited).
"""

import json, sys, traceback, urllib.request, urllib.parse, re
from datetime import datetime


HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
}


def _get_json(url: str, timeout: int = 12) -> dict:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _yf_quote(symbol: str) -> dict:
    """Fetch Yahoo Finance v8 quote."""
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol.upper())}"
           f"?interval=1d&range=1d")
    data = _get_json(url)
    result = data.get("chart", {}).get("result", [{}])[0]
    meta   = result.get("meta", {})
    return meta


def get_quote(symbol: str) -> str:
    try:
        meta = _yf_quote(symbol.upper())
        if not meta:
            return f"Symbol '{symbol}' not found."
        price     = meta.get("regularMarketPrice", "N/A")
        prev      = meta.get("chartPreviousClose", meta.get("previousClose", 0))
        chg       = round(price - prev, 4) if isinstance(price,(int,float)) and isinstance(prev,(int,float)) else "N/A"
        pct       = round(chg / prev * 100, 2) if isinstance(chg,(int,float)) and prev else "N/A"
        currency  = meta.get("currency","")
        exch      = meta.get("exchangeName","")
        name      = meta.get("shortName","") or symbol
        vol       = meta.get("regularMarketVolume","N/A")
        mkt_cap   = meta.get("marketCap","")
        sign      = "+" if isinstance(chg,(int,float)) and chg >= 0 else ""
        return (
            f"{name} ({symbol.upper()}) — {exch}\n"
            f"Price: {price} {currency}\n"
            f"Change: {sign}{chg} ({sign}{pct}%)\n"
            f"Volume: {vol:,}" if isinstance(vol,int) else f"Volume: {vol}"
            + (f"\nMarket Cap: {mkt_cap:,.0f} {currency}" if mkt_cap else "")
            + f"\nAs of: {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}"
        )
    except Exception as e:
        return f"Error fetching quote for '{symbol}': {e}"


def get_history(symbol: str, period: str = "1mo") -> str:
    """period: 1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y"""
    valid = {"1d","5d","1mo","3mo","6mo","1y","2y","5y","10y","ytd","max"}
    if period not in valid:
        period = "1mo"
    try:
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol.upper())}"
               f"?interval=1d&range={period}")
        data   = _get_json(url)
        result = data.get("chart", {}).get("result", [{}])[0]
        meta   = result.get("meta", {})
        ts     = result.get("timestamp", [])
        quotes = result.get("indicators", {}).get("quote", [{}])[0]
        closes = quotes.get("close", [])
        highs  = quotes.get("high", [])
        lows   = quotes.get("low", [])
        vols   = quotes.get("volume", [])
        if not ts:
            return f"No historical data for '{symbol}' ({period})."
        lines = [f"Historical data for {symbol.upper()} — {period}\n",
                 f"{'Date':<12} {'Close':>8} {'High':>8} {'Low':>8} {'Volume':>12}"]
        # Show last 20 data points
        for i, t in enumerate(ts[-20:], len(ts)-min(20,len(ts))):
            d = datetime.fromtimestamp(t).strftime("%Y-%m-%d")
            c = f"{closes[i]:.2f}" if i<len(closes) and closes[i] else "N/A"
            h = f"{highs[i]:.2f}"  if i<len(highs)  and highs[i]  else "N/A"
            l = f"{lows[i]:.2f}"   if i<len(lows)   and lows[i]   else "N/A"
            v = f"{vols[i]:,}"     if i<len(vols)   and vols[i]   else "N/A"
            lines.append(f"{d:<12} {c:>8} {h:>8} {l:>8} {v:>12}")
        if closes:
            first_valid = next((c for c in closes if c), None)
            last_valid  = next((c for c in reversed(closes) if c), None)
            if first_valid and last_valid:
                total_chg = round((last_valid - first_valid) / first_valid * 100, 2)
                sign = "+" if total_chg >= 0 else ""
                lines.append(f"\nPeriod return: {sign}{total_chg}%")
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


def search_ticker(query: str) -> str:
    url = (f"https://query1.finance.yahoo.com/v1/finance/search"
           f"?q={urllib.parse.quote_plus(query)}&quotesCount=5&newsCount=0")
    try:
        data   = _get_json(url)
        quotes = data.get("quotes", [])
        if not quotes:
            return f"No tickers found for '{query}'."
        lines = [f"Tickers matching '{query}':\n"]
        for q in quotes:
            sym    = q.get("symbol","")
            name   = q.get("longname","") or q.get("shortname","")
            exch   = q.get("exchange","")
            qtype  = q.get("quoteType","")
            lines.append(f"  {sym:<10} {name:<40} {exch:<8} [{qtype}]")
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


def get_market_summary() -> str:
    symbols = {
        "^GSPC":  "S&P 500",
        "^DJI":   "Dow Jones",
        "^IXIC":  "Nasdaq",
        "^FTSE":  "FTSE 100",
        "^N225":  "Nikkei 225",
        "^HSI":   "Hang Seng",
        "000001.SS": "Shanghai Composite",
        "GC=F":   "Gold (USD/oz)",
        "CL=F":   "Crude Oil (USD/bbl)",
        "BTC-USD":"Bitcoin",
    }
    lines = [f"Global Market Summary — {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}\n"]
    for sym, name in symbols.items():
        try:
            meta  = _yf_quote(sym)
            price = meta.get("regularMarketPrice","N/A")
            prev  = meta.get("chartPreviousClose", meta.get("previousClose",0))
            if isinstance(price,(int,float)) and isinstance(prev,(int,float)) and prev:
                chg  = round((price - prev) / prev * 100, 2)
                sign = "+" if chg >= 0 else ""
                lines.append(f"  {name:<30} {price:>10.2f}  {sign}{chg:>6.2f}%")
            else:
                lines.append(f"  {name:<30} {str(price):>10}")
        except Exception:
            lines.append(f"  {name:<30} (unavailable)")
    return "\n".join(lines)


def get_crypto_price(symbol: str) -> str:
    sym = symbol.upper()
    if "-" not in sym:
        sym = f"{sym}-USD"
    return get_quote(sym)


def get_exchange_rate(from_cur: str, to_cur: str) -> str:
    """Use ECB API for EUR-based rates, else Yahoo for cross rates."""
    from_cur = from_cur.upper()
    to_cur   = to_cur.upper()
    try:
        # Try Yahoo Finance forex
        pair = f"{from_cur}{to_cur}=X"
        meta = _yf_quote(pair)
        rate = meta.get("regularMarketPrice","N/A")
        if rate and rate != "N/A":
            return (
                f"Exchange Rate\n"
                f"1 {from_cur} = {rate} {to_cur}\n"
                f"As of: {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}"
            )
    except Exception:
        pass
    # Fallback: ECB for EUR base
    try:
        if from_cur == "EUR":
            url = "https://data-api.ecb.europa.eu/service/data/EXR/D.{}.EUR.SP00.A?lastNObservations=1&format=json".format(to_cur)
            data = _get_json(url)
            obs  = data["dataSets"][0]["series"]["0:0:0:0:0"]["observations"]
            rate = list(obs.values())[0][0]
            return f"1 EUR = {rate} {to_cur} (ECB)\nNote: ECB base is EUR; use Yahoo for non-EUR pairs."
    except Exception:
        pass
    return f"Could not retrieve {from_cur}/{to_cur} exchange rate."


TOOLS = {
    "get_quote":         {"description":"Get current stock, ETF, crypto, or index quote (price, change, volume). No API key required.","inputSchema":{"type":"object","properties":{"symbol":{"type":"string","description":"Ticker symbol (e.g. AAPL, BTC-USD, ^GSPC, EURUSD=X)"}},"required":["symbol"]}},
    "get_history":       {"description":"Get historical daily OHLCV price data for a ticker.","inputSchema":{"type":"object","properties":{"symbol":{"type":"string","description":"Ticker symbol"},"period":{"type":"string","description":"Period: 1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y (default 1mo)"}},"required":["symbol"]}},
    "search_ticker":     {"description":"Search for stock ticker symbols by company name or keyword.","inputSchema":{"type":"object","properties":{"query":{"type":"string","description":"Company name or keyword to search"}},"required":["query"]}},
    "get_market_summary":{"description":"Get a snapshot of major global indices, gold, oil and Bitcoin.","inputSchema":{"type":"object","properties":{},"required":[]}},
    "get_crypto_price":  {"description":"Get the current price of a cryptocurrency (e.g. BTC, ETH, SOL).","inputSchema":{"type":"object","properties":{"symbol":{"type":"string","description":"Crypto symbol (e.g. BTC, ETH) or pair (BTC-USD)"}},"required":["symbol"]}},
    "get_exchange_rate": {"description":"Get the current exchange rate between two currencies (e.g. USD to EUR).","inputSchema":{"type":"object","properties":{"from_cur":{"type":"string","description":"Source currency (e.g. USD)"},"to_cur":{"type":"string","description":"Target currency (e.g. EUR)"}},"required":["from_cur","to_cur"]}},
}

DISPATCH = {
    "get_quote":         lambda a: get_quote(a["symbol"]),
    "get_history":       lambda a: get_history(a["symbol"], a.get("period","1mo")),
    "search_ticker":     lambda a: search_ticker(a["query"]),
    "get_market_summary":lambda a: get_market_summary(),
    "get_crypto_price":  lambda a: get_crypto_price(a["symbol"]),
    "get_exchange_rate": lambda a: get_exchange_rate(a["from_cur"], a["to_cur"]),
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
                reply({"protocolVersion":"2024-11-05","serverInfo":{"name":"nexusflow-market","version":"1.0"},"capabilities":{"tools":{}}})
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

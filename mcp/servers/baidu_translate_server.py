#!/usr/bin/env python3
"""
NexusFlow Translation MCP Server
====================================
Multi-language translation — no API key required.

Backends:
  • MyMemory (mymemory.translated.net) — 5000 chars/day free, 60+ languages
  • LibreTranslate (public instances)  — open-source fallback
  • Language detection via regex heuristics

Tools:
  • translate(text, target_lang, source_lang)  — translate text
  • detect_language(text)                       — detect language of text
  • list_languages()                            — all supported languages
  • batch_translate(texts, target_lang)         — translate multiple strings

Protocol: MCP stdio (JSON-RPC 2.0, newline-delimited).
"""

import json, sys, traceback, urllib.request, urllib.parse, time


HEADERS = {
    "User-Agent": "NexusFlow/1.0 (translation tool)",
    "Content-Type": "application/x-www-form-urlencoded",
}

LANGUAGES = {
    "en":"English", "zh":"Chinese (Simplified)", "zh-TW":"Chinese (Traditional)",
    "es":"Spanish", "fr":"French", "de":"German", "ja":"Japanese",
    "ko":"Korean", "ar":"Arabic", "ru":"Russian", "pt":"Portuguese",
    "it":"Italian", "nl":"Dutch", "pl":"Polish", "tr":"Turkish",
    "vi":"Vietnamese", "th":"Thai", "id":"Indonesian", "ms":"Malay",
    "hi":"Hindi", "bn":"Bengali", "ur":"Urdu", "fa":"Persian",
    "he":"Hebrew", "sv":"Swedish", "no":"Norwegian", "da":"Danish",
    "fi":"Finnish", "el":"Greek", "cs":"Czech", "ro":"Romanian",
    "hu":"Hungarian", "uk":"Ukrainian", "bg":"Bulgarian", "hr":"Croatian",
    "sk":"Slovak", "sl":"Slovenian", "lt":"Lithuanian", "lv":"Latvian",
    "et":"Estonian", "ca":"Catalan", "af":"Afrikaans", "sq":"Albanian",
    "hy":"Armenian", "az":"Azerbaijani", "eu":"Basque", "be":"Belarusian",
    "bs":"Bosnian", "cy":"Welsh", "eo":"Esperanto", "gl":"Galician",
    "ka":"Georgian", "gu":"Gujarati", "mk":"Macedonian", "mt":"Maltese",
    "ne":"Nepali", "pa":"Punjabi", "si":"Sinhala", "sw":"Swahili",
    "ta":"Tamil", "te":"Telugu", "ml":"Malayalam", "mr":"Marathi",
}


def _mymemory_translate(text: str, target: str, source: str = "auto") -> str:
    langpair = f"{source}|{target}" if source != "auto" else f"auto|{target}"
    url = (f"https://api.mymemory.translated.net/get"
           f"?q={urllib.parse.quote(text[:500])}"
           f"&langpair={urllib.parse.quote(langpair)}"
           f"&de=nexusflow@ai.com")  # email improves rate limit
    req = urllib.request.Request(url, headers={"User-Agent": "NexusFlow/1.0"})
    with urllib.request.urlopen(req, timeout=12) as r:
        data = json.loads(r.read().decode("utf-8"))
    status = data.get("responseStatus", 0)
    if status == 200:
        return data["responseData"]["translatedText"]
    raise ValueError(f"MyMemory error {status}: {data.get('responseDetails','')}")


def _libretranslate(text: str, target: str, source: str = "auto") -> str:
    # Try a public LibreTranslate instance
    for base in ["https://libretranslate.de", "https://translate.argosopentech.com"]:
        try:
            payload = urllib.parse.urlencode({
                "q": text[:500], "source": source, "target": target, "format": "text"
            }).encode()
            req = urllib.request.Request(f"{base}/translate", data=payload,
                                         headers={"Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read().decode("utf-8"))
                return data.get("translatedText", "")
        except Exception:
            continue
    raise RuntimeError("All LibreTranslate instances failed")


def translate(text: str, target_lang: str, source_lang: str = "auto") -> str:
    if not text.strip():
        return "Error: text is required."
    target = target_lang.lower().strip()
    source = source_lang.lower().strip() if source_lang.lower() != "auto" else "auto"
    if target not in LANGUAGES and target not in {k.lower() for k in LANGUAGES}:
        return f"Error: unsupported target language '{target_lang}'. Use list_languages() to see available options."
    # Chunk long text
    chunks = [text[i:i+450] for i in range(0, len(text), 450)]
    results = []
    for chunk in chunks:
        try:
            results.append(_mymemory_translate(chunk, target, source))
            time.sleep(0.3)  # rate limit courtesy
        except Exception:
            try:
                results.append(_libretranslate(chunk, target, source))
            except Exception as e2:
                results.append(f"[Translation error: {e2}]")
    translated = " ".join(results)
    source_label = LANGUAGES.get(source, source) if source != "auto" else "auto-detected"
    target_label = LANGUAGES.get(target, target)
    return (
        f"Translation [{source_label} → {target_label}]\n\n"
        f"Original:\n{text[:200]}{'...' if len(text)>200 else ''}\n\n"
        f"Translation:\n{translated}"
    )


def detect_language(text: str) -> str:
    # Use MyMemory to detect via translation to English
    try:
        url = (f"https://api.mymemory.translated.net/get"
               f"?q={urllib.parse.quote(text[:200])}"
               f"&langpair=auto|en")
        req = urllib.request.Request(url, headers={"User-Agent": "NexusFlow/1.0"})
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read().decode("utf-8"))
        detected = data.get("responseData", {}).get("detectedLanguage", "")
        if detected:
            lang_name = LANGUAGES.get(detected.lower(), detected)
            return f"Detected language: {lang_name} ({detected})"
        return "Could not reliably detect language."
    except Exception as e:
        return f"Error: {e}"


def list_languages() -> str:
    lines = ["Supported languages (use the code with translate()):\n"]
    for code, name in sorted(LANGUAGES.items(), key=lambda x: x[1]):
        lines.append(f"  {code:<10} {name}")
    lines.append("\nNote: MyMemory supports 5000 chars/day free. Long texts are chunked automatically.")
    return "\n".join(lines)


def batch_translate(texts: list, target_lang: str) -> str:
    if not texts:
        return "Error: texts list is required."
    results = []
    for i, text in enumerate(texts[:20]):  # cap at 20
        try:
            translated = _mymemory_translate(text[:200], target_lang)
            results.append(f"[{i+1}] {translated}")
            time.sleep(0.3)
        except Exception as e:
            results.append(f"[{i+1}] Error: {e}")
    return "\n".join(results)


TOOLS = {
    "translate":       {"description":"Translate text to any language using MyMemory (free, no API key, 60+ languages).","inputSchema":{"type":"object","properties":{"text":{"type":"string","description":"Text to translate"},"target_lang":{"type":"string","description":"Target language code (e.g. 'en', 'zh', 'fr', 'ja', 'es')"},"source_lang":{"type":"string","description":"Source language code (default: 'auto' for auto-detection)"}},"required":["text","target_lang"]}},
    "detect_language": {"description":"Detect the language of a text sample.","inputSchema":{"type":"object","properties":{"text":{"type":"string","description":"Text to analyse"}},"required":["text"]}},
    "list_languages":  {"description":"List all supported language codes and names.","inputSchema":{"type":"object","properties":{},"required":[]}},
    "batch_translate": {"description":"Translate a list of short texts to a target language.","inputSchema":{"type":"object","properties":{"texts":{"type":"array","items":{"type":"string"},"description":"List of texts to translate (max 20, each max 200 chars)"},"target_lang":{"type":"string","description":"Target language code"}},"required":["texts","target_lang"]}},
}

DISPATCH = {
    "translate":       lambda a: translate(a["text"], a["target_lang"], a.get("source_lang","auto")),
    "detect_language": lambda a: detect_language(a["text"]),
    "list_languages":  lambda a: list_languages(),
    "batch_translate": lambda a: batch_translate(a.get("texts",[]), a["target_lang"]),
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
                reply({"protocolVersion":"2024-11-05","serverInfo":{"name":"nexusflow-translate","version":"1.0"},"capabilities":{"tools":{}}})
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

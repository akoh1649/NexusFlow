"""app/routes/skills_api.py — Skills subsystem API.

Endpoints:
  GET  /api/skills            — list all skills
  GET  /api/skills/{name}     — get one skill with instructions
  POST /api/skills/refresh    — re-scan skills/ directory
  POST /api/skills/generate   — LLM-generate a SKILL.md from text/file content
  POST /api/skills            — save a new (or overwrite existing) skill to disk
  DELETE /api/skills/{name}   — remove a skill directory
"""

import re
import textwrap
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

router = APIRouter(prefix="/api/skills", tags=["skills"])

# ── Root dir so we can save new skill folders ──────────────────────────────────
_SKILLS_DIR = Path(__file__).resolve().parent.parent.parent / "skills"

# ── Name sanitiser (mirrors SkillsManager rules) ──────────────────────────────
_NAME_RE = re.compile(r'^[a-z0-9\-]+$')

def _sanitise_name(raw: str) -> str:
    """Lower-case, replace spaces/underscores with hyphens, strip specials."""
    s = raw.lower().strip()
    s = re.sub(r'[\s_]+', '-', s)
    s = re.sub(r'[^a-z0-9\-]', '', s)
    s = re.sub(r'-+', '-', s).strip('-')
    return s[:64]


# ── LLM helper — one-shot call via any configured provider ────────────────────

async def _llm_oneshot(prompt: str, model: str | None = None) -> str:
    """
    Call the configured LLM with a single user message and return the text.

    Uses the project's api_config.json → resolve_provider() so it works with
    every provider (OpenAI, Anthropic, DeepSeek, Moonshot, Gemini, …).

    Falls back to Anthropic SDK if the project's openai-compat layer fails
    (native Anthropic Messages API).
    """
    import os, sys
    _root = Path(__file__).resolve().parent.parent.parent
    if str(_root) not in sys.path:
        sys.path.insert(0, str(_root))

    # Choose model: caller > coordinator model in config > claude-sonnet-4-6
    if not model:
        try:
            from config.provider import load_api_config
            cfg   = load_api_config()
            route = cfg.get("model_routing", {})
            # pick the first non-empty coordinator-ish model from routing
            for candidate in ("claude-sonnet-4-6", "claude-opus-4-6",
                              "gpt-4.1", "gpt-4o", "deepseek-chat"):
                if candidate in route:
                    model = candidate
                    break
            if not model and route:
                model = next(iter(route))
        except Exception:
            pass
        model = model or "claude-sonnet-4-6"

    import httpx

    # ── Try OpenAI-compat path first ──────────────────────────────────────────
    try:
        from config.provider import resolve_provider
        base_url, api_key, _ = resolve_provider(model)
        if api_key:
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type":  "application/json",
            }
            payload = {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 3000,
                "temperature": 0.3,
            }
            async with httpx.AsyncClient(timeout=90) as client:
                r = await client.post(
                    f"{base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                )
                r.raise_for_status()
                data = r.json()
                return data["choices"][0]["message"]["content"].strip()
    except Exception as e1:
        pass  # fall through to Anthropic SDK

    # ── Anthropic SDK fallback ────────────────────────────────────────────────
    try:
        from config.provider import load_api_config
        cfg = load_api_config()
        ant = cfg.get("providers", {}).get("anthropic", {})
        ant_key = ant.get("api_key", "") or os.environ.get("ANTHROPIC_API_KEY", "")
        ant_url = ant.get("base_url", "https://api.anthropic.com") or "https://api.anthropic.com"
        if ant_key:
            import anthropic as _ant
            client = _ant.AsyncAnthropic(api_key=ant_key, base_url=ant_url)
            # use a safe Anthropic model if model isn't claude-*
            ant_model = model if "claude" in model else "claude-sonnet-4-6"
            msg = await client.messages.create(
                model=ant_model,
                max_tokens=3000,
                messages=[{"role": "user", "content": prompt}],
            )
            return msg.content[0].text.strip()
    except Exception as e2:
        raise HTTPException(502, f"LLM call failed. OpenAI-compat: {e1}. Anthropic SDK: {e2}")

    raise HTTPException(502, "No API key configured. Please add one in Settings → API Providers.")


# ── Skill generation prompt ────────────────────────────────────────────────────

_GENERATE_SYSTEM = textwrap.dedent("""\
You are an expert NexusFlow Skill author. Your job is to convert knowledge, workflows, or domain
expertise into a richly-detailed SKILL.md file that a Claude-powered AI agent can execute autonomously.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
EXACT SKILL.md STRUCTURE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
---
name: <slug: lowercase letters, digits, hyphens only, max 64 chars>
description: <one-sentence description ≤ 200 chars, no angle brackets>
---

# <Skill Title> Skill

## When to use
<2–5 bullet points listing exactly when to activate this skill. Be specific — include sample
user requests in quotes. Also list adjacent cases the skill handles.>

## Workflow

### Phase 1 — <phase name>
<numbered steps for this phase>

### Phase 2 — <phase name>
<numbered steps>

(3–6 phases depending on complexity)

## Key rules
- <concise, absolute rule>
- <another rule>
(4–8 rules)

## Edge Cases to Handle
- <specific edge case> → <how to handle it>
- <another edge case> → <response>
(3–6 edge cases)

## Example invocations
- "<user request 1>"
- "<user request 2>"
(3–5 examples)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
AVAILABLE AGENT TOOLS (use these exact names in workflow steps)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
File I/O:
  read_file(name, max_lines)       — read a file from WorkDatabase
  write_file(name, content)        — write/overwrite a file
  append_to_file(name, content)    — append without truncating
  list_files(directory)            — list files recursively
  delete_file(name)                — delete a file
  create_directory(name)           — create a folder
  search_in_files(keyword, ext)    — grep across files

Execution:
  run_command(command, timeout)    — execute shell commands (bash/python -c/etc.)
  execute_file(name, args)         — execute a script file

Web:
  search_web(query, max_results)   — search the web
  fetch_webpage(url)               — fetch and extract text from a URL

User interaction:
  ask_user(question)               — pause and ask the user a question
  read_uploaded_file(filename)     — read a file the user uploaded
  list_uploaded_files()            — list user-uploaded files

Media:
  generate_image(prompt, w, h)     — generate an image via AI

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
QUALITY STANDARDS — your skill MUST meet ALL of these
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. PHASES not flat steps: group related steps into named phases (≥3 phases).

2. CONCRETE tool calls: every step names the specific tool and parameters.
   BAD:  "2. Read the file and analyse it"
   GOOD: "2. `read_file('data.csv', max_lines=500)` — examine structure and headers"

3. CODE EXAMPLES where useful: include Python/bash snippets for non-trivial logic.

4. DECISION TABLES for conditional logic:
   | Condition | Action |
   |-----------|--------|
   | File > 10 MB | Sample first 5 000 rows |

5. QUALITY GATE at end: checklist the agent verifies before declaring done.

6. EDGE CASES section: handle failure modes, missing inputs, large files, etc.

7. DEPTH: 200–600 lines. Capture ALL domain knowledge from the source material.

8. OUTPUT FILES: specify exact filenames (e.g., write_file("report.md", ...)).

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
STRICT OUTPUT RULES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- Output ONLY the raw SKILL.md content — no code fences, no preamble, nothing else.
- name must match: ^[a-z0-9\\-]+$ (no underscores, no spaces, no uppercase)
- description ≤ 200 characters, single sentence, no < > characters
- Start immediately with the --- frontmatter block
""")

_GENERATE_PROMPT = textwrap.dedent("""\
Convert the following content into a richly-detailed NexusFlow SKILL.md that teaches an AI agent
HOW to perform the domain expertise, workflow, or knowledge described.

The skill must be deep and specific — not a summary. Extract every procedural step, decision rule,
tool invocation, and quality standard from the source material. A thin skill (under 100 lines) is
unacceptable.

{filename_hint}

CONTENT:
{content}

Output ONLY the raw SKILL.md content. Start with the --- frontmatter block.
""")

# ── Endpoints ──────────────────────────────────────────────────────────────────

@router.get("")
async def list_skills():
    try:
        from skills.manager import get_skills_manager
        mgr = get_skills_manager()
        return {"skills": [
            {"name": m.name, "description": m.description}
            for m in mgr.get_all_metadata()
        ]}
    except Exception as e:
        return {"skills": [], "error": str(e)}


@router.get("/{name}")
async def get_skill(name: str):
    from skills.manager import get_skills_manager
    mgr = get_skills_manager()
    s = mgr.get_skill(name)
    if not s:
        raise HTTPException(404, f"Skill '{name}' not found")
    instructions = mgr.load_skill_instructions(name)
    return {"name": s.name, "description": s.description, "instructions": instructions}


@router.post("/refresh")
async def refresh_skills():
    try:
        from skills.manager import get_skills_manager
        mgr = get_skills_manager()
        mgr._discover_skills()
        return {"ok": True, "count": len(mgr.skills)}
    except Exception as e:
        raise HTTPException(500, str(e))


@router.post("/generate")
async def generate_skill(
    content: str      = Form(default=""),
    filename: str     = Form(default=""),
    model:    str     = Form(default=""),
):
    """
    Generate a SKILL.md from text content (plain text, markdown, extracted file text).

    Called by the frontend SkillBuilder after the user uploads a file or pastes text.
    The LLM output is returned as { skill_md, name, description, instructions }
    so the frontend can display a live preview before the user confirms saving.
    """
    content = content.strip()
    if not content:
        raise HTTPException(400, "content is required")
    if len(content) > 120_000:
        content = content[:120_000] + "\n\n[... content truncated for length ...]"

    filename_hint = f"Source file: {filename}\n" if filename else ""
    prompt = _GENERATE_SYSTEM + "\n\n" + _GENERATE_PROMPT.format(
        filename_hint=filename_hint,
        content=content,
    )

    skill_md = await _llm_oneshot(prompt, model or None)

    # Strip any accidental code fences the LLM might have wrapped it in
    skill_md = re.sub(r'^```[a-z]*\s*', '', skill_md.strip(), flags=re.MULTILINE)
    skill_md = re.sub(r'\n```\s*$', '', skill_md.strip())
    skill_md = skill_md.strip()

    # Parse the frontmatter to extract name + description for the UI
    fm_match = re.match(r'^---\s*\n(.*?)\n---\s*\n', skill_md, re.DOTALL)
    name = description = ""
    if fm_match:
        import yaml as _yaml
        try:
            fm = _yaml.safe_load(fm_match.group(1)) or {}
            name        = _sanitise_name(str(fm.get("name", "")))
            description = str(fm.get("description", ""))[:200]
        except Exception:
            pass

    # Fallback name from filename
    if not name and filename:
        stem = Path(filename).stem
        name = _sanitise_name(stem) or "custom-skill"

    instructions = skill_md[fm_match.end():].strip() if fm_match else skill_md

    return {
        "skill_md":    skill_md,
        "name":        name,
        "description": description,
        "instructions": instructions,
    }


@router.post("/generate-from-file")
async def generate_skill_from_file(
    file:  UploadFile = File(...),
    model: str        = Form(""),
):
    """
    Accept a raw file upload (PDF, DOCX, TXT, etc.), extract its text via
    tools/extract.py, then generate a SKILL.md.  Returns the same shape as
    /generate so the frontend SkillBuilder can use either endpoint.
    """
    import sys, tempfile, os
    _root = Path(__file__).resolve().parent.parent.parent
    if str(_root) not in sys.path:
        sys.path.insert(0, str(_root))

    raw_bytes = await file.read()
    if len(raw_bytes) > 30 * 1024 * 1024:   # 30 MB limit
        raise HTTPException(413, "File exceeds 30 MB limit")

    fname = file.filename or "uploaded_file"
    suffix = Path(fname).suffix.lower()

    # Write to a temp file so tools/extract.py can open it
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(raw_bytes)
        tmp_path = tmp.name

    try:
        content = ""
        try:
            from tools.extract import extract_file_content
            result = extract_file_content(tmp_path)
            content = result.get("content", "") if isinstance(result, dict) else str(result)
        except Exception:
            # Fallback: treat as plain text
            try:
                content = raw_bytes.decode("utf-8", errors="replace")
            except Exception:
                content = f"[Binary file: {fname}]"
    finally:
        try:
            os.unlink(tmp_path)
        except Exception:
            pass

    if not content.strip():
        content = f"[File: {fname} — content could not be extracted. Generate a skill for working with this file type: {suffix}]"

    if len(content) > 120_000:
        content = content[:120_000] + "\n\n[... content truncated ...]"

    filename_hint = f"Source file: {fname}\n"
    prompt = _GENERATE_SYSTEM + "\n\n" + _GENERATE_PROMPT.format(
        filename_hint=filename_hint,
        content=content,
    )

    skill_md = await _llm_oneshot(prompt, model or None)
    skill_md = re.sub(r'^```[a-z]*\s*', '', skill_md.strip(), flags=re.MULTILINE)
    skill_md = re.sub(r'\n```\s*$', '', skill_md.strip()).strip()

    fm_match = re.match(r'^---\s*\n(.*?)\n---\s*\n', skill_md, re.DOTALL)
    name = description = ""
    if fm_match:
        import yaml as _yaml
        try:
            fm = _yaml.safe_load(fm_match.group(1)) or {}
            name        = _sanitise_name(str(fm.get("name", "")))
            description = str(fm.get("description", ""))[:200]
        except Exception:
            pass

    if not name:
        name = _sanitise_name(Path(fname).stem) or "custom-skill"

    instructions = skill_md[fm_match.end():].strip() if fm_match else skill_md

    return {
        "skill_md":    skill_md,
        "name":        name,
        "description": description,
        "instructions": instructions,
    }


class SaveSkillRequest(BaseModel):
    name:         str
    description:  str
    instructions: str
    overwrite:    bool = False


@router.post("")
async def save_skill(req: SaveSkillRequest):
    """
    Persist a new skill to disk: skills/<name>/SKILL.md

    Called by the frontend SkillBuilder "Add to Project" button after the user
    reviews and (optionally edits) the generated skill content.
    """
    name = _sanitise_name(req.name)
    if not name:
        raise HTTPException(400, "Invalid skill name — use lowercase letters, digits, hyphens only")
    if not _NAME_RE.match(name):
        raise HTTPException(400, f"Sanitised name '{name}' is still invalid")

    desc = req.description.strip()[:200]
    if not desc:
        raise HTTPException(400, "description is required")

    instructions = req.instructions.strip()
    if not instructions:
        raise HTTPException(400, "instructions are required")

    skill_dir  = _SKILLS_DIR / name
    skill_file = skill_dir / "SKILL.md"

    if skill_file.exists() and not req.overwrite:
        raise HTTPException(409, f"Skill '{name}' already exists. Set overwrite=true to replace it.")

    skill_dir.mkdir(parents=True, exist_ok=True)

    # Re-assemble clean SKILL.md with validated frontmatter
    import yaml as _yaml
    fm = _yaml.dump({"name": name, "description": desc},
                    allow_unicode=True, default_flow_style=False).strip()
    skill_md = f"---\n{fm}\n---\n\n{instructions}\n"
    skill_file.write_text(skill_md, encoding="utf-8")

    # Hot-reload the skills manager so the new skill is immediately available
    from skills.manager import get_skills_manager
    mgr = get_skills_manager()
    mgr.refresh()

    return {"ok": True, "name": name, "path": str(skill_file.relative_to(_SKILLS_DIR.parent))}


@router.delete("/{name}")
async def delete_skill(name: str):
    """Remove a skill directory and hot-reload the manager."""
    import shutil
    skill_dir = _SKILLS_DIR / name
    if not skill_dir.exists():
        raise HTTPException(404, f"Skill '{name}' not found")

    shutil.rmtree(skill_dir)

    from skills.manager import get_skills_manager
    mgr = get_skills_manager()
    mgr.refresh()

    return {"ok": True, "name": name}

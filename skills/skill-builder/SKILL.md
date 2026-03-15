---
name: skill-builder
description: Builds a new NexusFlow SKILL.md from an uploaded file, URL, pasted text, or verbal description of a workflow — then registers it via the skills API so it is available immediately.
---

# Skill Builder Skill

## When to use
Activate when the user wants to create a new Skill for NexusFlow from any of these sources:
- "Build a skill from this file / PDF / document I uploaded"
- "Create a skill based on this URL / webpage"
- "I want to add a new skill for doing X — here's how it works"
- "Turn this SOP / workflow / checklist into a skill"
- "Generate a SKILL.md from this description"
- "Add a skill that knows how to handle [domain task]"

Also handles:
- "Make a skill from this Python script"
- "Create a skill from my company's process documentation"
- "I have a workflow in my head — help me turn it into a skill"

## Workflow

### Phase 1 — Gather Source Material

1. Call `list_uploaded_files()` to check if the user has already uploaded any files.

2. If files exist, read each relevant one:
   - `read_uploaded_file(filename, max_chars=16000)` for text/code/markdown files
   - For large files, read first 8 000 chars; offer to read more if needed

3. If the user mentioned a URL, call `fetch_webpage(url)` to retrieve the content.

4. If source material is unclear or missing, call `ask_user()`:
   ```
   ask_user(
     "What should this skill do? You can:\n"
     "- Describe the workflow in your own words\n"
     "- Paste the process/SOP as text\n"
     "- Give me a URL to learn from\n"
     "- Upload a file (PDF, DOCX, TXT, code, etc.)"
   )
   ```

5. Consolidate all gathered content. If from multiple files, label each:
   `=== Source: filename.pdf ===`

### Phase 2 — Analyse the Domain

Read the source material carefully and extract:

| What to identify | Why it matters |
|-----------------|----------------|
| Core task the skill performs | Sets the name and description |
| Step-by-step procedure | Becomes the Workflow phases |
| Decision points / conditionals | Become decision tables or branching steps |
| Tools the workflow implies | Maps to NexusFlow tool calls |
| Output artifacts expected | Determines write_file calls |
| Quality criteria / success conditions | Becomes Quality Gate checklist |
| Failure modes mentioned | Becomes Edge Cases section |
| Example scenarios | Becomes Example invocations |

**Tool mapping — translate domain actions to NexusFlow tools:**

| Domain action | NexusFlow tool |
|--------------|----------------|
| Read/open a file | `read_file(name)` |
| Save/write output | `write_file(name, content)` |
| Search the internet | `search_web(query)` |
| Visit a URL | `fetch_webpage(url)` |
| Run a script | `run_command(command, timeout)` |
| Ask user for input | `ask_user(question)` |
| Read user-uploaded file | `read_uploaded_file(filename)` |
| Find files | `list_files(directory)` |
| Generate a chart/image | `generate_image(prompt)` |

### Phase 3 — Draft the SKILL.md Content

Compose the complete SKILL.md following this exact structure:

```
---
name: <kebab-case-slug, all lowercase, hyphens only, max 64 chars>
description: <one sentence ≤ 200 chars, starts with action verb, no < > chars>
---

# <Title> Skill

## When to use
- <specific trigger 1 — include a sample user quote>
- <specific trigger 2>
- <adjacent case the skill handles>

## Workflow

### Phase 1 — <Discovery/Input phase>
1. <concrete tool call with parameters>
2. <next step>

### Phase 2 — <Core processing phase>
1. <step with code snippet if non-trivial>
```python
# include Python for complex logic
```
2. <decision table if conditional>
| Condition | Action |
|-----------|--------|
| File > 10 MB | Sample first 5 000 rows |

### Phase N — <Output/Delivery phase>
1. `write_file("output_name.ext", ...)` — save primary output
2. Report what was produced and where

## Quality Gate
Before declaring complete, verify:
- [ ] Primary output file exists and is non-empty
- [ ] All user-specified requirements addressed
- [ ] No placeholder text ([TODO], [INSERT]) remaining

## Key rules
- <most important rule>
- <language/format rule>
- <naming/output rule>

## Edge Cases to Handle
- <missing input> → <what to do>
- <large file> → <sampling strategy>
- <ambiguous request> → ask_user() for clarification

## Example invocations
- "<realistic user request 1>"
- "<realistic user request 2>"
- "<realistic user request 3>"
```

**Name construction rules:**
- Extract core domain noun: "code review" → `code-reviewer`
- Add action suffix if needed: "report" → `report-compiler`
- All lowercase, hyphens only, max 64 chars, no underscores

**Description rules (≤ 200 chars, single sentence):**
- Start with an action verb: "Analyses…", "Generates…", "Converts…", "Builds…"
- Name the primary input and output explicitly

**Depth target:** 150–500 lines. Capture ALL the procedural detail from the source.
Every workflow step must reference a real NexusFlow tool — no vague verbs.

### Phase 4 — Write Skill to WorkDatabase and Register via API

The agent operates inside WorkDatabase and cannot write directly to the `skills/` folder.
Instead: write the draft to WorkDatabase, then register it through the NexusFlow skills API.

1. Write the SKILL.md draft locally so the user can inspect it:
   ```python
   write_file("skill_draft.md", skill_content)
   ```

2. Extract the skill name from the frontmatter (the `name:` field).

3. Register the skill via the NexusFlow API using `run_command`:
   ```python
   skill_name = "my-skill-name"   # from the name: field
   skill_desc = "One sentence description"  # from description: field
   # read back the instructions (everything after the frontmatter closing ---)
   instructions = ...  # the body text excluding the --- frontmatter block
   ```

   Call the save endpoint:
   ```bash
   run_command(
     'python -c "'
     'import urllib.request, json; '
     'data = json.dumps({\"name\": \"' + skill_name + '\", '
                       '\"description\": \"' + skill_desc + '\", '
                       '\"instructions\": open(\\\"skill_draft.md\\\").read(), '
                       '\"overwrite\": false}).encode(); '
     'req = urllib.request.Request(\"http://127.0.0.1:7860/api/skills\", '
                                   'data=data, '
                                   'headers={\"Content-Type\": \"application/json\"}, '
                                   'method=\"POST\"); '
     'res = urllib.request.urlopen(req); '
     'print(res.read().decode())'
     '"',
     timeout=15
   )
   ```

   **Alternative — use curl if available:**
   ```bash
   run_command(
     f'curl -s -X POST http://127.0.0.1:7860/api/skills '
     f'-H "Content-Type: application/json" '
     f'-d @skill_payload.json',
     timeout=15
   )
   ```

4. Parse the API response. If `"ok": true` → skill registered. If 409 (already exists),
   set `overwrite: true` and retry, or ask the user if they want to overwrite.

5. Confirm to the user:
   ```
   ✅ Skill "{skill_name}" has been registered successfully.

   You can activate it immediately:
   → Open the Skill Picker in the InputBar
   → Find and select "{skill_name}"

   The draft SKILL.md is also saved at: WorkDatabase/skill_draft.md
   ```

### Phase 5 — Offer Refinement

After saving, offer:
```
The skill is live. Would you like me to:
1. Add more detailed workflow steps for specific scenarios?
2. Include code examples for complex logic?
3. Add domain-specific decision tables?
4. Test the skill right now with a sample task?
```

If the user requests edits, regenerate the full skill content and re-register via the API
with `"overwrite": true`.

## Quality Gate
Before completing, verify:
- [ ] `skill_draft.md` written to WorkDatabase
- [ ] API registration call returned `{"ok": true}`
- [ ] Frontmatter has valid `name` (^[a-z0-9-]+$) and `description` (≤200 chars)
- [ ] Skill has at least 3 workflow phases
- [ ] Every phase step references a real NexusFlow tool
- [ ] Skill has "When to use", "Key rules", "Edge Cases", "Example invocations" sections
- [ ] Skill body is at least 80 lines

## Key rules
- **Read before writing** — always analyse source material thoroughly before drafting.
- **Concrete over abstract** — every step must reference a real tool call with parameters.
- **Preserve domain knowledge** — capture ALL the procedural detail, not a summary.
- **Ask when unclear** — if the source is ambiguous about a step, use `ask_user()`.
- **Depth over brevity** — a 300-line skill beats a 50-line skill for complex domains.
- **Register via API** — the agent cannot write to `skills/` directly; always use the HTTP endpoint.
- **One skill per run** — if the user wants multiple skills, do them one at a time.
- **Port awareness** — NexusFlow default port is 7860; use `http://127.0.0.1:7860`.

## Edge Cases to Handle
- No file uploaded and no URL given → `ask_user()` for description or file upload
- Source material very short (< 200 chars) → ask for more detail; build best-effort skill
- Source material is in Chinese → write the skill in Chinese with English tool names
- Proposed skill name conflicts with existing → append a suffix (`-v2`) or ask user
- Source is a Python/JS script → extract workflow logic, translate to NexusFlow tool steps
- URL is paywalled → use `search_web()` for a cached/summary version instead
- API call fails with connection error → write skill to WorkDatabase only and show path; tell user to register manually via SkillBuilder UI
- Skill body has no clear steps → ask user to describe the workflow more specifically

## Example invocations
- "Build a skill from the PDF I uploaded"
- "Create a skill for processing Excel sales reports — here's how we do it: [description]"
- "Turn this GitHub workflow YAML into a NexusFlow skill"
- "Make a skill from this URL: https://example.com/our-sop"
- "I want a skill that analyses survey data the way this document describes"
- "Add a new skill for writing grant proposals based on these guidelines"

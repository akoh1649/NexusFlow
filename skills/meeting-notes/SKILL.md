---
name: meeting-notes
description: Transforms raw meeting notes, transcripts (Zoom, Teams, Otter.ai, manual), or voice-memo text into a structured summary. Extracts decisions, action items (with owners and deadlines), open questions, blockers, risk flags, and next-meeting agenda. Handles multi-language input, recurring meeting history, and long transcripts. Outputs formatted markdown. No external API required.
---

# Meeting Notes Skill

## When to use
Activate when the user provides any of the following and wants a structured summary:
- Raw notes typed during a meeting (unformatted, stream-of-consciousness)
- Auto-generated transcript from Zoom, Teams, Google Meet, Otter.ai, or similar
- Voice memo transcription
- Chat log from a meeting channel (Slack, WeChat)
- Email thread summarizing a meeting
- "Process my meeting notes" (general request)
- "What were the action items from this meeting?"
- "Create a follow-up email based on these notes"

Also activate when user wants to:
- Compare with previous meeting notes to track progress on action items
- Generate a recurring meeting summary template
- Draft a meeting agenda from discussion points

## Workflow

### Phase 1 — Read and Assess
1. `read_file` the notes file, or accept pasted text.
2. Assess:
   - **Format**: raw notes vs auto-transcript (transcripts have speaker labels like "John: ...")
   - **Length**: short (<500 words), medium (500–3000), long (>3000 — chunk processing needed)
   - **Language**: English, Chinese, or mixed
   - **Meeting type**: standup, planning, retrospective, client call, executive review, technical design, interview, workshop
3. For very long transcripts (>3000 words): process in passes — first pass for metadata and action items, second pass for discussion depth.

### Phase 2 — Extract Metadata
Look for explicit mentions or infer from context:

```
Meeting metadata:
- Date: explicit mention, or file date, or "today"
- Title / Topic: explicit, or infer from subject line / first sentence
- Attendees: listed explicitly, or extracted from "John said...", speaker labels
- Duration: explicit mention or estimate from density of content
- Meeting type: infer from vocabulary (sprint → standup/planning, Q3 review → business review)
- Project / Team: mentioned explicitly or from context
```

If not found → use `[Unknown]` placeholders, never guess.

### Phase 3 — Extract Structured Content

Process the notes with this priority order:

**1. Decisions** — Definitive conclusions reached by the group.
Indicators: "we will", "decided to", "agreed to", "approved", "going with X", "confirmed", "settled on"
Format each as: clear statement of what was decided + rationale (1 sentence if given)
❌ Do NOT include: ongoing discussions, opinions, maybes, suggestions still under debate

**2. Action Items** — Tasks assigned to specific people with deadlines.
Indicators: "will do", "to do", "action:", "follow up", "owns", "responsible for", "by [date]", "next step"
Extract:
- Task description (specific enough to be actionable — not "look into it")
- Owner (named person or "TBD")
- Deadline (explicit date, "next week", "EOD Friday", or "TBD")
- Dependencies (blocked by another item?)

**3. Blockers / Risks** — Issues explicitly flagged as blocking progress or risky.
Indicators: "blocker", "blocked by", "at risk", "concern", "issue", "problem", "waiting on"
Include: who/what is blocking, estimated impact, who needs to resolve it

**4. Open Questions** — Explicitly unresolved issues left for later.
Indicators: "TBD", "unclear", "need to check", "question:", "who owns", "what about"
Do NOT include questions that were answered in the same meeting.

**5. Key Decisions Already Made (Context)**
For longer meetings: 2–3 sentences of background context that is important but not actionable.

**6. Next Steps / Next Meeting**
- Scheduled next meeting date/time (if mentioned)
- Agenda items carried forward
- Recurring cadence (if this is a recurring meeting)

### Phase 4 — Handle Transcripts Specially
For auto-transcripts with speaker labels:
```python
# Parse speaker contributions
import re
transcript = open(path).read()
turns = re.findall(r'([A-Za-z]+\s?[A-Za-z]*):\s+(.+?)(?=\n[A-Za-z]|$)', transcript, re.DOTALL)

# Identify who says what (for attribution in action items)
# e.g., "John: I'll handle the deployment" → action item, owner: John
```

Sanitize filler words and transcript artifacts:
- Remove `[inaudible]`, `[crosstalk]`, "um", "uh", "like, you know" (frequency cleanup, not all instances)
- Fix obvious transcription errors using context

### Phase 5 — Cross-reference with Previous Meetings (if available)
1. `list_files("")` to find previous `meeting_summary_*.md` files.
2. If previous summaries exist:
   - Find action items from last meeting — check if they appear resolved, in-progress, or missing
   - Add a "Previous Action Items Status" section: ✅ Done / 🔄 In progress / ❌ Not addressed

### Phase 6 — Write Output
`write_file("meeting_summary_<date>.md", ...)`:

```markdown
# Meeting Summary
**Meeting:** Sprint Planning — Project NexusFlow  
**Date:** 2025-03-13 (Thursday)  
**Duration:** ~60 min  
**Attendees:** Alice Chen (PM), Bob Wang (Dev Lead), Carol Liu (Design), Dave Zhang (QA)  
**Type:** Sprint Planning  

---

## ✅ Decisions Made
1. **Adopt WebSocket-first architecture** — REST polling deprecated in favour of WS for all real-time features. Alice confirmed budget for infra upgrade.
2. **Launch date moved to April 5** — agreed due to QA backlog; stakeholders notified by Alice.

---

## 📋 Action Items
| # | Task | Owner | Due | Depends On |
|---|------|-------|-----|------------|
| 1 | Set up WS load balancer on staging | Bob | Mar 17 | Infra ticket #342 |
| 2 | Design new notification panel mockups | Carol | Mar 18 | Decision #1 |
| 3 | Write end-to-end test plan for WS | Dave | Mar 20 | Bob's setup (#1) |
| 4 | Notify stakeholders of date change | Alice | Mar 14 | — |

---

## 🚧 Blockers / Risks
- **Infra ticket #342 not yet assigned** — blocking Bob's WS setup. Alice to escalate to DevOps.
- **QA resource constraint**: Dave working on 2 other projects; April 5 deadline at risk if scope doesn't change.

---

## ❓ Open Questions
- Who owns the API versioning decision? (Not resolved — carry to next meeting)
- What's the fallback plan if WS infra isn't ready by Apr 1?

---

## 📌 Context / Key Discussion Points
- Team discussed 3 architecture options (polling, long-polling, WS) and ruled out polling due to latency.
- Carol raised concern about mobile design complexity for new notification UI.

---

## ⏭️ Next Meeting
**Date:** March 20, 2025 (Thursday)  
**Agenda:**
- [ ] WS setup status (Bob)
- [ ] Mockup review (Carol)
- [ ] API versioning decision (carry-forward)

---

## 📊 Previous Action Items Status *(from Mar 6 meeting)*
- ✅ CI/CD pipeline setup — completed by Bob (Mar 10)
- 🔄 Design system documentation — Carol 60% done, due Mar 20
- ❌ Vendor contract review — not addressed, re-assigned to Alice
```

### Phase 7 — Optional Follow-up Drafts
If user requests follow-up content:

**Follow-up email draft:**
`write_file("followup_email.md", ...)`
- Subject line
- Brief recap (2–3 sentences)
- Action items table
- Next meeting reminder

**Slack/Teams message:**
`write_file("slack_summary.md", ...)`
- Condensed to 5–7 bullet points
- @mentions for action item owners

## Key rules
- **Never invent information** — if ownership or deadlines aren't in the notes, use `TBD`.
- **One action item per row** — don't bundle tasks.
- **Decisions ≠ discussions** — only include items where a conclusion was explicitly reached.
- **Language matching** — if notes are in Chinese, write summary in Chinese (unless English requested).
- **Transcripts > 3000 words** — process in chunks; don't miss items in the middle.
- **Filler-word cleanup** — for transcripts, clean obvious fillers but preserve meaning.
- **No hallucinated attendees** — only list people mentioned or inferred from speaker labels.

## Edge Cases to Handle
- Notes are a single long paragraph with no structure → parse by sentence, identify decision/action/question patterns
- No action items found → explicitly state "No action items identified" rather than leaving section empty
- Same person mentioned with different names (Bob / Robert / Mr. Wang) → unify into one name
- Meeting in mixed Chinese/English → produce bilingual output or follow the dominant language
- Follow-up already in notes ("Send to team") → convert to an action item
- Recurring meeting (standup): use compact format — skip "Key Discussion Points" section, keep only actions + blockers
- Very short meeting (<5 minutes / <200 words) → produce condensed 1-section summary
- Confidential content (salaries, personnel issues) → note "[Sensitive content redacted]" and skip those details

## Example invocations
- "Process these meeting notes and extract the action items"
- "Summarize this 2-hour Zoom transcript into a 1-page summary"
- "Compare today's notes with last week's — what action items are overdue?"
- "Draft a follow-up email based on this meeting"
- "Turn this wall of text into a proper meeting summary"
- "Write a recap for the team Slack channel"

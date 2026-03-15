---
name: report-compiler
description: Synthesizes a collection of raw notes, data files, markdown drafts, CSVs, or research fragments into a single polished, structured report. Supports multiple output formats (markdown, HTML with styling, executive brief) and domain templates (research, business, technical, grant). Deduplicates, cross-references, and produces a cohesive narrative with proper headings, statistics tables, and an appendix. No external API required.
---

# Report Compiler Skill

## When to use
Activate when the user has a collection of source materials and wants them unified into a report:
- Research notes → academic or internal research report
- Meeting summaries + data files → project status report or retrospective
- Customer feedback + metrics → business intelligence report
- Technical notes + code outputs → technical architecture or post-mortem report
- Interview transcripts + survey CSVs → qualitative/quantitative research report
- Weekly/monthly progress notes → periodic digest
- Grant application materials → grant report or proposal sections
- "Write a report from all these files" (general)

Also handles:
- "Write an executive summary from this folder"
- "Turn these notes into a whitepaper"
- "Compile a weekly digest from my notes"

## Workflow

### Phase 1 — Inventory and Categorize Sources
1. `list_files("")` recursively to find all source files.
2. Categorize each file:

```python
from pathlib import Path

categories = {
    'data': [],       # .csv, .json, .xlsx — contains numbers/tables
    'notes': [],      # .txt, .md — prose notes, may be unstructured
    'summaries': [],  # files named *summary*, *recap*, *report* — already structured
    'figures': [],    # .png, .jpg, .pdf — visual evidence
    'code': [],       # .py, .js — may contain results or analysis logic
    'other': [],
}

for f in all_files:
    ext = Path(f).suffix.lower()
    name = Path(f).stem.lower()
    if ext in ('.csv', '.json', '.xlsx', '.parquet'):
        categories['data'].append(f)
    elif ext in ('.md', '.txt') and any(w in name for w in ['summary','recap','notes','minutes']):
        categories['summaries'].append(f)
    elif ext in ('.md', '.txt'):
        categories['notes'].append(f)
    elif ext in ('.png', '.jpg', '.jpeg', '.pdf'):
        categories['figures'].append(f)
    ...
```

3. Read all text files. For data files, extract key statistics (row count, column names, key metrics).

### Phase 2 — Detect Report Type and Format
Infer report type from filenames, content, and user request:

| Detected context | Report template |
|-----------------|-----------------|
| Research notes + methodology mentions | Academic/research report |
| Meeting summaries + status files | Project status report |
| Customer data + metrics CSVs | Business intelligence report |
| Technical logs + architecture notes | Technical post-mortem or design doc |
| Survey data + interview notes | Qualitative research report |
| Weekly/monthly notes by date | Periodic digest |
| Grant-related keywords | Grant progress report |

Ask the user if ambiguous between 2+ templates.

### Phase 3 — Build Outline
Before writing, construct the report outline mentally:

**Academic/Research:**
```
1. Executive Summary
2. Introduction / Background
3. Methodology
4. Findings (subsections per major theme/source)
5. Analysis and Interpretation
6. Conclusions and Recommendations
7. Limitations
8. References
9. Appendix (raw data tables, source list)
```

**Business/Project Status:**
```
1. Executive Summary (traffic-light status)
2. Progress vs. Plan (table)
3. Key Achievements This Period
4. Risks and Issues
5. Decisions Required
6. Next Steps
7. Metrics Dashboard
8. Appendix
```

**Technical:**
```
1. Overview / TL;DR
2. System Context
3. Technical Findings
4. Root Cause / Analysis
5. Solutions / Recommendations (with implementation effort)
6. Action Items
7. Appendix (logs, configs, code snippets)
```

**Periodic Digest:**
```
1. This Week in Brief (5 bullets)
2. Completed Items
3. In Progress
4. Blocked / At Risk
5. Highlights / Wins
6. Upcoming
```

### Phase 4 — Synthesize, Don't Copy
For each section, synthesize across all relevant sources:
- **Identify themes**: cluster similar points across multiple files
- **Resolve conflicts**: if two sources contradict, note both perspectives
- **Extract statistics**: from data files, include specific numbers with source attribution
- **Chronological ordering**: for dated files, build narrative timeline
- **Deduplication**: if the same point appears in 3 notes, state it once (with note "mentioned in N sources")

**Anti-patterns to avoid:**
- Copying full paragraphs verbatim from source notes
- Repeating the same finding in multiple sections
- Leaving placeholder text (`[TODO]`, `[INSERT HERE]`)
- Writing vague summaries ("things went well overall")

### Phase 5 — Generate Statistics Tables from Data Files
For each `.csv`/`.json` in sources:
```python
import pandas as pd

for data_file in categories['data']:
    df = pd.read_csv(data_file)
    # Extract key summary statistics
    # Identify numeric metrics worth reporting
    # Generate a compact summary table for the report
```

Include in report as:
```markdown
| Metric | Value | Change vs. Prior Period |
|--------|-------|------------------------|
| Total revenue | $2.4M | +12% |
| Active users | 18,432 | +3% |
```

### Phase 6 — Write the Report

`write_file("report.md", ...)` — primary output.

**Markdown structure:**
```markdown
# Report Title
**Period:** YYYY-MM-DD to YYYY-MM-DD  
**Prepared by:** AI Report Compiler  
**Sources:** N files  

---

## Executive Summary
*3–5 bullet points. No jargon. State the most important finding first.*

- Revenue grew 12% YoY driven by enterprise segment expansion
- Two critical blockers remain unresolved (see Section 4)
- Recommended action: approve Q2 budget increase by Mar 20

---

## [Section 2: Body sections per template]

...

---

## Appendix A: Source Files
| File | Type | Key Content |
|------|------|-------------|
| notes/interview_jan.md | Interview notes | 5 participant responses on UX pain points |
| data/metrics_q1.csv | Metrics | 47 rows, Q1 KPIs |
...

## Appendix B: Raw Data Tables
<detailed tables extracted from data files>
```

**Optional HTML output:**
`write_file("report.html", ...)` — if user requests HTML:
```html
<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<style>
  body { font-family: Georgia, serif; max-width: 900px; margin: 40px auto; color: #222; }
  h1 { border-bottom: 3px solid #2c5f8a; }
  h2 { color: #2c5f8a; }
  table { border-collapse: collapse; width: 100%; }
  th, td { border: 1px solid #ddd; padding: 8px; }
  th { background: #f0f4f8; }
  .summary-box { background: #f7f9fb; border-left: 4px solid #2c5f8a; padding: 12px; }
  .status-red   { color: #c0392b; font-weight: bold; }
  .status-amber { color: #d68910; font-weight: bold; }
  .status-green { color: #1e8449; font-weight: bold; }
</style>
</head>
<body>...</body>
</html>
```

### Phase 7 — Quality Review
Before finalizing, check:
- [ ] Executive summary contains no unexplained acronyms
- [ ] Every section has at least 2–3 substantive sentences (no empty shells)
- [ ] All statistics have a source attribution (inline or appendix)
- [ ] No contradictions between sections
- [ ] Action items (if any) have owners and deadlines
- [ ] Appendix lists all source files used

## Key rules
- **Synthesize, don't transcribe** — never copy more than 1–2 sentences verbatim from any source.
- **Executive Summary ≤ 150 words** — absolute maximum; this is not the place for detail.
- **Language matching** — if majority of sources are in Chinese, write in Chinese.
- **One report file** — don't produce separate per-source summaries unless user asks.
- **Cite sources inline** — use `*(Source: filename)*` for key claims, especially statistics.
- **Don't pad** — if sources are thin on a section, say "Limited information available on X" rather than filler.
- **Figures** — if PNG/chart files exist, reference them: `![Figure 1](charts/q1_revenue.png)` in markdown.

## Edge Cases to Handle
- Single source file → still produce full report structure with clear extraction sections
- All files are in Chinese → produce Chinese report with optional English title/summary
- Data files have no clean key metrics → describe column structure, skip stats table
- Files are timestamped over months → produce chronological narrative, highlight trends
- Sources conflict on a key fact → call it out explicitly: "Source A reports X; Source B reports Y — unclear which is correct"
- >20 source files → summarize by category in appendix, focus body on top-10 most relevant
- Notes contain sensitive info (names, financials) → redact PII following instructions, or flag and ask
- User provides a report template → follow it exactly, mapping source content to template sections

## Example invocations
- "Compile all my research notes into a report"
- "Turn these meeting summaries into a monthly digest"
- "Write a project status report from these files"
- "Create an executive brief from all the material in this folder"
- "Write a technical post-mortem report from these incident notes"
- "Compile a grant progress report from these research files"

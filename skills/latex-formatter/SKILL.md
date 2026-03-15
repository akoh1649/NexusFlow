---
name: latex-formatter
description: Converts documents in any format (markdown, plain text, Word notes, structured outlines) into professional academic LaTeX. Supports journal, conference (IEEE/ACM/NeurIPS/ICML/CVPR), thesis, and report formats. Handles sections, math environments, algorithm pseudocode, tables (booktabs), figures, BibTeX bibliography, multi-author affiliations, and hyperlinks. Tries to compile with pdflatex. No external API required.
---

# LaTeX Formatter Skill

## When to use
Activate when the user wants any of the following:
- Convert a draft document to LaTeX (any format input)
- Generate a LaTeX paper skeleton for a specific venue/class
- Format equations, algorithms, or tables in proper LaTeX
- Create a conference paper (IEEE, ACM, NeurIPS, ICML, CVPR, AAAI, ICLR)
- Write a thesis or dissertation chapter skeleton
- Fix a broken or incomplete `.tex` file
- Add proper BibTeX citations and bibliography
- Format a technical report or whitepaper

## Workflow

### Phase 1 — Read and Classify
1. `read_file` the source document (or accept pasted text).
2. Detect document type from keywords and structure:
   - **Journal article**: sections (Intro, Method, Experiments, Conclusion), single column
   - **Conference paper (2-col)**: IEEE/ACM style, 8–10 pages, `twocolumn`
   - **ML paper (NeurIPS/ICML/CVPR/ICLR)**: specific template, 8–9 pages, single column
   - **Thesis/dissertation**: chapters, multi-part structure
   - **Technical report**: flexible structure, often longer
3. Detect venue/class from any mention in the source.
4. Detect language (Chinese source → bilingual LaTeX with CJK support).

### Phase 2 — Select Template

**Standard academic article:**
```latex
\documentclass[12pt,a4paper]{article}
\usepackage[margin=2.5cm]{geometry}
\usepackage{amsmath,amssymb,amsthm}
\usepackage{graphicx,subcaption}
\usepackage{booktabs,multirow,tabularx}
\usepackage{algorithm,algpseudocode}
\usepackage{hyperref,url,doi}
\usepackage{natbib}
\usepackage{microtype}
\usepackage{xcolor,soul}
```

**IEEE conference (twocolumn):**
```latex
\documentclass[conference]{IEEEtran}
\usepackage{amsmath,graphicx,cite,url}
\usepackage{algorithm,algpseudocode}
\usepackage{hyperref}
```

**ACM conference:**
```latex
\documentclass[sigconf]{acmart}
```

**NeurIPS/ICML/ICLR:**
```latex
% NeurIPS 2025
\usepackage{neurips_2025}
```

**Chinese document:**
```latex
\documentclass[12pt]{article}
\usepackage[UTF8]{ctex}  % or xeCJK
\usepackage{amsmath,graphicx,booktabs}
```

**Thesis:**
```latex
\documentclass[12pt,oneside]{book}
\usepackage[margin=3cm,left=4cm]{geometry}
\usepackage{fancyhdr,titlesec,hyperref}
```

### Phase 3 — Convert Content

#### Headings
- `#` → `\section{}`
- `##` → `\subsection{}`
- `###` → `\subsubsection{}`
- `####` → `\paragraph{}`

#### Text formatting
- `**bold**` → `\textbf{}`
- `*italic*` → `\textit{}`
- `~~strikethrough~~` → `\sout{}` (ulem package)
- `code` → `\texttt{}`
- Code blocks → `verbatim` or `lstlisting` (listings package)

#### Mathematics
```latex
% Inline
$E = mc^2$

% Display equations (numbered)
\begin{equation}
    \mathcal{L} = -\sum_{i} y_i \log \hat{y}_i
    \label{eq:cross_entropy}
\end{equation}

% Multi-line aligned
\begin{align}
    f(x) &= \int_0^\infty e^{-t} t^{x-1} \, dt \\
         &= \Gamma(x)
\end{align}

% Theorems
\newtheorem{theorem}{Theorem}
\newtheorem{lemma}[theorem]{Lemma}
\newtheorem{proposition}[theorem]{Proposition}
```

#### Algorithms / Pseudocode
```latex
\begin{algorithm}[H]
\caption{Algorithm Name}
\label{alg:name}
\begin{algorithmic}[1]
\Require Input description
\Ensure Output description
\State Initialize $x \leftarrow 0$
\For{$i = 1$ to $N$}
    \If{condition}
        \State action
    \EndIf
\EndFor
\State \Return result
\end{algorithmic}
\end{algorithm}
```

#### Tables
Always use `booktabs` style:
```latex
\begin{table}[htbp]
\centering
\caption{Comparison of methods on benchmark.}
\label{tab:results}
\begin{tabular}{lcccc}
\toprule
Method & Accuracy & F1 & Params & FLOPs \\
\midrule
Baseline & 82.3 & 80.1 & 25M & 4.1G \\
\textbf{Ours} & \textbf{87.6} & \textbf{85.9} & 28M & 4.3G \\
\bottomrule
\end{tabular}
\end{table}
```

#### Figures
```latex
\begin{figure}[htbp]
\centering
\includegraphics[width=0.85\linewidth]{figures/arch.pdf}
\caption{Overview of the proposed architecture. The encoder maps input $x$ to latent $z$.}
\label{fig:architecture}
\end{figure}

% Subfigures
\begin{figure}[htbp]
\centering
\begin{subfigure}{0.48\linewidth}
    \includegraphics[width=\linewidth]{fig_a.pdf}
    \caption{Method A}
\end{subfigure}
\hfill
\begin{subfigure}{0.48\linewidth}
    \includegraphics[width=\linewidth]{fig_b.pdf}
    \caption{Method B}
\end{subfigure}
\caption{Comparison of methods.}
\label{fig:comparison}
\end{figure}
```

#### Bibliography
```bibtex
% references.bib
@article{vaswani2017attention,
  title={Attention is all you need},
  author={Vaswani, Ashish and others},
  journal={NeurIPS},
  year={2017}
}

@inproceedings{he2016deep,
  title={Deep residual learning for image recognition},
  author={He, Kaiming and others},
  booktitle={CVPR},
  year={2016}
}
```
In document:
```latex
\bibliographystyle{plainnat}   % or abbrvnat, ieeetr, apalike, unsrt
\bibliography{references}
```

#### Multi-author with affiliations
```latex
\author{
  First Author\textsuperscript{1} \and
  Second Author\textsuperscript{1,2} \and
  Third Author\textsuperscript{2}
}
\affiliation{
  \textsuperscript{1}University A, \textsuperscript{2}Institute B
}
```

### Phase 4 — Write Files
1. `write_file("paper.tex", ...)` — main LaTeX file
2. `write_file("references.bib", ...)` — BibTeX stubs for any cited works (scan source for author/year mentions)
3. If multiple sections: consider `write_file("sections/intro.tex", ...)` + `\input{}` in main
4. `write_file("Makefile", "all:\n\tpdflatex paper.tex\n\tbibtex paper\n\tpdflatex paper.tex\n\tpdflatex paper.tex\n")` — build script

### Phase 5 — Compile and Fix
```bash
pdflatex -interaction=nonstopmode paper.tex 2>&1 | grep -E "Error|Warning|Overfull" | head -20
bibtex paper 2>&1 | head -10
pdflatex -interaction=nonstopmode paper.tex 2>&1 | grep -E "Error|Warning" | head -10
```

**Common errors to auto-fix:**
- `Undefined control sequence` → check package includes
- `Missing $ inserted` → math outside math mode
- `Overfull \hbox` → add `\sloppy` or break long words with `\-`
- `Citation undefined` → check BibTeX key matches
- `Package hyperref Warning: Token not allowed` → sanitize special chars in titles/URLs

If pdflatex unavailable: note in output that `.tex` is ready and list required packages.

### Phase 6 — Quality Checklist
Before finalizing, verify:
- [ ] All `\label{}` have matching `\ref{}` or `\cite{}` usage
- [ ] No `\textbf{}` inside `\section{}` (redundant)  
- [ ] All figures have `\caption{}` and `\label{}`
- [ ] All tables use `\toprule/\midrule/\bottomrule` (no `\hline`)
- [ ] Bibliography compiles without "undefined citation" warnings
- [ ] No `\usepackage` conflicts (e.g., `hyperref` loaded last)

## Key rules
- **`hyperref` always loaded last** (before `cleveref` if used).
- **Tables: always `booktabs`**, never `\hline`.
- **Figures: always `[H]` or `[htbp]`**, always `\caption{}` and `\label{}`.
- **Math: always `amsmath`** — never bare `$` for display equations.
- **Never use deprecated packages**: `epsfig`, `latexsym`, `cite` (use `natbib`).
- **Chinese content**: use `\usepackage[UTF8]{ctex}` (XeLaTeX) or `xeCJK`.
- **For ML papers**: use the venue's official template file when specified.
- **Cross-references**: use `\cref{}` (cleveref) for smart "Figure~\ref{}" generation.

## Edge Cases to Handle
- Source has no structure at all → infer from content, create minimal skeleton
- Source contains LaTeX already → clean and complete it (fix errors, add missing packages)
- Images referenced but not present → use `\includegraphics[draft]{...}` placeholder
- Long tables that span pages → use `longtable` environment
- URLs in bibliography → use `\url{}` or `\href{}`; escape `%`, `_`, `#`
- Author count > 5 → use `et al.` shorthand in author field with `\etal` macro
- Mixed English/Chinese → XeLaTeX with `xeCJK` + `fontspec`
- Numbered references required → use `unsrt` or `ieeetr` bibliographystyle

## Example invocations
- "Convert my paper draft to LaTeX"
- "Format this as an IEEE conference paper"
- "Give me a NeurIPS 2025 paper skeleton"
- "Convert my Word notes to a proper thesis chapter"
- "Fix the LaTeX errors in this .tex file"
- "Add proper bibliography and citations to this paper"
- "Format this algorithm as LaTeX pseudocode"

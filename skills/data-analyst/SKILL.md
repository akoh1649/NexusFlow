---
name: data-analyst
description: Full-spectrum exploratory data analysis (EDA) on CSV, JSON, Excel, or Parquet files. Profiles data quality, computes statistics, detects outliers, runs correlation and time-series analysis, performs statistical significance testing, generates chart PNGs (histograms, scatter, heatmap, time-series, box plots), and writes a structured markdown report. Pure Python — no external API required.
---

# Data Analyst Skill

## When to use
Activate when the user wants any of the following on tabular data:
- Exploratory data analysis (EDA) or "understand this dataset"
- Summary statistics, distribution analysis
- Correlation or causation investigation
- Time-series trend or seasonality detection
- Outlier / anomaly detection
- Comparison between groups or segments
- "What's in this data?" or "Give me insights"
- Pre-modeling feature analysis
- Business metrics dashboard creation
- Multi-file join and cross-dataset analysis

Supported formats: CSV, JSON (records or lines), Excel (`.xlsx`, `.xls`), Parquet, TSV.

## Workflow

### Phase 1 — Discover
1. `list_files("")` to find all data files.
2. Note file sizes. Files >100MB: sample 50,000 rows. Files >500MB: sample 10,000 rows and warn the user.
3. Detect the primary file if multiple exist; ask if joining is intended.

### Phase 2 — Load and Profile
```python
import pandas as pd
import numpy as np
import warnings
warnings.filterwarnings('ignore')

# Smart loading with encoding detection
def load_file(path):
    ext = path.rsplit('.', 1)[-1].lower()
    if ext == 'csv':
        for enc in ['utf-8-sig', 'utf-8', 'gbk', 'latin-1']:
            try:
                return pd.read_csv(path, encoding=enc, on_bad_lines='skip', low_memory=False)
            except UnicodeDecodeError:
                continue
    elif ext in ('xlsx', 'xls'):
        return pd.read_excel(path, sheet_name=0)
    elif ext == 'json':
        return pd.read_json(path, lines=('lines' in open(path).read(200)))
    elif ext == 'parquet':
        return pd.read_parquet(path)

df = load_file('<path>')

# Profile
profile = {
    'shape': df.shape,
    'dtypes': df.dtypes.to_dict(),
    'null_counts': df.isnull().sum().to_dict(),
    'null_pct': (df.isnull().mean() * 100).round(1).to_dict(),
    'duplicates': df.duplicated().sum(),
    'numeric_cols': df.select_dtypes(include='number').columns.tolist(),
    'cat_cols': df.select_dtypes(include=['object','category']).columns.tolist(),
    'date_cols': df.select_dtypes(include='datetime').columns.tolist(),
}
```

Try to auto-detect date columns:
```python
for col in df.select_dtypes('object').columns:
    sample = df[col].dropna().head(100)
    try:
        pd.to_datetime(sample, infer_datetime_format=True)
        df[col] = pd.to_datetime(df[col], errors='coerce')
        profile['date_cols'].append(col)
    except: pass
```

### Phase 3 — Descriptive Statistics
```python
# Numeric columns
desc = df[profile['numeric_cols']].describe(percentiles=[.05,.25,.5,.75,.95]).round(3)

# Categorical cardinality
for col in profile['cat_cols']:
    n_unique = df[col].nunique()
    top5 = df[col].value_counts().head(5)

# Skewness and kurtosis (flag highly skewed columns)
for col in profile['numeric_cols']:
    skew = df[col].skew()
    kurt = df[col].kurt()
    # flag abs(skew) > 1 as "consider log-transform"
```

### Phase 4 — Outlier Detection
```python
# IQR method
for col in profile['numeric_cols']:
    Q1, Q3 = df[col].quantile([0.25, 0.75])
    IQR = Q3 - Q1
    outliers = df[(df[col] < Q1 - 1.5*IQR) | (df[col] > Q3 + 1.5*IQR)]
    # Report count and examples

# Z-score method for normally distributed columns
from scipy import stats
for col in profile['numeric_cols']:
    z = np.abs(stats.zscore(df[col].dropna()))
    extreme = (z > 3).sum()
```

### Phase 5 — Correlation Analysis
```python
import seaborn as sns
import matplotlib.pyplot as plt

num_df = df[profile['numeric_cols']].dropna()

if len(profile['numeric_cols']) >= 2:
    corr = num_df.corr(method='pearson')
    
    # Flag strong correlations (|r| > 0.7)
    strong_pairs = []
    for i in range(len(corr)):
        for j in range(i+1, len(corr)):
            r = corr.iloc[i, j]
            if abs(r) > 0.7:
                strong_pairs.append((corr.index[i], corr.columns[j], round(r, 3)))
    
    # Heatmap
    fig, ax = plt.subplots(figsize=(max(8, len(corr)), max(6, len(corr)-1)))
    sns.heatmap(corr, annot=True, fmt='.2f', cmap='RdYlGn', center=0,
                square=True, linewidths=0.5, ax=ax)
    ax.set_title('Correlation Matrix')
    plt.tight_layout()
    plt.savefig('charts/correlation_heatmap.png', dpi=150, bbox_inches='tight')
    plt.close()
```

### Phase 6 — Visualizations
Generate charts to `charts/` folder. Choose based on data characteristics:

**Always generate:**
- Correlation heatmap (if ≥2 numeric cols)
- Distribution histograms for top 5 most variable numeric cols
- Box plots for numeric cols to visualize outliers

**If date column detected:**
```python
# Time series: resample to sensible frequency
freq = 'D' if date_range.days < 180 else ('W' if date_range.days < 730 else 'ME')
ts = df.set_index(date_col)[key_metric].resample(freq).mean()
# Plot with rolling average overlay
```

**If categorical cols with 2–15 unique values:**
```python
# Bar chart of value counts
# Grouped stats: mean of numeric col per category
```

**If two numeric cols with strong correlation:**
```python
# Scatter plot with regression line (use scipy.stats.linregress)
```

**Chart styling (apply to all):**
```python
plt.rcParams.update({'figure.dpi': 150, 'font.size': 10,
                     'axes.spines.top': False, 'axes.spines.right': False})
```

### Phase 7 — Statistical Tests (when relevant)
```python
from scipy import stats

# Normality test (Shapiro-Wilk for n<5000, D'Agostino for larger)
stat, p = stats.shapiro(col_data) if len(col_data) < 5000 else stats.normaltest(col_data)

# Group comparison: if a categorical column exists
# t-test (2 groups), ANOVA (3+ groups)
groups = [group[metric].dropna() for _, group in df.groupby(cat_col)]
if len(groups) == 2:
    stat, p = stats.ttest_ind(*groups)
elif len(groups) > 2:
    stat, p = stats.f_oneway(*groups)
# Report: "Groups differ significantly (p=0.003)" or "No significant difference (p=0.42)"
```

### Phase 8 — Write Report
`write_file("analysis_report.md", ...)`:

```markdown
# Data Analysis Report: <filename>
**Generated:** <date>  **Rows:** N  **Columns:** M

## Executive Summary
3–5 bullet points: most important findings in plain language.

## Dataset Overview
| Metric | Value |
|--------|-------|
| Shape | N rows × M cols |
| Missing values | X% overall (worst: col Y at Z%) |
| Duplicates | N rows |
| Numeric columns | list |
| Categorical columns | list |
| Date range | YYYY-MM-DD to YYYY-MM-DD |

## Key Statistics
<describe() table for numeric cols>

## Distribution Insights
- Col A: right-skewed (skew=2.3) — consider log-transform for modeling
- Col B: bimodal — possible sub-populations

## Outliers
- Col C: 47 outliers (IQR method) — values above 9,800 likely data entry errors

## Correlation Insights
- Strong positive: revenue ↔ units_sold (r=0.94)
- Moderate negative: price ↔ conversion_rate (r=-0.61)

## Time Series Findings (if applicable)
- Clear upward trend in Q3–Q4
- Weekly seasonality detected (higher on weekdays)

## Statistical Tests
- Groups (A vs B): significantly different mean scores (t-test p=0.003)

## Generated Charts
- `charts/correlation_heatmap.png`
- `charts/distribution_revenue.png`
- `charts/timeseries_sales.png`
- `charts/boxplot_outliers.png`

## Recommendations for Next Steps
1. Investigate outliers in Col C — likely data quality issue
2. Explore the revenue ↔ units_sold relationship further
3. Consider segmenting analysis by Category before modeling
```

## Key rules
- **Never hardcode paths** — always `list_files` first.
- **Sample large files** (>100MB) — warn the user before sampling.
- **All outputs in task folder** — charts in `charts/` subfolder.
- **Handle missing data gracefully** — `dropna()` before stats, report null counts clearly.
- **Scipy is optional** — if unavailable, skip statistical tests and note it.
- **Seaborn is optional** — if unavailable, use pure matplotlib for heatmap.
- **Multi-sheet Excel** — analyze each sheet separately, note in report.
- **JSON with nested structure** — flatten with `pd.json_normalize` before profiling.
- **Zero-variance columns** — flag and exclude from correlation analysis.

## Edge Cases to Handle
- All-null column → flag in report, exclude from analysis
- Only one numeric column → skip correlation, focus on distribution
- Date column with mixed formats → coerce, report parse failures
- Categorical col with 1000+ unique values (like IDs) → skip bar charts, note as high-cardinality
- Negative values in "should be positive" columns (price, age) → flag as potential errors
- Dataset with only categorical columns → frequency analysis and chi-square tests
- Multi-file scenario → attempt joins on common columns if user mentions it

## Example invocations
- "Analyze sales.csv and show me the key trends"
- "What's wrong with this dataset? Check data quality"
- "Is there a correlation between price and conversion in this data?"
- "Give me a full EDA report — I need to understand this before modeling"
- "Detect anomalies in the transaction data"
- "Compare revenue between regions in this Excel file"

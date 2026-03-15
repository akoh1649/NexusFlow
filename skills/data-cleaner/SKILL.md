---
name: data-cleaner
description: Comprehensive data cleaning pipeline for CSV, Excel, JSON, and TSV files. Fixes encoding issues, normalizes column names, handles missing values (imputation strategies), removes duplicates, repairs mixed types, standardizes booleans/dates/categoricals, validates referential integrity, and produces a cleaned output file plus a detailed change log. Pure Python (pandas, openpyxl). No external API required.
---

# Data Cleaner Skill

## When to use
Activate when the user has data files with any of the following problems:
- Encoding errors or garbled text (Chinese, accented characters)
- Inconsistent or messy column headers (spaces, special chars, mixed case)
- Missing values that need imputation or flagging
- Duplicate rows or near-duplicate records
- Mixed data types in a column (e.g., numbers stored as strings, "N/A" mixed with integers)
- Inconsistent categorical values ("Yes"/"YES"/"y"/"1" all meaning the same thing)
- Malformed date strings ("01/02/2024" vs "2024-01-02" in the same column)
- Whitespace padding in string fields
- Outliers that are clearly data entry errors (negative ages, impossible values)
- Multiple sheets in Excel needing individual treatment
- General "my data is messy, please clean it" requests

## Workflow

### Phase 1 — Discover and Load
1. `list_files("")` to find data files.
2. Note file size, extension, encoding hints.
3. Load with maximum tolerance for errors:

```python
import pandas as pd
import numpy as np
import warnings
warnings.filterwarnings('ignore')

def smart_load(path):
    ext = path.rsplit('.', 1)[-1].lower()
    if ext == 'csv':
        # Try encodings in order of likelihood
        for enc in ['utf-8-sig', 'utf-8', 'gbk', 'gb18030', 'big5', 'latin-1', 'cp1252']:
            try:
                df = pd.read_csv(path, encoding=enc, on_bad_lines='warn',
                                 low_memory=False, skipinitialspace=True)
                print(f"Loaded with encoding: {enc}")
                return df, enc
            except (UnicodeDecodeError, pd.errors.ParserError):
                continue
        # Last resort: ignore errors
        return pd.read_csv(path, encoding='utf-8', errors='replace', on_bad_lines='skip'), 'utf-8 (errors replaced)'
    elif ext in ('xlsx', 'xls'):
        xl = pd.ExcelFile(path)
        if len(xl.sheet_names) > 1:
            return {name: xl.parse(name) for name in xl.sheet_names}, 'excel-multi'
        return xl.parse(xl.sheet_names[0]), 'excel'
    elif ext == 'json':
        try: return pd.read_json(path), 'json'
        except: return pd.read_json(path, lines=True), 'json-lines'
    elif ext == 'tsv':
        return pd.read_csv(path, sep='\t', encoding='utf-8', on_bad_lines='skip'), 'tsv'

df, encoding_used = smart_load('<path>')
```

### Phase 2 — Diagnose (Before Report)
Collect all issues into a structured log before making any changes:

```python
issues = []
original_shape = df.shape

# 1. Column name issues
bad_col_names = [c for c in df.columns if c != c.strip() or ' ' in c or 
                 any(ch in c for ch in ['(', ')', '/', '\\', '%', '#'])]

# 2. Null analysis
null_counts = df.isnull().sum()
null_pct = (df.isnull().mean() * 100).round(1)
high_null_cols = null_pct[null_pct > 30].index.tolist()  # >30% missing: flag for user

# 3. Duplicate rows
n_exact_dupes = df.duplicated().sum()

# 4. Mixed type detection
for col in df.columns:
    if df[col].dtype == object:
        non_null = df[col].dropna()
        numeric_mask = pd.to_numeric(non_null, errors='coerce').notna()
        if 0 < numeric_mask.mean() < 0.9:
            issues.append(f"Mixed types in '{col}': {numeric_mask.mean():.0%} numeric, rest string")

# 5. Inconsistent categoricals
for col in df.select_dtypes('object').columns:
    if df[col].nunique() < 20:
        vals = df[col].dropna().unique()
        normalized = {v.strip().lower() for v in vals if isinstance(v, str)}
        if len(vals) > len(normalized):
            issues.append(f"'{col}': case/whitespace variants detected: {list(vals)[:10]}")

# 6. Date columns stored as strings
for col in df.select_dtypes('object').columns:
    sample = df[col].dropna().head(50)
    parsed = pd.to_datetime(sample, errors='coerce', infer_datetime_format=True)
    if parsed.notna().mean() > 0.8:
        issues.append(f"'{col}' appears to be dates stored as strings")

# 7. Impossible numeric values (domain-specific heuristics)
for col in df.select_dtypes('number').columns:
    col_lower = col.lower()
    if any(w in col_lower for w in ['age', 'year']) and (df[col] < 0).any():
        issues.append(f"'{col}': negative values ({(df[col]<0).sum()} rows) — likely errors")
    if any(w in col_lower for w in ['pct', 'percent', 'rate']) and (df[col] > 100).any():
        issues.append(f"'{col}': values >100 in percentage column")
```

### Phase 3 — Clean (with Change Log)
Apply fixes in this order (preserve all changes in `changes` list):

```python
changes = []

# Step 1: Normalize column names
df.columns = (
    df.columns.str.strip()
    .str.lower()
    .str.replace(r'[^\w\s]', '', regex=True)  # remove special chars
    .str.replace(r'\s+', '_', regex=True)       # spaces → underscores
    .str.strip('_')
)
if any(bad_col_names):
    changes.append(f"Normalized {len(bad_col_names)} column names")

# Step 2: Strip whitespace from all string cells
for col in df.select_dtypes('object').columns:
    before = df[col].str.strip().ne(df[col]).sum()
    df[col] = df[col].str.strip()
    if before > 0:
        changes.append(f"Stripped whitespace from '{col}': {before} cells affected")

# Step 3: Replace blank strings and known NA representations
na_values = ['', 'N/A', 'n/a', 'NA', 'nan', 'NaN', 'NULL', 'null', 'None', '-', '--', '?', 'undefined']
for col in df.select_dtypes('object').columns:
    before = df[col].isnull().sum()
    df[col].replace(na_values, np.nan, inplace=True)
    after = df[col].isnull().sum()
    if after > before:
        changes.append(f"Converted {after-before} placeholder strings to NaN in '{col}'")

# Step 4: Drop fully-null columns
empty_cols = df.columns[df.isnull().all()].tolist()
if empty_cols:
    df.drop(columns=empty_cols, inplace=True)
    changes.append(f"Dropped {len(empty_cols)} entirely-null columns: {empty_cols}")

# Step 5: Drop exact duplicate rows
n_before = len(df)
df.drop_duplicates(inplace=True)
if len(df) < n_before:
    changes.append(f"Removed {n_before - len(df)} exact duplicate rows")

# Step 6: Parse date strings
for col in df.select_dtypes('object').columns:
    sample = df[col].dropna().head(100)
    parsed_sample = pd.to_datetime(sample, errors='coerce', infer_datetime_format=True)
    if parsed_sample.notna().mean() > 0.8:
        df[col] = pd.to_datetime(df[col], errors='coerce', infer_datetime_format=True)
        n_failed = df[col].isnull().sum()
        changes.append(f"Parsed '{col}' as datetime ({n_failed} unparseable → NaT)")

# Step 7: Normalize booleans
bool_map = {'yes': True, 'no': False, 'true': True, 'false': False,
            'y': True, 'n': False, '1': True, '0': False, 't': True, 'f': False}
for col in df.select_dtypes('object').columns:
    col_vals_lower = df[col].dropna().str.lower().unique()
    if set(col_vals_lower).issubset(set(bool_map.keys())):
        df[col] = df[col].str.lower().map(bool_map)
        changes.append(f"Converted '{col}' to boolean")

# Step 8: Fix mixed-type numeric columns
for col in df.select_dtypes('object').columns:
    converted = pd.to_numeric(df[col], errors='coerce')
    success_rate = converted.notna().mean()
    if success_rate > 0.9:  # >90% parseable as number
        df[col] = converted
        changes.append(f"Converted '{col}' from mixed-type to numeric (success rate: {success_rate:.0%})")

# Step 9: Impute missing values (conservative strategy)
for col in df.columns:
    n_null = df[col].isnull().sum()
    if n_null == 0:
        continue
    pct = n_null / len(df)
    
    if pct > 0.5:
        changes.append(f"WARNING: '{col}' has {pct:.0%} missing — NOT imputed, left as-is")
        continue
    
    if df[col].dtype in ('float64', 'int64'):
        fill_val = df[col].median()
        strategy = 'median'
    elif df[col].dtype == 'object':
        fill_val = df[col].mode().iloc[0] if not df[col].mode().empty else 'unknown'
        strategy = 'mode'
    elif pd.api.types.is_datetime64_any_dtype(df[col]):
        continue  # Don't impute dates
    else:
        continue
    
    df[col].fillna(fill_val, inplace=True)
    changes.append(f"Imputed {n_null} nulls in '{col}' with {strategy} ({fill_val})")

# Step 10: Reset index
df.reset_index(drop=True, inplace=True)
```

### Phase 4 — Safety Gate
```python
drop_pct = 1 - (len(df) / original_shape[0])
if drop_pct > 0.5:
    # STOP and ask user before proceeding
    print(f"WARNING: {drop_pct:.0%} of rows would be affected. Pausing for user confirmation.")
    # write_file("cleaning_preview.md", ...) with proposed changes
    # ask user: "Proceed with cleaning? (yes/no)"
```

### Phase 5 — Write Outputs
1. `write_file("data_clean.csv", df.to_csv(index=False))` — cleaned file
2. If Excel input: `write_file("data_clean.xlsx", ...)` using openpyxl
3. `write_file("data_quality_report.md", ...)`:

```markdown
# Data Quality Report: <filename>
**Original shape:** N rows × M cols  **After cleaning:** N' rows × M' cols

## Encoding
- Detected: <encoding_used>

## Issues Found
| Issue | Count | Columns |
|-------|-------|---------|
| Null values | N | col_a, col_b |
| Duplicate rows | N | — |
| Mixed types | N cols | col_c |
| Inconsistent categoricals | N cols | col_d |

## Changes Applied
1. Normalized 5 column names (spaces → underscores)
2. Stripped whitespace: 234 cells across 6 columns
3. Converted 18 "N/A"/"null" strings to NaN
4. Removed 12 exact duplicate rows
5. Parsed 'order_date' as datetime (3 unparseable → NaT)
6. Imputed 45 nulls in 'price' with median (42.50)
...

## Columns Requiring Manual Review
- 'region': 42% missing — not imputed, verify with data owner
- 'notes': free text, not cleaned

## Data After Cleaning
<describe() table>

## Rows with Remaining Issues
<sample of rows that still have nulls or suspect values>
```

## Key rules
- **Never modify the original file** — always write to `data_clean.csv` (or `data_clean.xlsx`).
- **Log every change** — never silently drop data; every removed row logged with reason.
- **50% gate** — if more than 50% of rows would be dropped/changed, stop and ask the user.
- **Don't impute >50% missing columns** — flag them for manual review instead.
- **Multi-sheet Excel** — process each sheet independently, output as multi-sheet Excel.
- **Don't impute date columns** — NaT is safer than a guessed date.
- **Preserve original data types where possible** — don't force float on integer columns.

## Edge Cases to Handle
- Empty file → report immediately, don't crash
- All rows duplicates (e.g., header repeated) → ask user before wholesale deletion
- Column names that become identical after normalization → deduplicate with `_1`, `_2` suffix
- File with only 1 row → skip imputation, just normalize headers
- Binary/blob columns → detect and skip (e.g., base64 encoded strings)
- Numeric columns with currency symbols ("$1,234.56") → strip symbols, convert to float
- Percentage strings ("45.2%") → strip %, divide by 100 or convert to float as-is (ask user)
- Negative indices after deduplication → always `reset_index(drop=True)`

## Example invocations
- "Clean this CSV — it has messy headers and missing values"
- "Fix the encoding issue in this Chinese data file"
- "Normalize my survey export — 'yes/no/Y/N' are all mixed up"
- "Remove duplicates and impute the missing prices"
- "Standardize the date formats in this file"
- "My Excel file has 5 sheets, clean them all"

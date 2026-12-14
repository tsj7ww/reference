# Polars Tutorial: Beginner → Intermediate → Expert

> Written for **Polars 2.x** (tested on 2.2) with PyArrow 26.
> Every code block uses one small example dataset, so you can paste the blocks in order and run them.

---

## Contents

**Beginner**
1. What Polars is (and why it's fast)
2. Install and first DataFrame
3. The 5 core verbs: `select`, `filter`, `with_columns`, `sort`, `group_by`
4. Expressions: the big idea
5. Missing data
6. Joins
7. Reading and writing files

**Intermediate**

8. Lazy mode: the key to speed
9. Getting data from anywhere (files, cloud, databases, the web, lakes)
10. PyArrow integration
11. Window functions, conditions, strings, and dates
12. Time series
13. Reshaping: pivot, unpivot, explode
14. SQL in Polars

**Expert**

15. Memory efficiency playbook
16. Compute efficiency playbook
17. Out-of-core and streaming at scale
18. Statistics with Polars
19. Machine learning workflows
20. Cheat sheet

---

# 🟢 BEGINNER

## 1. What Polars is (and why it's fast)

Polars is a DataFrame library (like pandas) written in Rust. Here's why it's fast:

| Feature | What it means for you |
|---|---|
| **Uses all your CPU cores** | Work runs in parallel automatically |
| **Columnar (Apache Arrow) memory** | Data is stored efficiently and is cheap to share with other tools |
| **Lazy query optimizer** | Polars rewrites your query to do less work |
| **Streaming engine** | It can process data larger than your RAM |
| **No index** | Simpler mental model; rows are just rows |

**Rule of thumb:** if you think in *columns* and *expressions*, Polars will be fast. If you loop over rows in Python, it will be slow.

---

## 2. Install and first DataFrame

```bash
pip install polars pyarrow
# optional extras
pip install "polars[all]"      # everything (cloud, excel, database, etc.)
```

```python
import polars as pl
import datetime as dt

df = pl.DataFrame({
    "name":   ["Ana", "Ben", "Cara", "Dev"],
    "city":   ["NY", "LA", "NY", "SF"],
    "age":    [25, 32, 41, None],
    "salary": [50.0, 80.0, 120.0, 65.0],
    "date":   [dt.date(2024, 1, 1), dt.date(2024, 1, 2),
               dt.date(2024, 2, 1), dt.date(2024, 3, 1)],
})

df.head(2)        # first rows
df.shape          # (rows, columns)
df.schema         # column names + data types
df.describe()     # quick summary statistics
df.glimpse()      # compact, transposed view
```

A **DataFrame** is a table. A **Series** is one column:

```python
s = df["salary"]          # a Series
s.mean()                  # 78.75
```

---

## 3. The 5 core verbs

These five methods cover about 80% of daily work.

```python
# 1. select: choose or compute columns
df.select("name", "age")

# 2. filter: keep rows that match a condition
df.filter(pl.col("age") > 30)

# 3. with_columns: add or replace columns (keeps all the others)
df.with_columns((pl.col("salary") * 1.1).alias("salary_raised"))

# 4. sort
df.sort("salary", descending=True)

# 5. group_by + agg: summarize by group
df.group_by("city").agg(
    pl.len().alias("people"),
    pl.col("salary").mean().alias("avg_salary"),
)
```

You can chain them together. Wrapping the chain in parentheses keeps it readable:

```python
result = (
    df
    .filter(pl.col("age") > 20)
    .with_columns((pl.col("salary") / 12).alias("monthly"))
    .sort("monthly", descending=True)
    .select("name", "monthly")
)
```

---

## 4. Expressions: the big idea

An **expression** is a recipe for a column. `pl.col("salary") * 2` doesn't compute anything by itself. It describes what to do, and Polars runs it when you put it inside a verb (`select`, `with_columns`, `filter`, `agg`).

```python
pl.col("salary")                 # one column
pl.col("age", "salary")          # several columns
pl.all()                         # every column
pl.col(pl.Float64)               # every column of a type
pl.lit(5)                        # a constant value
pl.len()                         # row count
```

Expressions can be combined freely:

```python
df.select(
    pl.col("salary").mean().alias("mean"),
    pl.col("salary").max().alias("max"),
    (pl.col("salary") / pl.col("salary").sum()).alias("share"),
)
```

> ⚠️ **Name clash rule:** two expressions can't produce the same output name.
> Use `.alias("new_name")` to fix the "duplicate output name" error.

**Why this matters:** Polars runs independent expressions **in parallel** and can optimize them. This is the main reason it's fast.

---

## 5. Missing data

Polars uses `null` for missing values. (`NaN` is a separate thing that only applies to floats.)

```python
df.null_count()                                  # nulls per column
df.drop_nulls()                                  # drop rows with any null
df.drop_nulls(subset=["age"])                    # only check certain columns
df.fill_null(0)                                  # fill with a value
df.with_columns(pl.col("age").fill_null(strategy="mean"))
df.with_columns(pl.col("age").fill_null(strategy="forward"))
df.with_columns(pl.col("age").interpolate())     # linear fill
df.filter(pl.col("age").is_null())               # find the missing rows
```

---

## 6. Joins

```python
states = pl.DataFrame({"city": ["NY", "LA"], "state": ["NY", "CA"]})

df.join(states, on="city", how="left")    # keep all rows from df
df.join(states, on="city", how="inner")   # only matching rows
df.join(states, on="city", how="anti")    # rows in df with NO match
df.join(states, on="city", how="semi")    # rows in df WITH a match (no new columns)
```

Other `how` options include `"full"` and `"cross"`.

---

## 7. Reading and writing files

```python
# Write
df.write_csv("people.csv")
df.write_parquet("people.parquet")   # ✅ best default format
df.write_ndjson("people.ndjson")

# Read (eager: loads everything now)
pl.read_csv("people.csv", try_parse_dates=True)
pl.read_parquet("people.parquet", columns=["name", "age"])  # only load what you need
pl.read_ndjson("people.ndjson")
pl.read_excel("book.xlsx", sheet_name="Sheet1")             # needs fastexcel
```

> 💡 **Use Parquet whenever you can.** It's compressed and typed, Polars can read just the columns it needs, and it can skip parts of the file it doesn't need. CSV can do none of this.

---

# 🟡 INTERMEDIATE

## 8. Lazy mode: the key to speed

So far everything has been **eager**: each line runs immediately.
**Lazy** mode builds the whole plan first, optimizes it, and then runs it once.

```python
lf = (
    pl.scan_parquet("people.parquet")        # scan_* = lazy (read_* = eager)
    .filter(pl.col("age") > 30)
    .select("name", "age")
)

lf.explain()        # see the optimized plan
out = lf.collect()  # run it → DataFrame
```

`explain()` shows the optimizer at work:

```
Parquet SCAN [people.parquet]
PROJECT 2/5 COLUMNS          ← only reads 2 columns  (projection pushdown)
SELECTION: col("age") > 30   ← filters while reading  (predicate pushdown)
```

**What the optimizer does for you:**

| Optimization | Plain English |
|---|---|
| Projection pushdown | Reads only the columns you use |
| Predicate pushdown | Filters rows while reading, before they reach memory |
| Slice pushdown | `.head(10)` stops reading early |
| Common subexpression elimination | Computes repeated expressions once |
| Join/aggregation reordering | Does cheap steps first |

To make an existing DataFrame lazy, use `df.lazy()`. To run several lazy queries in parallel and share their work, use `pl.collect_all([lf1, lf2])`.

> ✅ **Habit to build:** start with `scan_*`, chain everything, and call `.collect()` once at the end.

---

## 9. Getting data from anywhere

### Local files and folders (globs)

```python
pl.scan_parquet("data/*.parquet")                # many files at once
pl.scan_csv("logs/2024-*.csv")
pl.scan_ndjson("events.ndjson")
pl.scan_ipc("data.arrow")                        # Arrow IPC / Feather
```

### Hive-partitioned folders (`year=2024/month=01/...`)

```python
lf = pl.scan_parquet("sales/", hive_partitioning=True)
lf.filter(pl.col("year") == 2024).collect()      # skips the other folders entirely
```

### Cloud storage (S3, GCS, Azure)

Use the same functions with a cloud URL. Credentials are picked up automatically from your environment, or you can pass them explicitly:

```python
lf = pl.scan_parquet("s3://my-bucket/sales/*.parquet")

lf = pl.scan_parquet(
    "s3://my-bucket/sales/*.parquet",
    storage_options={
        "aws_access_key_id": "...",
        "aws_secret_access_key": "...",
        "aws_region": "us-east-1",
    },
)
# Also: "gs://bucket/..."  and  "az://container/..."  or  "abfss://..."
```

Lazy scans on cloud files are especially valuable: projection and predicate pushdown mean Polars **downloads less data**.

### HTTP / web

```python
pl.read_csv("https://example.com/data.csv")
pl.scan_parquet("https://example.com/data.parquet")
```

### Databases

```python
# Fastest: a connection URI (uses ConnectorX or ADBC under the hood)
pl.read_database_uri(
    "SELECT * FROM orders WHERE year = 2024",
    uri="postgresql://user:pass@host:5432/db",
)

# Parallel read: split by a numeric column
pl.read_database_uri(
    "SELECT * FROM orders",
    uri="postgresql://user:pass@host:5432/db",
    partition_on="order_id", partition_num=8,
)

# Any existing connection (SQLAlchemy, sqlite3, DuckDB, ...)
import sqlite3
conn = sqlite3.connect("local.db")
pl.read_database("SELECT * FROM t", connection=conn)

# Write back
df.write_database("people", connection="sqlite:///local.db")
```

> 💡 Put filters in the **SQL query** so the database does the filtering and sends less data.

### Data lakes (Delta Lake and Apache Iceberg)

```python
pl.scan_delta("s3://lake/table")        # pip install deltalake
pl.scan_iceberg(iceberg_table)          # pip install pyiceberg
lf.sink_delta("s3://lake/table")        # write lazily
```

### Other sources

```python
pl.read_excel("file.xlsx")                       # Excel
pl.read_clipboard()                              # spreadsheet copy-paste
pl.from_pandas(pandas_df)                        # pandas
pl.from_numpy(arr, schema=["x", "y"])            # NumPy
pl.from_dicts([{"a": 1}, {"a": 2}])              # Python dicts / JSON APIs
pl.from_arrow(arrow_table)                       # Arrow (see next section)
```

**Tip:** `include_file_paths="source"` on a scan adds a column that tells you which file each row came from.

---

## 10. PyArrow integration

Polars stores data in the **Apache Arrow** columnar format. Because of this, moving data between Polars and Arrow-based tools is usually **zero-copy**: no data is duplicated.

### Converting back and forth

```python
import pyarrow as pa

table = df.to_arrow()              # Polars → pyarrow.Table (zero-copy for most types)
df2   = pl.from_arrow(table)       # pyarrow.Table → Polars
```

### Scanning PyArrow datasets

`pyarrow.dataset` supports many layouts and filesystems. Polars can scan one lazily and still push filters down:

```python
import pyarrow.dataset as ds

dataset = ds.dataset("sales/", format="parquet", partitioning="hive")
lf = pl.scan_pyarrow_dataset(dataset)
lf.filter(pl.col("year") == 2024).select("amount").collect()
```

### pandas via Arrow (fast, low memory)

```python
pdf = df.to_pandas(use_pyarrow_extension_array=True)  # Arrow-backed pandas, avoids copies
df3 = pl.from_pandas(pdf)
```

### Why it matters: the Arrow ecosystem

Because everything speaks Arrow, you can pass data between these tools with little or no copying:

```
Polars ⇄ PyArrow ⇄ DuckDB ⇄ pandas (Arrow-backed) ⇄ Spark ⇄ Delta/Iceberg ⇄ ADBC databases
```

```python
import duckdb
duckdb.sql("SELECT city, avg(salary) FROM df GROUP BY city").pl()  # DuckDB reads df directly
```

**Arrow-friendly file formats:** Parquet (storage) and Arrow IPC/Feather (`write_ipc`, `scan_ipc`), which is very fast to read and can be memory-mapped.

---

## 11. Window functions, conditions, strings, and dates

### `over()`: group statistics without collapsing rows

```python
df.with_columns(
    pl.col("salary").mean().over("city").alias("city_avg"),
    (pl.col("salary") - pl.col("salary").mean().over("city")).alias("vs_city"),
    pl.col("salary").rank(descending=True).over("city").alias("rank_in_city"),
)
```

### `when / then / otherwise`: if-else logic

```python
df.with_columns(
    pl.when(pl.col("age") >= 40).then(pl.lit("senior"))
      .when(pl.col("age") >= 30).then(pl.lit("mid"))
      .otherwise(pl.lit("junior"))
      .alias("level")
)
```

### Namespaces: `.str`, `.dt`, `.list`, `.struct`

```python
df.with_columns(
    pl.col("name").str.to_uppercase(),
    pl.col("name").str.contains("a").alias("has_a"),
    pl.col("date").dt.month().alias("month"),
    pl.col("date").dt.weekday().alias("weekday"),
)
```

---

## 12. Time series

```python
ts = df.sort("date")   # time operations need sorted data

# Resample into fixed windows (e.g., monthly totals)
ts.group_by_dynamic("date", every="1mo").agg(pl.col("salary").sum())

# Rolling statistics
ts.with_columns(pl.col("salary").rolling_mean(window_size=2).alias("roll2"))

# Shift / lag, percent change, exponential moving average
ts.with_columns(
    pl.col("salary").shift(1).alias("prev"),
    pl.col("salary").pct_change().alias("pct"),
    pl.col("salary").ewm_mean(alpha=0.5).alias("ewm"),
)

# As-of join: match each row to the nearest earlier timestamp
trades.join_asof(quotes, on="time", by="ticker")
```

---

## 13. Reshaping

```python
# Long → wide
df.pivot(on="city", index="name", values="salary")

# Wide → long
df.unpivot(index="name", on=["age", "salary"])

# Lists → rows
pl.DataFrame({"x": [[1, 2], [3]]}).explode("x")

# Structs → columns
packed = df.select(pl.struct("name", "age").alias("person"))   # 2 columns → 1 struct column
packed.unnest("person")                                         # back to 2 columns
```

---

## 14. SQL in Polars

If you prefer SQL, Polars can run it, and it goes through the same optimizer:

```python
df.sql("SELECT city, AVG(salary) AS avg FROM self GROUP BY city")

ctx = pl.SQLContext(people=df, states=states)
ctx.execute("""
    SELECT p.name, s.state
    FROM people p JOIN states s USING (city)
""").collect()
```

---

# 🔴 EXPERT

## 15. Memory efficiency playbook

### 1. Measure first

```python
df.estimated_size("mb")
```

### 2. Use the smallest correct data types

| Instead of | Use | Savings |
|---|---|---|
| `Int64` for small counts | `Int8` / `Int16` / `UInt32` | 2–8× |
| `Float64` for features | `Float32` | 2× |
| Repeated strings ("NY", "LA"...) | `pl.Categorical` or `pl.Enum([...])` | Often 5–20× |
| Date strings | `pl.Date` / `pl.Datetime` | Big |

```python
df = df.with_columns(
    pl.col("city").cast(pl.Enum(["NY", "LA", "SF"])),  # fixed, known values → Enum
    pl.col("age").cast(pl.Int8),
    pl.col("salary").cast(pl.Float32),
)

# Set types when reading, so the data never takes up the larger size at all
pl.scan_csv("big.csv", schema_overrides={"city": pl.Categorical, "age": pl.Int16})
```

> **Enum vs Categorical:** use `Enum` when you know all the values ahead of time. It's faster and strict about values. Use `Categorical` when you don't.

### 3. Never load what you don't need

- Use `scan_*` instead of `read_*` so projection and predicate pushdown can work.
- Filter **early** and select **early**.
- For Parquet, keep the default `statistics=True` when writing so later reads can skip row groups.

### 4. Stream instead of loading

```python
lf.collect(engine="streaming")                 # process in chunks
lf.sink_parquet("out.parquet")                 # write without materializing at all
for batch in lf.collect_batches(chunk_size=100_000):
    handle(batch)                              # hand chunks to another system
```

### 5. Avoid hidden copies

- Prefer `df.to_arrow()` and `pl.from_arrow()`, which are zero-copy, over going through Python objects.
- Use `to_pandas(use_pyarrow_extension_array=True)` when you need pandas.
- Avoid `.to_dicts()` / `.rows()` on big data: they create Python objects for every value.
- After many `vstack`/`concat` operations, call `df.rechunk()` once to defragment memory.

### 6. Store data efficiently

```python
df.write_parquet("out.parquet", compression="zstd", compression_level=3,
                 row_group_size=100_000)
```

---

## 16. Compute efficiency playbook

### The #1 rule: no Python inside the hot path

```python
# 🐌 Slow: Python runs once per row, on one core
df.with_columns(pl.col("salary").map_elements(lambda x: x * 2, return_dtype=pl.Float64))

# 🚀 Fast: native expression, parallel and vectorized
df.with_columns(pl.col("salary") * 2)
```

Polars even warns you (`PolarsInefficientMapWarning`) and suggests the native replacement.
If you truly need custom logic, use `map_batches` (vectorized NumPy on a whole column), or write a Rust **expression plugin**.

### Checklist

| Do | Why |
|---|---|
| Use lazy (`scan_*` … `.collect()`) | Lets the optimizer work |
| Put many expressions in **one** `with_columns` / `select` | They run in parallel |
| Use `pl.collect_all([...])` for several outputs | Shared scans and parallel execution |
| Use `.over()` instead of a group_by followed by a join | One pass instead of two |
| Use `Enum`/`Categorical` for join and group keys | Integer comparisons are cheaper than strings |
| Use `top_k` instead of `sort().head()` | Doesn't sort everything |
| Tell Polars when data is already sorted (`set_sorted`) | Enables faster algorithms |
| Avoid row loops and `iter_rows` | Single-threaded Python |
| Use `pipe()` for reusable steps | Keeps the plan lazy and composable |

### Threads and config

```python
pl.thread_pool_size()            # how many threads Polars uses
# Set BEFORE importing polars:  export POLARS_MAX_THREADS=8

with pl.Config(tbl_rows=20, tbl_cols=12):
    print(df)                    # display settings, applied temporarily
```

### GPU engine (NVIDIA)

```bash
pip install "polars[gpu]"
```
```python
lf.collect(engine="gpu")         # falls back to CPU for unsupported operations
```

### Inspect and debug plans

```python
lf.explain()                     # optimized plan as text
lf.explain(optimized=False)      # what you actually wrote
lf.show_graph()                  # visual plan (needs graphviz)
```

---

## 17. Out-of-core and streaming at scale

**A typical pipeline for data that's bigger than RAM:**

```python
(
    pl.scan_parquet("s3://raw/events/*.parquet")
    .filter(pl.col("event_date") >= dt.date(2024, 1, 1))
    .with_columns(pl.col("country").cast(pl.Categorical))
    .group_by("country", "event_date")
    .agg(pl.len().alias("events"), pl.col("revenue").sum())
    .sink_parquet("daily_summary.parquet")     # streams, never fully in memory
)
```

**Write partitioned output** (one folder per key) so later queries can skip data:

```python
df.lazy().sink_parquet(pl.PartitionBy("out/", key="city"), mkdir=True)
# out/city=NY/00000000.parquet, out/city=LA/... etc.

pl.scan_parquet("out/", hive_partitioning=True)   # read it back
```

`PartitionBy` also accepts `max_rows_per_file=` to split big partitions into several files.

---

## 18. Statistics with Polars

### Descriptive statistics

```python
df.describe()                                    # count, mean, std, min, quartiles, max

df.select(
    pl.col("salary").mean().alias("mean"),
    pl.col("salary").median().alias("median"),
    pl.col("salary").std().alias("std"),
    pl.col("salary").var().alias("var"),
    pl.col("salary").quantile(0.9).alias("p90"),
    pl.col("salary").skew().alias("skew"),
    pl.col("salary").kurtosis().alias("kurt"),
)
```

### Counts, correlation, covariance

```python
df["city"].value_counts(sort=True)
df.select(pl.corr("age", "salary"))                       # Pearson
df.select(pl.corr("age", "salary", method="spearman"))    # rank correlation
df.select(pl.cov("age", "salary"))
```

### Grouped statistics (all computed in one parallel pass)

```python
df.group_by("city").agg(
    pl.col("salary").mean().alias("mean"),
    pl.col("salary").std().alias("std"),
    pl.col("salary").quantile(0.5).alias("median"),
    pl.len().alias("n"),
)
```

### Binning (histograms and buckets)

```python
df.with_columns(
    pl.col("salary").bin_intervals([60, 100], labels=["low", "mid", "high"]).alias("band"),
    pl.col("salary").bin_quantiles(2, labels=["bottom", "top"]).alias("half"),
)
```

> In Polars 2.x, `cut`/`qcut` are deprecated in favor of `bin_intervals`/`bin_quantiles`.

### Outliers (IQR method), written as expressions

```python
q1, q3 = pl.col("salary").quantile(0.25), pl.col("salary").quantile(0.75)
iqr = q3 - q1
df.filter(pl.col("salary").is_between(q1 - 1.5 * iqr, q3 + 1.5 * iqr))
```

### Statistical tests

Polars handles the data preparation. Pass the columns to SciPy or statsmodels for the tests themselves:

```python
from scipy import stats
ny = df.filter(pl.col("city") == "NY")["salary"].to_numpy()
la = df.filter(pl.col("city") == "LA")["salary"].to_numpy()
stats.ttest_ind(ny, la)
```

---

## 19. Machine learning workflows

### Feature engineering with expressions

```python
features = df.with_columns(
    # standardize (z-score)
    ((pl.col("salary") - pl.col("salary").mean()) / pl.col("salary").std()).alias("salary_z"),
    # min-max scale
    ((pl.col("age") - pl.col("age").min()) / (pl.col("age").max() - pl.col("age").min())).alias("age_mm"),
    # log transform
    pl.col("salary").log1p().alias("salary_log"),
    # group-relative feature
    (pl.col("salary") / pl.col("salary").mean().over("city")).alias("salary_vs_city"),
    # lag feature
    pl.col("salary").shift(1).over("city").alias("prev_salary"),
    # date parts
    pl.col("date").dt.month().alias("month"),
)

# One-hot encoding
features = features.to_dummies("city")
```

> ⚠️ **Avoid data leakage:** compute means and standard deviations on the **training set only**, then apply them to the test set.

### Train/test split

```python
shuffled = df.sample(fraction=1.0, shuffle=True, seed=42)
n_train = int(0.8 * shuffled.height)
train, test = shuffled.head(n_train), shuffled.tail(-n_train)
```

Leakage-safe scaling:

```python
stats_ = train.select(pl.col("salary").mean().alias("mu"), pl.col("salary").std().alias("sd"))
mu, sd = stats_.row(0)
scale = ((pl.col("salary") - mu) / sd).alias("salary_z")
train, test = train.with_columns(scale), test.with_columns(scale)
```

### scikit-learn

Most scikit-learn models accept Polars DataFrames directly, and transformers can **output** Polars:

```python
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LinearRegression

X = train.select("age", "salary").fill_null(0)
y = train["salary"]

scaler = StandardScaler().set_output(transform="polars")   # returns a Polars DataFrame
X_scaled = scaler.fit_transform(X)

model = LinearRegression().fit(X_scaled, y)
```

### NumPy, PyTorch, JAX

```python
X = df.select("age", "salary").fill_null(0).to_numpy()          # NumPy array
X = df.select("age", "salary").cast(pl.Float32).to_numpy()      # Float32 for ML

# PyTorch
t = df.select("age", "salary").fill_null(0).to_torch()          # a tensor
ds = df.fill_null(0).to_torch("dataset", label="salary", features=["age"])  # a Dataset

# JAX
arr = df.select("age", "salary").fill_null(0).to_jax()
```

### XGBoost / LightGBM / CatBoost

These libraries accept Polars or Arrow input directly. Use `Categorical` columns for their native categorical handling.

### Large datasets for training

```python
# Build features lazily, stream them to disk once, then train from the Parquet file
(
    pl.scan_parquet("raw/*.parquet")
    .with_columns(...)              # feature expressions
    .sink_parquet("features.parquet")
)

# Or feed a model in batches
for batch in pl.scan_parquet("features.parquet").collect_batches(chunk_size=50_000):
    model.partial_fit(batch.drop("y").to_numpy(), batch["y"].to_numpy())
```

---

## 20. Cheat sheet

| Task | Polars |
|---|---|
| Pick columns | `df.select("a", "b")` |
| Filter rows | `df.filter(pl.col("a") > 1)` |
| New column | `df.with_columns((pl.col("a") * 2).alias("a2"))` |
| Rename | `df.rename({"a": "x"})` |
| Drop | `df.drop("a")` |
| Sort | `df.sort("a", descending=True)` |
| Group & summarize | `df.group_by("k").agg(pl.col("v").sum())` |
| Group value on each row | `pl.col("v").sum().over("k")` |
| If/else | `pl.when(cond).then(x).otherwise(y)` |
| Join | `df.join(other, on="k", how="left")` |
| Stack rows | `pl.concat([df1, df2])` |
| Unique | `df.unique(subset=["k"])` |
| Top N | `df.top_k(10, by="v")` |
| Row number | `df.with_row_index()` |
| Lazy read | `pl.scan_parquet("*.parquet")` |
| Run lazy | `.collect()` / `.collect(engine="streaming")` |
| Write without loading | `.sink_parquet("out.parquet")` |
| See the plan | `lf.explain()` |
| To/from Arrow | `df.to_arrow()` / `pl.from_arrow(t)` |
| To/from pandas | `df.to_pandas()` / `pl.from_pandas(p)` |
| To NumPy | `df.to_numpy()` |
| Memory used | `df.estimated_size("mb")` |

### pandas → Polars translation

| pandas | Polars |
|---|---|
| `df["new"] = df["a"] * 2` | `df.with_columns((pl.col("a") * 2).alias("new"))` |
| `df[df.a > 1]` | `df.filter(pl.col("a") > 1)` |
| `df.groupby("k")["v"].transform("mean")` | `pl.col("v").mean().over("k")` |
| `df.apply(f, axis=1)` | Rewrite as expressions (avoid row-wise functions) |
| `df.merge(o, on="k")` | `df.join(o, on="k")` |
| `pd.read_csv(...)` | `pl.scan_csv(...)` (lazy) |
| `df.melt(...)` | `df.unpivot(...)` |
| `.reset_index()` | Not needed (Polars has no index) |

---

### The 5 golden rules

1. **Think in expressions, not loops.**
2. **Go lazy:** `scan_*` → chain → `.collect()` once.
3. **Use Parquet** and the smallest correct data types.
4. **Filter and select early.** The optimizer helps, but it can't skip data you actually use.
5. **Stream** (`engine="streaming"`, `sink_*`) when data approaches the size of your RAM.

**Docs:** https://docs.pola.rs · **API reference:** https://docs.pola.rs/api/python/stable/

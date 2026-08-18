# Vendored dependencies

## `pandas_ta` 0.3.14b0

### Why this is vendored

**`pandas_ta` 0.3.14b0 can no longer be obtained from the internet.** The copies in this
directory were recovered from a local pip cache on 2026-08-16 and are, as far as we know,
the only surviving copies available to this project.

Two independent sources both disappeared:

1. **PyPI deleted the entire 0.3.x line.** The PyPI JSON API now lists exactly two
   releases for the `pandas-ta` project:

   ```
   ['0.4.67b0', '0.4.71b0']
   ```

   Both declare `Requires-Python >=3.12`. A `pip install pandas_ta` on this project's
   Python 3.11 therefore fails outright:

   ```
   ERROR: Ignored the following versions that require a different python version:
     0.4.67b0 Requires-Python >=3.12; 0.4.71b0 Requires-Python >=3.12
   ERROR: Could not find a version that satisfies the requirement pandas_ta (from versions: none)
   ERROR: No matching distribution found for pandas_ta
   ```

2. **Upstream GitHub is gone.** `https://github.com/twopirllc/pandas-ta` returns
   **HTTP 404** (both the repo page and the `/tags` and `/releases` API endpoints), even
   though the current PyPI metadata still lists it as the project `Repository`. There is
   no upstream tag to build 0.3.14b0 from.

### Why we can't just upgrade to 0.4.x

- It requires **Python 3.12+**; this project runs on **Python 3.11.9**.
- 0.4.x is an API rewrite, not a compatible bump.
- The live traders and the training pipeline must compute **identical** features. The
  feature pipeline calls `atr`, `er`, `rsi`, `ema`, `macd`, `bbands`, `adx` (and
  `strategy` in `src/v1/`). Any change in indicator implementation silently shifts the
  feature distribution the models were trained on.

Switching to the unrelated `ta` package is also not an option: `ta.er` (Kaufman
Efficiency Ratio) is **pandas_ta-specific** and has no equivalent there.

### The numpy 2.x `NaN` patch

`pandas_ta` 0.3.14b0 predates numpy 2.0. Exactly one file,
`pandas_ta/momentum/squeeze_pro.py`, line 2, does:

```python
from numpy import NaN as npNaN
```

numpy 1.x exposed `numpy.NaN` and `numpy.nan` as the same object. **numpy 2.0 removed the
capitalized alias.** This project pins `numpy==2.0.2`, so an unpatched install fails at
import time — not at call time, so it takes down every script that imports `pandas_ta`:

```
File "...\pandas_ta\momentum\squeeze_pro.py", line 2, in <module>
    from numpy import NaN as npNaN
ImportError: cannot import name 'NaN' from 'numpy'
```

The fix is to change that single line to lowercase:

```python
from numpy import nan as npNaN
```

This is **semantically identical** on numpy 1.x and numpy 2.x — it is not a behavior
change, and it does not alter any indicator output. `squeeze_pro.py` is the only file in
the package affected (verified by grepping the whole tree for `from numpy import .*NaN`).

`src/fix_library.py` applies this patch automatically and is idempotent.

---

## Contents

| Path | Description |
|---|---|
| `pandas_ta-0.3.14b0-py3-none-any.whl` | **Pristine, UNPATCHED** wheel, as built by pip. SHA-256 below. |
| `pandas_ta_0.3.14b0_patched/` | The **PATCHED** package tree (NaN→nan already applied), copied from a working `venv/Lib/site-packages/pandas_ta/`. |
| `pandas_ta-0.3.14b0.dist-info/` | Install metadata for the tree above. **Required** — see notes. `direct_url.json` deliberately removed. |

```
pandas_ta-0.3.14b0-py3-none-any.whl
  sha256  473058fda38867c1b8b4cce53442182bd379f4bab7aba6eb7b8d67c61040b4b3
  size    219770 bytes
  members 168
```

> **Note on `dist-info`:** `pandas_ta/__init__.py` calls
> `pkg_resources.get_distribution("pandas_ta")` at module scope, *outside* its
> `try/except DistributionNotFound`. Dropping the package tree into `site-packages`
> without the matching `dist-info/` directory raises `DistributionNotFound` on import.
> That is why the metadata is vendored alongside the tree.

> **Note on the removed `direct_url.json`:** pip originally wrote a
> `dist-info/direct_url.json` recording the absolute local path of the machine the wheel
> was built on. It has been **deliberately deleted** — this repository is public and the
> path contained a username. It is pip provenance metadata only; nothing imports or reads
> it.
>
> `RECORD` still lists the file (line 7). That stale entry is harmless and is left as pip
> wrote it: `pip show`, `pip check` and a full `pip uninstall pandas_ta` were all verified
> to work cleanly without the file present. **Do not "restore" `direct_url.json`** — the
> wheel's SHA-256 is recorded in this README, which is now its only in-repo record.

---

## Restoring on a new machine

Requires **Python 3.11** and `numpy 2.x` already installed in the target venv.

### Method 1 — install the wheel, then patch (recommended)

```powershell
D:
cd ai_forex_bot
.\venv\Scripts\Activate.ps1

pip install .\vendor\pandas_ta-0.3.14b0-py3-none-any.whl
python src\fix_library.py
```

The wheel is deliberately kept pristine, so step 2 is **not optional** — without it the
import fails with the `ImportError` shown above.

Verify:

```powershell
python -c "import pandas_ta; print(pandas_ta.version)"
# -> 0.3.14b0
```

### Method 2 — drop in the pre-patched tree (no patch step, no network)

Use this if pip is unavailable or the wheel is somehow rejected. Copy **both** directories
into the venv's `site-packages`:

```powershell
Copy-Item vendor\pandas_ta_0.3.14b0_patched  venv\Lib\site-packages\pandas_ta -Recurse
Copy-Item vendor\pandas_ta-0.3.14b0.dist-info venv\Lib\site-packages\ -Recurse
```

Note the rename: the tree must land as `site-packages\pandas_ta`, not
`pandas_ta_0.3.14b0_patched`.

### Verify the indicators, not just the import

A successful import does not prove the indicators work under numpy 2.x. Smoke-test the
ones the pipeline actually uses:

```powershell
python -c "import numpy as np, pandas as pd, pandas_ta as ta; np.random.seed(0); n=300; c=pd.Series(np.cumsum(np.random.randn(n))+100); h=c+abs(np.random.randn(n)); l=c-abs(np.random.randn(n)); [print(k,'OK') for k,v in [('atr',ta.atr(h,l,c,14)),('rsi',ta.rsi(c,14)),('er',ta.er(c,10)),('ema',ta.ema(c,20)),('adx',ta.adx(h,l,c,14)),('bbands',ta.bbands(c,20)),('macd',ta.macd(c))]]"
```

---

## Maintenance warnings

- **Do not delete this directory**, and do not "clean it up" as build artifacts. It is not
  reproducible from any remote source.
- **Do not regenerate the wheel** from the patched tree. Keeping the wheel pristine
  preserves the known-good SHA-256 above and keeps the patch visible as a deliberate,
  auditable step rather than baking it invisibly into a binary artifact.
- `pkg_resources` (used by `pandas_ta/__init__.py`) is deprecated and slated for removal
  from `setuptools`. This venv pins `setuptools 65.5.0`, where it still works. If a future
  `setuptools` upgrade breaks the import, that is the cause — pin `setuptools` back rather
  than modifying the package.
- If this ever has to be replaced, the replacement must be validated against the training
  feature set, not just checked for a clean import. See `src/reconcile_features.py`, whose
  `_atr`/`_rsi` helpers document pandas_ta as the reference implementation that "matches
  training pipeline exactly".

# Regenerates Study 18's out-of-sample probabilities (XGBoost + CNN, 5 seeds, all windows, 7 instruments) with the frozen study code.  Cache and output live in the scratchpad (not in the repo).
import os, sys, pickle, time, gc
SP = "C:/Users/siasu/AppData/Local/Temp/claude/4b1e46332e2b3a3e/edb1d48d-b078-4d62-b718-1e026aca90c8/scratchpad"
REPO = "D:/ai_forex_bot"; sys.path.insert(0, REPO + "/src"); os.chdir(REPO)
import numpy as np, pandas as pd
import study18_cnn_raw as s18
s18.CACHE_DIR = SP + "/s18cache"
t0 = time.time()
h1s = {t: s18.load_bars(t, "H1", s18.DATA_DIR) for t in s18.INSTRUMENTS}
h4s = {t: s18.load_h4(t, s18.DATA_DIR) for t in s18.INSTRUMENTS}
d1s = {t: s18.load_bars(t, "D1", s18.DATA_DIR) for t in s18.INSTRUMENTS}
S_by = {t: s18.build_samples(t, h1s[t], h4s[t], d1s[t]) for t in s18.INSTRUMENTS}
print("samples", {t: len(S) for t, S in S_by.items()}, round(time.time() - t0), "s", flush=True)
res = s18.run_models(S_by, h1s, n_jobs=3)
meta = {t: {k: getattr(S, k) for k in ("times", "entry_time", "exit_ts", "entry_open", "exit_close", "y", "size")} for t, S in S_by.items()}
pickle.dump({"res": res, "meta": meta}, open(SP + "/s18_pred.pkl", "wb"))
print("DONE", round(time.time() - t0), "s", flush=True)

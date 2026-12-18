# Study 34 NOTE

**Question.** Does the one selection-half slice that cleared break-even by more than 2 SE (Study 18 XGBoost, GBPUSD H1, top 1% confidence) also clear it on the untouched confirmation half (windows 14-26, 2023-07-01..2026-10-01)?

**Verdict (opened once):** KILLED (77 trades).

Producing commit: `430e901be336af7b55614e8643fdf10509af2e04`.  The slice was picked post hoc from about 60 selection-half slices; this is the only confirmation test run on the confirmation half in this analysis.

---

**Amendment 2026-12-18 (Bug #30): cost correction (published figures above are the ORIGINALS and are left unchanged).**  Study 34 is unaffected: its gates use GBPUSD only, whose cost (6.87 points, spread plus the $5/lot commission) is correct and unchanged; the GBPUSD rows of the selective-prediction check are identical before and after.  The check's gold rows used the wrong gold cost (break-even 0.90-0.99 and net about -50 pips); corrected, gold's break-even is about 0.52 and its 100%-coverage net is -1.25 (XGBoost) and -4.45 (CNN) pips per trade.  Verdict KILLED unchanged.  Frozen rules, gates and thresholds are unchanged.  Full original-vs-corrected tables: `results/bug30/BEFORE_AFTER.md`; bug-log entry: `results/AUDIT.md` (Bug #30).

"""
Stage 2 feature-leakage assertions.

These are permanent guards, not one-off checks.  Each assertion documents a
specific leakage risk and verifies the code is free of it.  Run with:

    pytest tests/test_feature_leakage.py -v
"""

import ast
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXEC_PATH = os.path.join(REPO, "src", "execution_study.py")
FE_PATH   = os.path.join(REPO, "src", "02_multiframe_feature_engineering.py")

sys.path.insert(0, os.path.join(REPO, "src"))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _read_src(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------------------
# Label contamination guard
# ---------------------------------------------------------------------------

class TestPurgeBars:
    def test_purge_bars_covers_forward_bars(self):
        """PURGE_BARS must be strictly greater than FORWARD_BARS.

        This prevents the forward label (_fwd_ret = pct_change(FORWARD_BARS)
        shifted back by FORWARD_BARS) from appearing in the training window.
        PURGE_BARS=24, FORWARD_BARS=4 → first test label uses Close at
        t_end + 24 + 4, which is outside training data. ✓
        """
        from execution_study import PURGE_BARS, FORWARD_BARS
        assert PURGE_BARS > FORWARD_BARS, (
            f"PURGE_BARS={PURGE_BARS} must exceed FORWARD_BARS={FORWARD_BARS} "
            f"to prevent label contamination"
        )

    def test_purge_bars_not_below_minimum(self):
        """PURGE_BARS must remain >= 10 as a sanity floor.

        Dropping PURGE_BARS below 10 would reduce the label protection margin
        to a single-digit multiple of FORWARD_BARS.
        """
        from execution_study import PURGE_BARS
        assert PURGE_BARS >= 10, f"PURGE_BARS={PURGE_BARS} is unexpectedly low"


# ---------------------------------------------------------------------------
# Feature lookback completeness
# ---------------------------------------------------------------------------

class TestFeatureLookback:
    def test_all_candidate_features_have_lookback_entry(self):
        """Every feature in CANDIDATE_FEATURES must appear in FEATURE_LOOKBACK.

        FEATURE_LOOKBACK is used to compute the gap-masking window.  A missing
        entry defaults to 0, which would cause _mask_gap_bars to under-mask
        contaminated bars for that feature.
        """
        from execution_study import CANDIDATE_FEATURES, FEATURE_LOOKBACK
        missing = [f for f in CANDIDATE_FEATURES if f not in FEATURE_LOOKBACK]
        assert not missing, (
            f"Features in CANDIDATE_FEATURES with no FEATURE_LOOKBACK entry: {missing}"
        )

    def test_max_feature_lookback_is_positive(self):
        """_max_feature_lookback must return a positive integer for the default
        feature set, confirming the masking window is non-trivial."""
        from execution_study import CANDIDATE_FEATURES, _max_feature_lookback
        lb = _max_feature_lookback(CANDIDATE_FEATURES)
        assert lb > 0, "Expected a positive max lookback for default feature set"

    def test_max_feature_lookback_matches_known_max(self):
        """Max lookback for the default feature set must equal 182.

        Vol_Regime and ATR_Relative both have lookback=182 (ATR(14) + rolling(168)).
        If this changes, the gap-masking window changes and this assertion
        forces a conscious review.
        """
        from execution_study import CANDIDATE_FEATURES, _max_feature_lookback
        lb = _max_feature_lookback(CANDIDATE_FEATURES)
        assert lb == 182, (
            f"Expected max feature lookback=182 (Vol_Regime/ATR_Relative), got {lb}. "
            f"If a feature was added with a longer window, update this assertion and "
            f"re-verify that _mask_gap_bars uses the new value."
        )


# ---------------------------------------------------------------------------
# Look-ahead audit — shift(-N) in feature engineering
# ---------------------------------------------------------------------------

class TestNoLookaheadInFeatures:
    def test_no_negative_shift_in_feature_engineering(self):
        """02_multiframe_feature_engineering.py must not use shift(-N) for any N>0.

        Negative shifts would pull future prices into features.  The only
        permitted negative shift is for the label in execution_study.py.
        """
        src = _read_src(FE_PATH)
        tree = ast.parse(src)
        violations = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr == "shift":
                    for arg in node.args:
                        if isinstance(arg, ast.UnaryOp) and isinstance(arg.op, ast.USub):
                            violations.append(ast.get_source_segment(src, node))
                    for kw in node.keywords:
                        if kw.arg == "periods":
                            if (isinstance(kw.value, ast.UnaryOp)
                                    and isinstance(kw.value.op, ast.USub)):
                                violations.append(ast.get_source_segment(src, node))
        assert not violations, (
            f"Negative shift(s) found in feature engineering — look-ahead bias: {violations}"
        )

    def test_negative_shifts_only_on_label_columns(self):
        """All shift(-N) uses in execution_study.py must be label assignments.

        Known label columns: _fwd_ret (execution label) and RV12_fwd / logRV_fwd
        (vol-forecast label).  Any negative shift on a feature column would be
        look-ahead bias.
        """
        import re
        src = _read_src(EXEC_PATH)
        lines = src.splitlines()
        # Extract lines containing .shift(-...
        label_columns = {"_fwd_ret", "RV12_fwd", "logRV_fwd"}
        violations = []
        for i, line in enumerate(lines):
            if re.search(r'\.shift\(-', line):
                # Check that the LHS of the assignment is a known label column
                lhs_match = re.match(r'\s*(?:df\[.(\w+).\]|(\w+))\s*=', line)
                if lhs_match:
                    col = lhs_match.group(1) or lhs_match.group(2)
                    if col and col not in label_columns:
                        violations.append(f"Line {i+1}: {line.strip()}")
                else:
                    violations.append(f"Line {i+1}: {line.strip()}")
        assert not violations, (
            f"shift(-N) found on non-label column(s) in execution_study.py "
            f"— look-ahead bias:\n" + "\n".join(violations)
        )


# ---------------------------------------------------------------------------
# Gap masking threshold
# ---------------------------------------------------------------------------

class TestGapMaskConfig:
    def test_gap_mask_min_h_between_known_bounds(self):
        """GAP_MASK_MIN_H must sit between the largest legitimate gap and the
        smallest known large gap.

        Largest legitimate gap: ~79h (Christmas/NY weekend + holiday).
        Smallest known large gap: NZDCAD 445h.
        Setting GAP_MASK_MIN_H outside [80, 444] would either miss real gaps
        or mask legitimate weekends.
        """
        from execution_study import GAP_MASK_MIN_H
        assert 80 <= GAP_MASK_MIN_H <= 444, (
            f"GAP_MASK_MIN_H={GAP_MASK_MIN_H} is outside [80, 444]. "
            f"Values below 80 risk masking Christmas/NY weekends; "
            f"values above 444 would miss the documented NZDCAD gap."
        )

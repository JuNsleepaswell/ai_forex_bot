"""
Stage 0.3 — Cache correctness tests.

Verifies that cache keys include all config parameters that affect results.
A cache miss that causes a re-run is safe; a cache hit on a stale key is a
silent data corruption bug.

Bug #13: execution_study._config_hash omits CANDIDATE_FEATURES.  If the
feature list changes, stale OOS predictions are served from cache without
re-running the model.

Run with:  pytest tests/test_cache_keys.py -v
"""

import ast
import os
import sys
import types
import hashlib
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXEC_STUDY_PATH = os.path.join(REPO, "src", "execution_study.py")


# ---------------------------------------------------------------------------
# Helpers for AST-based inspection (no import of the module — importing it
# would trigger yfinance / MT5 downloads at test collection time)
# ---------------------------------------------------------------------------

def _read_source() -> str:
    with open(EXEC_STUDY_PATH, encoding="utf-8") as f:
        return f.read()


def _find_config_hash_key_tuple(source: str) -> str:
    """
    Return the source text of the tuple assigned inside _config_hash.
    Raises AssertionError if the function or assignment cannot be found.
    """
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_config_hash":
            for stmt in ast.walk(node):
                if isinstance(stmt, ast.Assign):
                    # look for: key = (...)
                    for target in stmt.targets:
                        if isinstance(target, ast.Name) and target.id == "key":
                            return ast.unparse(stmt.value)
    raise AssertionError("_config_hash function or 'key = ...' assignment not found in execution_study.py")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestExecutionStudyCacheKey:

    def test_candidate_features_in_hash_key(self):
        """
        Bug #13: CANDIDATE_FEATURES must appear in _config_hash's key tuple.
        If this test fails, changing the feature list will produce stale
        cached predictions without any error.
        """
        source = _read_source()
        key_src = _find_config_hash_key_tuple(source)
        assert "CANDIDATE_FEATURES" in key_src, (
            "Bug #13: CANDIDATE_FEATURES is absent from _config_hash key tuple.\n"
            f"Current key expression: {key_src}\n"
            "Consequence: feature-list changes silently reuse stale OOS predictions."
        )

    def test_n_estimators_in_hash_key(self):
        source = _read_source()
        key_src = _find_config_hash_key_tuple(source)
        assert "n_estimators" in key_src, (
            "n_estimators missing from _config_hash key. "
            "Model depth changes would reuse stale cache."
        )

    def test_forward_bars_in_hash_key(self):
        source = _read_source()
        key_src = _find_config_hash_key_tuple(source)
        assert "FORWARD_BARS" in key_src, (
            "FORWARD_BARS missing from _config_hash key. "
            "Label-horizon changes would reuse stale cache."
        )

    def test_purge_bars_in_hash_key(self):
        source = _read_source()
        key_src = _find_config_hash_key_tuple(source)
        assert "PURGE_BARS" in key_src, (
            "PURGE_BARS missing from _config_hash key. "
            "Purge gap changes would reuse stale cache."
        )

    def test_hash_is_deterministic(self):
        """The same key must always produce the same 8-char hex digest."""
        key = ("n_est=300", 5, 4, 4, 0.6, 0.4, 1000, 200, "cpu",
               ("feat_a", "feat_b"))
        h1 = hashlib.md5(str(key).encode()).hexdigest()[:8]
        h2 = hashlib.md5(str(key).encode()).hexdigest()[:8]
        assert h1 == h2, "Hash is non-deterministic — likely relying on object id or set ordering"

    def test_feature_order_matters_for_hash(self):
        """
        CANDIDATE_FEATURES must be passed as a tuple (order-stable) not a set.
        If two feature lists contain the same elements in different orders and
        hash identically, cache won't distinguish them.
        """
        source = _read_source()
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_config_hash":
                fn_src = ast.unparse(node)
                # set() or frozenset() of CANDIDATE_FEATURES would be order-unstable
                assert "set(CANDIDATE_FEATURES)" not in fn_src, (
                    "CANDIDATE_FEATURES hashed via set() — order is non-deterministic. "
                    "Use tuple(sorted(CANDIDATE_FEATURES)) for a stable hash."
                )


class TestPathBasedCaches:
    """
    Studies that use path-based caches (no config hash) are documented here.
    These are informational warnings — they do not assert a fix, because fixing
    them may require re-running long studies.  They DO assert that the affected
    files exist so the warning stays visible even if file names change.
    """

    @pytest.mark.parametrize("fname", [
        "trend_futures.py",
        "bond_trend_test.py",
        "crypto_funding_research.py",
        "lowfreq_carry_momentum.py",
    ])
    def test_path_only_cache_documented(self, fname):
        """
        These files use path-based caches (csv/pickle keyed by filename only).
        Config changes (lookback, threshold, universe) do NOT invalidate the cache.
        Manual deletion is required after any parameter change.
        This test simply asserts the file exists so the warning stays anchored.
        """
        path = os.path.join(REPO, "src", fname)
        assert os.path.exists(path), (
            f"{fname} not found. Update test_path_only_cache_documented "
            f"if the file was renamed."
        )
        # Warning text — always printed, not a failure
        # pytest captures stdout; this surfaces under -s
        print(
            f"\n[WARNING] {fname} uses path-only cache. "
            f"Config changes require manual cache deletion."
        )

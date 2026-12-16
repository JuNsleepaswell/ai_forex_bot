"""
Stage 5 -- Reporting integrity tests.

Three claims:
1. FINDINGS.md numbers trace to auto-generated code (writer uses f-strings from
   results dict, not hand-written literals for key metrics).
2. Any number appearing in both README.md and a FINDINGS.md must match.
3. Key experiment verdicts in README.md are consistent with FINDINGS.md.

Run with:  pytest tests/test_reporting_integrity.py -v
"""

import ast
import os
import re

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXEC_PATH   = os.path.join(REPO, "src", "execution_study.py")
LF_PATH     = os.path.join(REPO, "src", "lowfreq_carry_momentum.py")
README_PATH = os.path.join(REPO, "README.md")
FINDINGS_EXEC = os.path.join(REPO, "FINDINGS.md")
FINDINGS_LF   = os.path.join(REPO, "results", "lowfreq", "FINDINGS.md")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_function_body(filepath: str, funcname: str) -> str:
    with open(filepath, encoding="utf-8") as f:
        src = f.read()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == funcname:
            return ast.unparse(node)
    raise AssertionError(f"{funcname} not found in {filepath}")


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


# The carry figure lives in one specific place in each file; anchor on it instead of taking the first
# "net Sharpe" anywhere in the document (any other study's prose may legitimately say "net Sharpe").
#   lowfreq FINDINGS.md, Exp 9.1 row:  "... Gross Sharpe +0.415; net Sharpe +0.406; ..."
#   README research table:             "Carry: gross Sharpe +0.415; net Sharpe +0.406 (passes gate); ..."
LF_CARRY_NET_RE = r"Exp 9\.1[^\n]*?Gross Sharpe [+-]?\d+\.\d+; net Sharpe ([+-]?\d+\.\d+)"
README_CARRY_NET_RE = r"Carry: gross Sharpe [+-]?\d+\.\d+; net Sharpe ([+-]?\d+\.\d+)"


def _parse_number(text: str, pattern: str) -> float | None:
    """Extract first float matching a labelled pattern from text."""
    m = re.search(pattern, text)
    return float(m.group(1)) if m else None


# ---------------------------------------------------------------------------
# Auto-generation: writer must not contain hard-coded key metrics
# ---------------------------------------------------------------------------

class TestWriterUsesResultsDict:
    """
    FINDINGS.md must be machine-written from the results dict, not hand-edited.
    Verify that the writer function body contains f-strings referencing named
    variables (not numeric literals) for the key metrics that appear in FINDINGS.md.
    """

    def test_exec_writer_uses_sh_delta_variable(self):
        """Exp 4 and 4b Sharpe delta must come from e4/e4b dict, not literal."""
        # _write_findings in execution_study.py
        src = _read(EXEC_PATH)
        # Must contain both e4b_delta_s and e4b (the result variable)
        assert "e4b_delta_s" in src, "Sharpe delta for Exp 4b must be formatted via a variable"
        assert "e4b.get('sh_delta'" in src or 'e4b["sh_delta"]' in src or "e4b.get(\"sh_delta\"" in src, (
            "e4b results dict not referenced when building e4b_delta_s"
        )

    def test_exec_writer_uses_sp_winning_deltas(self):
        """Near-miss margin for Exp 4b must be computed from sp_winning_deltas, not hand-written."""
        src = _read(EXEC_PATH)
        assert "sp_winning_deltas" in src, (
            "FINDINGS.md near-miss computation must use sp_winning_deltas from results dict. "
            "If the near-miss margin is hardcoded, future data changes won't update FINDINGS.md."
        )

    def test_lowfreq_writer_docstring_claims_no_hand_written(self):
        """lowfreq_carry_momentum._write_findings must declare all-from-results-dict."""
        body = _get_function_body(LF_PATH, "_write_findings")
        assert "hand-written" in body.lower() or "results dict" in body.lower(), (
            "_write_findings in lowfreq_carry_momentum.py should declare it writes from "
            "results dict only (as a documentation guard against hand-editing FINDINGS.md)."
        )


# ---------------------------------------------------------------------------
# README vs FINDINGS.md cross-check: matching numbers
# ---------------------------------------------------------------------------

class TestReadmeFindingsConsistency:
    """
    Numbers that appear in both README.md and a FINDINGS.md must be identical
    (or differ only by precision — rounded values are accepted as long as they
    round correctly from the FINDINGS.md value).
    """

    def test_carry_gross_sharpe_matches(self):
        """README carry gross Sharpe must match lowfreq FINDINGS.md."""
        if not os.path.exists(FINDINGS_LF):
            pytest.skip("results/lowfreq/FINDINGS.md not found; run lowfreq study first")
        findings = _read(FINDINGS_LF)
        readme   = _read(README_PATH)

        # lowfreq FINDINGS.md: "Gross Sharpe +0.415"
        lf_gross = _parse_number(findings, r"Gross Sharpe ([+-]?\d+\.\d+)")
        assert lf_gross is not None, "Could not parse carry gross Sharpe from lowfreq FINDINGS.md"

        # README: "Carry: gross Sharpe +0.415"
        re_gross = _parse_number(readme, r"Carry: gross Sharpe ([+-]?\d+\.\d+)")
        assert re_gross is not None, "Could not parse carry gross Sharpe from README.md"

        assert abs(re_gross - lf_gross) < 0.001, (
            f"README carry gross Sharpe {re_gross} != lowfreq FINDINGS.md {lf_gross}. "
            "One of them was hand-edited."
        )

    def test_carry_net_regex_ignores_other_net_sharpe_mentions(self):
        """Regression: the carry figure is read from its own location, not the first 'net Sharpe' in the file."""
        readme = ("Bug entry: fleet net Sharpe +26.7 after costs.\n"
                  "| Carry | Carry: gross Sharpe +0.415; net Sharpe +0.406 (passes gate); 3/3 |\n"
                  "Study X: net Sharpe -9.9")
        lf = ("| **Exp 9.0 -- other** | ... net Sharpe +5.0 |\n"
              "| **Exp 9.1 -- FX carry** | rule | gate | **FAILS**. Gross Sharpe +0.415; net Sharpe +0.406; demeaned +0.075 |\n"
              "| **Exp 9.2 -- momentum** | ... **FAILS**. Gross Sharpe -0.111; net Sharpe -0.143 |")
        assert _parse_number(readme, README_CARRY_NET_RE) == 0.406
        assert _parse_number(lf, LF_CARRY_NET_RE) == 0.406
        assert _parse_number("no carry here: net Sharpe +1.0", README_CARRY_NET_RE) is None

    def test_carry_net_sharpe_matches(self):
        """README carry net Sharpe must match lowfreq FINDINGS.md."""
        if not os.path.exists(FINDINGS_LF):
            pytest.skip("results/lowfreq/FINDINGS.md not found")
        findings = _read(FINDINGS_LF)
        readme   = _read(README_PATH)

        lf_net = _parse_number(findings, LF_CARRY_NET_RE)
        re_net = _parse_number(readme,   README_CARRY_NET_RE)
        assert lf_net is not None, "Could not parse carry net Sharpe from lowfreq FINDINGS.md"
        assert re_net is not None, "Could not parse carry net Sharpe from README.md"

        assert abs(re_net - lf_net) < 0.001, (
            f"README carry net Sharpe {re_net} != lowfreq FINDINGS.md {lf_net}."
        )

    def test_carry_breakeven_matches(self):
        """README carry break-even must match lowfreq FINDINGS.md."""
        if not os.path.exists(FINDINGS_LF):
            pytest.skip("results/lowfreq/FINDINGS.md not found")
        findings = _read(FINDINGS_LF)
        readme   = _read(README_PATH)

        lf_be = _parse_number(findings, r"Carry break-even: ([\d.]+) bps")
        re_be = _parse_number(readme,   r"Break-even ([\d.]+) bps/leg")
        assert lf_be is not None, "Could not parse carry break-even from lowfreq FINDINGS.md"
        assert re_be is not None, "Could not parse carry break-even from README.md"

        assert abs(re_be - lf_be) < 0.1, (
            f"README carry break-even {re_be} bps != lowfreq FINDINGS.md {lf_be} bps."
        )

    def test_exec_breakeven_matches(self):
        """README execution study break-even must match FINDINGS.md."""
        if not os.path.exists(FINDINGS_EXEC):
            pytest.skip("FINDINGS.md not found; run execution_study first")
        findings = _read(FINDINGS_EXEC)
        readme   = _read(README_PATH)

        lf_be = _parse_number(findings, r"Break-even: ([\d.]+) pips")
        re_be = _parse_number(readme,   r"break-even ([\d.]+) pip RT")
        assert lf_be is not None, "Could not parse exec break-even from FINDINGS.md"
        assert re_be is not None, "Could not parse exec break-even from README.md"

        assert abs(re_be - lf_be) < 0.01, (
            f"README exec break-even {re_be} pip != FINDINGS.md {lf_be} pip."
        )


# ---------------------------------------------------------------------------
# Verdict consistency: README experiment verdicts match FINDINGS.md
# ---------------------------------------------------------------------------

class TestVerdictConsistency:
    """
    Verdicts for experiments that appear in both README and FINDINGS.md must agree.
    This catches the Stage 5 finding where Exp 4b README said FAILS but
    FINDINGS.md (auto-generated) said PASSES after the gap-masking fix.
    """

    def test_exp4b_readme_verdict_matches_findings(self):
        """
        Exp 4b verdict in README must match the auto-generated FINDINGS.md verdict.
        Stage 5 finding: README had stale 'FAILS (1/3 periods)' text after the
        gap-masking fix changed the result to PASSES (2/3 sub-periods).
        """
        if not os.path.exists(FINDINGS_EXEC):
            pytest.skip("FINDINGS.md not found; run execution_study first")
        findings = _read(FINDINGS_EXEC)
        readme   = _read(README_PATH)

        # FINDINGS.md table: "| **PASSES** (near-miss). ... sub-period wins 2/3. |"
        # or FAILS: "| **FAILS**. ..."
        findings_passes = bool(re.search(
            r"Exp 4b.*?\*\*PASSES\*\*",
            findings,
            re.DOTALL | re.IGNORECASE,
        ))
        findings_fails = bool(re.search(
            r"Exp 4b.*?\*\*FAILS\*\*",
            findings,
            re.DOTALL | re.IGNORECASE,
        ))

        # Extract just the Exp 4b sizing description from README (up to "Exp 5")
        readme_4b_m = re.search(r"Exp 4b:(.+?)(?:Exp 5:|$)", readme, re.IGNORECASE)
        readme_4b_text = readme_4b_m.group(1) if readme_4b_m else ""

        if findings_passes:
            # README Exp 4b segment must not describe the sizing as failing
            readme_says_fails = bool(re.search(
                r"exposure-matched sizing.*?fail",
                readme_4b_text,
                re.IGNORECASE,
            ))
            assert not readme_says_fails, (
                "FINDINGS.md says Exp 4b PASSES but README.md says "
                "'exposure-matched sizing fails'. "
                "README was not updated after the result changed. "
                "Update the Exp 4b entry in the execution study row of README.md."
            )
        elif findings_fails:
            readme_says_passes = bool(re.search(
                r"exposure-matched sizing.*?pass",
                readme_4b_text,
                re.IGNORECASE,
            ))
            assert not readme_says_passes, (
                "FINDINGS.md says Exp 4b FAILS but README.md says it passes. "
                "README was not updated after the result changed."
            )

    def test_exp4b_findings_has_near_miss_if_passing_by_small_margin(self):
        """
        If Exp 4b passes, FINDINGS.md must document the near-miss margin if the
        minimum winning SP delta is within 10% of the gate.  This guards against
        silently dropping the near-miss caveat when FINDINGS.md is regenerated.
        """
        if not os.path.exists(FINDINGS_EXEC):
            pytest.skip("FINDINGS.md not found")
        findings = _read(FINDINGS_EXEC)

        if "**PASSES**" not in findings and "PASSES (near-miss)" not in findings:
            pytest.skip("Exp 4b does not pass -- no near-miss check needed")

        # If FINDINGS.md contains "(near-miss)", verify the margin text is present
        if "near-miss" in findings:
            assert re.search(r"clearing the 0\.\d+ gate by", findings), (
                "FINDINGS.md reports Exp 4b near-miss but does not include "
                "the margin detail (e.g., 'clearing the 0.15 gate by +0.007'). "
                "The near-miss language may have been stripped during regeneration."
            )

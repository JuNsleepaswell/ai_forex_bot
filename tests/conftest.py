"""
Shared pytest configuration for the ai_forex_bot test suite.
"""

import os
import sys

# Ensure repo root is on the path so src/ imports work in test files
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)


def pytest_addoption(parser):
    try:
        parser.addoption(
            "--run-slow",
            action="store_true",
            default=False,
            help="Run tests that re-execute full studies (slow — may take minutes)",
        )
    except ValueError:
        pass  # option already registered by a test file

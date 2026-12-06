"""
Single-command unified test runner for the Online Exam Proctoring Result Engine.

Usage:
    python run_all_tests.py
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    print(f"\n{'=' * 70}\nRunning Backend & Minimal UI Test Suite (pytest)\n{'=' * 70}")
    proc = subprocess.run([sys.executable, "-m", "pytest", "-v"], cwd=str(ROOT / "backend"))
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())

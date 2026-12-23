"""Runs run_capture on a project and prints the summary.

Usage:
    python tests/try_capture.py <project_id> [--replay]

Run with the sample app on http://localhost:8600 (python sample_app/app.py).
Open http://localhost:8600/reset once between recordings so the demo data is
fresh for every run.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.capture import run_capture  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Record a demo of one project.")
    parser.add_argument("project_id", help="the project folder under data/projects/")
    parser.add_argument("--replay", action="store_true",
                        help="reuse the actions already saved in steps.json without asking the LLM")
    args = parser.parse_args()

    summary = run_capture(args.project_id, replay=args.replay)
    print(f"\nSteps ok: {summary['steps_ok']}   failed: {summary['steps_failed']}")
    if summary["first_failure"]:
        print(f"First failure reason: {summary['first_failure']}")
    return 0 if summary["steps_failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

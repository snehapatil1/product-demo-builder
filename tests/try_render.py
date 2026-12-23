"""Renders demo videos for a project and prints each preset's path and length.

Usage:
    python tests/try_render.py <project_id> [--preset social_60s|website_3min|full_walkthrough]

Renders all three presets by default. A preset that is refused (script not
approved, over its length limit, missing recording) prints its error without
stopping the other presets.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import assembler  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render demo videos for an approved project script."
    )
    parser.add_argument("project_id", help="the project folder under data/projects/")
    parser.add_argument(
        "--preset", choices=list(assembler.PRESETS), default=None,
        help="render one preset instead of all three",
    )
    args = parser.parse_args()

    presets = [args.preset] if args.preset else list(assembler.PRESETS)
    failed = 0
    for preset in presets:
        try:
            path, duration_s = assembler.render(args.project_id, preset)
            print(f"{preset}: {path} ({duration_s:.1f}s)")
        except Exception as err:  # surface per-preset failures and continue
            failed += 1
            print(f"{preset}: FAILED: {err}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

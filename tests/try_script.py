"""Manual Phase 5 test: writes a demo script for every audience and prints it.

Usage (from the project root):

    python tests/try_script.py <project_id> [--audience executive] [--save-dir DIR]

Runs write_script for all four audiences (executive, technical, new_user,
investor) - or only the one given with --audience - and prints each script's
segments, total word count and unsupported segments. With --save-dir (default:
data/projects/<project_id>/scripts/), a comparison copy of every audience's
script.json is saved as <audience>.json in that folder.

IMPORTANT: each generation REPLACES the project's script.json - the last
audience written is what stays in the project folder. The fixture's
script.json is only an example of the shared format, not generated output.

Requires:
- a configured .env (LLM_BASE_URL, LLM_MODEL, EMBED_BASE_URL, EMBED_MODEL),
- an indexed knowledge base, built first with:
      python tests/try_rag.py <project_id>
- action_log.json from a completed capture run (or the fixture:
      tests/fixtures/sample_project/).

Example:

    python tests/try_script.py demo_20261110_1430
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project root

from core import script_engine, storage  # noqa: E402
from core.llm_client import LLMClientError  # noqa: E402

AUDIENCES = ("executive", "technical", "new_user", "investor")


def _word_total(script: dict) -> int:
    return sum(
        len(str(seg.get("narration") or "").split())
        for seg in script.get("segments", [])
    )


def _unsupported(script: dict) -> list:
    return [
        {"segment_id": seg["segment_id"], "reason": seg.get("support_reason", "")}
        for seg in script.get("segments", [])
        if not seg.get("supported")
    ]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Write demo scripts for one project and print them."
    )
    parser.add_argument("project_id", help="the project folder name under data/projects/")
    parser.add_argument(
        "--audience", choices=AUDIENCES,
        help="write only this audience (default: all four)",
    )
    parser.add_argument(
        "--save-dir",
        help="folder for per-audience comparison copies "
             "(default: data/projects/<project_id>/scripts/)",
    )
    args = parser.parse_args()

    audiences = [args.audience] if args.audience else list(AUDIENCES)
    save_dir = Path(args.save_dir) if args.save_dir else (
        storage.project_path(args.project_id) / "scripts"
    )
    print(
        f"Note: each run below overwrites data/projects/{args.project_id}/script.json "
        "(the fixture script.json is only an example of the shared format)."
    )
    if save_dir:
        print(f"Comparison copies will be saved to: {save_dir}/<audience>.json")
    ok = True
    for audience in audiences:
        print(f"\n=== {audience} ===")
        try:
            script = script_engine.write_script(args.project_id, audience=audience)
        except (ValueError, RuntimeError, FileNotFoundError, LLMClientError) as err:
            print(f"ERROR: {err}", file=sys.stderr)
            ok = False
            continue
        if save_dir:
            save_dir.mkdir(parents=True, exist_ok=True)
            out = save_dir / f"{audience}.json"
            out.write_text(json.dumps(script, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
            print(f"saved: {out}")
        total = _word_total(script)
        unsupported = _unsupported(script)
        print(
            f"preset={script.get('preset')}  segments={len(script.get('segments', []))}  "
            f"total words={total}  status={script.get('status')}"
        )
        for seg in script["segments"]:
            mark = "OK " if seg["supported"] else "!! "
            print(
                f"{mark}segment {seg['segment_id']} (step {seg['step_id']}, "
                f"{seg['start_s']:.1f}s-{seg['end_s']:.1f}s): {seg['narration']}"
            )
            if seg["sources"]:
                print(f"    sources: {', '.join(seg['sources'])}")
            if not seg["supported"]:
                print(f"    not supported: {seg['support_reason']}")
        if unsupported:
            print(f"unsupported segments ({len(unsupported)}):")
            for u in unsupported:
                print(f"  - segment {u['segment_id']}: {u['reason']}")
        else:
            print("unsupported segments: none")
    print("\nDone.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

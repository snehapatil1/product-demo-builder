"""Manual RAG test for Phase 3.

Usage (from the project root):

    python tests/try_rag.py <project_id>

Builds the knowledge base index for the project, then asks for questions in
the terminal and prints the retrieved chunks with their sources. A blank line
exits. Example:

    python tests/try_rag.py demo_20261110_1430
    Question: How do I mark a task as done?
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project root

from core import rag  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build the RAG index for a project and answer typed questions."
    )
    parser.add_argument("project_id", help="the project folder name under data/projects/")
    parser.add_argument(
        "-k", "--top-k", type=int, default=4,
        help="how many chunks to print per question (default: 4)",
    )
    args = parser.parse_args()

    count = rag.build_index(args.project_id)
    print(f"Indexed {count} chunk(s) for project {args.project_id!r}.\n")

    while True:
        try:
            question = input("Question (blank line to quit): ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not question:
            break
        results = rag.retrieve(args.project_id, question, k=args.top_k)
        print(f"\n{len(results)} result(s):")
        for i, result in enumerate(results, start=1):
            print(f"{i}. [{result['source']}] score={result['score']:.4f}")
            print(f"   {result['text'][:300]}{'...' if len(result['text']) > 300 else ''}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

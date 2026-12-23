"""Calls chat, vision, embed and speak once each against the class endpoints in .env.

Run from the project folder:  python tests/try_endpoints.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw  # noqa: E402

from core import llm_client  # noqa: E402


def run(name, fn):
    try:
        result = fn()
        print(f"[OK]   {name}: {result}")
        return True
    except Exception as err:  # report every endpoint, even if one fails
        print(f"[FAIL] {name}: {err}")
        return False


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="pdb_endpoints_"))
    image_path = tmp / "test.png"
    img = Image.new("RGB", (480, 160), "white")
    ImageDraw.Draw(img).text((20, 60), "Projects  |  Dashboard  |  Sign out", fill="black")
    img.save(image_path)

    results = [
        run("chat", lambda: llm_client.chat([{"role": "user", "content": "Say hello in five words."}])),
        run(
            "chat (json_mode)",
            lambda: llm_client.chat(
                [{"role": "user", "content": 'Return {"ok": true, "word": "<any word>"}'}], json_mode=True
            ),
        ),
        run("vision", lambda: llm_client.vision("What words do you see in this image?", image_path)),
        run("embed", _embed_summary),
        run("speak", lambda: f"{llm_client.speak('Welcome to Product Demo Builder.', tmp / 'test.wav'):.2f} s "
            f"saved to {tmp / 'test.wav'}"),
    ]
    print(f"\n{sum(results)} of {len(results)} calls succeeded.")
    return 0 if all(results) else 1


def _embed_summary() -> str:
    vectors = llm_client.embed(["hello world", "mark a task as done"])
    return f"{len(vectors)} vectors of length {len(vectors[0])}"


if __name__ == "__main__":
    sys.exit(main())

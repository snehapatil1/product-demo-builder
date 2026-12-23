"""Phase 7: voiceover for the narration script.

make_voiceover(project_id) generates audio/seg_NN.wav for every segment in
script.json and records each file's length and narration hash in
audio/manifest.json as a list of:

    {"segment_id", "file", "duration_s", "narration_hash"}

A segment's audio is re-created only when its wav file is missing or its
narration hash changed, so editing one segment re-renders only that segment.
"""
import hashlib
import json
import wave
from pathlib import Path

from core import llm_client, storage
from core.project_lock import locked_project

HASH_LEN = 16
LEAD_IN_S = 0.25           # silence before every narration, so words are not clipped
_HASH_VERSION = "lead-in"  # part of the hash so old wavs are regenerated once


def _audio_dir(project_id: str) -> Path:
    folder = storage.project_path(project_id) / "audio"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _manifest_path(project_id: str) -> Path:
    return _audio_dir(project_id) / "manifest.json"


def _read_manifest(project_id: str) -> dict:
    """Return {segment_id: entry} from audio/manifest.json, or {} if absent."""
    path = _manifest_path(project_id)
    if not path.is_file():
        return {}
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {entry.get("segment_id"): entry for entry in entries if isinstance(entry, dict)}


def _write_manifest(project_id: str, entries: list[dict]) -> None:
    path = _manifest_path(project_id)
    path.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")


def _hash(narration: str) -> str:
    return hashlib.sha256(
        f"{_HASH_VERSION}::{narration}".encode("utf-8")
    ).hexdigest()[:HASH_LEN]


def _with_lead_in(source_path: Path, target_path: Path, lead_s: float = LEAD_IN_S) -> float:
    """Prepend `lead_s` seconds of silence to a wav written by speak(), saving
    the combined file to target_path. Returns the total duration in seconds."""
    with wave.open(str(source_path), "rb") as source:
        params = source.getparams()
        frames = source.readframes(source.getnframes())
    rate, channels, width = params.framerate, params.nchannels, params.sampwidth
    silence = b"\x00" * int(round(lead_s * rate)) * channels * width
    with wave.open(str(target_path), "wb") as target:
        target.setparams(params)
        target.writeframes(silence + frames)
    total_frames = len(frames) // (channels * width) + int(round(lead_s * rate))
    return total_frames / float(rate)


@locked_project
def make_voiceover(project_id: str) -> list[dict]:
    """Generate a wav per script segment and write audio/manifest.json.

    Returns the manifest entries in segment order. Every wav begins with
    LEAD_IN_S seconds of silence; the manifest duration includes it, and the
    manifest is rewritten after each segment so a failure partway keeps the
    finished segments and the next run does not regenerate them. Audio for a
    segment is re-created only when the wav file is missing or the narration
    changed. Errors name the failing segment.
    """
    script = storage.read_script(project_id)
    segments = script["segments"]
    if not segments:
        raise ValueError(f"Project {project_id!r} script.json has no segments.")
    audio_dir = _audio_dir(project_id)
    previous = _read_manifest(project_id)

    entries: list[dict] = []
    for segment in segments:
        segment_id = segment["segment_id"]
        narration = segment.get("narration") or ""
        if not narration.strip():
            raise ValueError(f"Segment {segment_id} has empty narration.")
        digest = _hash(narration)
        wav_name = f"seg_{segment_id:02d}.wav"
        wav_path = audio_dir / wav_name
        prior = previous.get(segment_id)
        if wav_path.is_file() and prior and prior.get("narration_hash") == digest:
            duration = float(prior.get("duration_s", 0.0))
            print(f"Segment {segment_id}/{len(segments)}: unchanged, keeping {wav_name}")
        else:
            print(f"Segment {segment_id}/{len(segments)}: speaking {wav_name} ...")
            raw_path = audio_dir / f".seg_{segment_id:02d}.raw.wav"
            try:
                llm_client.speak(narration, str(raw_path))
                duration = _with_lead_in(raw_path, wav_path)
            except Exception as err:  # surface the failing segment
                raise RuntimeError(
                    f"Voiceover for segment {segment_id} failed: {err}"
                ) from err
            finally:
                raw_path.unlink(missing_ok=True)
        entries.append(
            {
                "segment_id": segment_id,
                "file": f"audio/{wav_name}",
                "duration_s": round(float(duration), 3),
                "narration_hash": digest,
            }
        )
        _write_manifest(project_id, entries)  # keep finished segments on failure

    return entries

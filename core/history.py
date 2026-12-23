"""Version snapshots and replay orchestration for finished demos."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import math
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from core import storage
from core.project_lock import locked_project, project_lock

NO_DOCS_FOR_VERSION = 'Add at least one document on the Setup screen before creating a new version.'


def _project(project_id: str) -> Path:
    path = storage.project_path(project_id)
    if not path.is_dir():
        raise FileNotFoundError(f"Project not found: {project_id}")
    return path


@contextmanager
def _lock(versions: Path):
    versions.mkdir(parents=True, exist_ok=True)
    legacy = versions / '.history-lock'
    if legacy.exists() or legacy.is_symlink():
        raise ValueError(f'Legacy history lock requires manual recovery: {legacy}')
    lock = versions / '.history-lock-file'
    if lock.is_symlink() or (lock.exists() and not lock.is_file()):
        raise ValueError(f'Unsafe history lock: {lock}')
    with lock.open('a+b') as f:
        deadline = time.monotonic() + 30
        while True:
            try:
                if os.name == 'nt':
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f'History is locked: {lock}')
                time.sleep(0.02)
        try:
            _recover(versions)
            yield
        finally:
            if os.name == 'nt':
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def _digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _recover(versions: Path):
    journal = versions / '.history-journal'
    if not journal.exists() and not journal.is_symlink():
        return
    try:
        if journal.is_symlink() or not journal.is_file():
            raise ValueError('unsafe journal')
        record = json.loads(journal.read_text(encoding='utf-8'))
        token = record['token']
        if not re.fullmatch(r'[0-9a-f]{32}', token):
            raise ValueError('invalid transaction token')
        stage_name, temp_name, dest_name = record['stage'], record['temp'], record['destination']
        if not re.fullmatch(r'\.snapshot-[a-zA-Z0-9_-]+', stage_name) or not re.fullmatch(r'\.versions-[a-zA-Z0-9_-]+\.tmp', temp_name) or not re.fullmatch(r'v[1-9][0-9]*', dest_name):
            raise ValueError('invalid transaction paths')
        stage, temp, dest = (versions / n for n in (stage_name, temp_name, dest_name))
        index = versions / 'versions.json'
        current = _digest_bytes(index.read_bytes()) if index.exists() else None
        if current not in (record['old_index'], record['new_index']):
            raise ValueError('index changed since transaction')
        def owned(path):
            return (path.is_dir() and not path.is_symlink() and
                    (path / '.history-owner').is_file() and not (path / '.history-owner').is_symlink() and
                    (path / '.history-owner').read_text(encoding='ascii') == token)
        if (stage.exists() or stage.is_symlink()) and not owned(stage):
            raise ValueError('stage ownership mismatch')
        if (dest.exists() or dest.is_symlink()) and not owned(dest):
            raise ValueError('snapshot ownership mismatch')
        if temp.is_symlink() or (temp.exists() and (not temp.is_file() or _digest_bytes(temp.read_bytes()) != record['new_index'])):
            raise ValueError('temporary index mismatch')
        def validate_snapshot(path):
            hashes = record['hashes']
            if set(p.name for p in path.iterdir()) != set(hashes) | {'.history-owner'}:
                raise ValueError('snapshot contents changed')
            for name, digest in hashes.items():
                if Path(name).name != name:
                    raise ValueError('unsafe snapshot filename')
                file = path / name
                if file.is_symlink() or not file.is_file() or _digest_bytes(file.read_bytes()) != digest:
                    raise ValueError('snapshot contents changed')
        if stage.exists():
            validate_snapshot(stage)
        if dest.exists():
            validate_snapshot(dest)
        if current == record['new_index']:
            if not owned(dest):
                raise ValueError('indexed snapshot missing')
        elif dest.exists():
            shutil.rmtree(dest)
        if stage.exists():
            shutil.rmtree(stage)
        if temp.exists():
            temp.unlink()
        journal.unlink()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f'History recovery required; preserve files and inspect {journal}: {exc}') from exc


def _read_index(versions: Path) -> list[dict]:
    index = versions / 'versions.json'
    if not index.exists():
        return []
    try:
        entries = json.loads(index.read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        raise ValueError(f'Invalid history index: {exc}') from exc
    if (not isinstance(entries, list) or any(not isinstance(e, dict) or
            type(e.get('version')) is not int or e['version'] < 1 for e in entries)):
        raise ValueError('Invalid history index entries')
    numbers = [e['version'] for e in entries]
    if len(numbers) != len(set(numbers)):
        raise ValueError('Duplicate versions in history index')
    return entries


@locked_project
def list_versions(project_id: str) -> list[dict]:
    """Return history metadata newest version first."""
    entries = _read_index(_project(project_id) / 'output' / 'versions')
    return sorted(entries, key=lambda entry: entry['version'], reverse=True)


PRESETS = {"social_60s", "website_3min", "full_walkthrough"}


def _fingerprints(project: Path) -> dict[Path, str | None]:
    output = project / 'output'
    paths = [p for p in output.iterdir() if p.suffix.lower() == '.mp4' or
             p.name.startswith('captions') and p.suffix.lower() == '.srt']
    paths += [project / 'captions.srt', project / 'script.json', project / 'brief.json',
              output / 'render_manifest.json', output / '.render-publishing']
    marker = output / '.render-publishing'
    if marker.exists() or marker.is_symlink():
        raise ValueError('Render publishing is incomplete; recover or rerender before saving')
    result = {}
    for path in paths:
        if path.is_symlink():
            raise ValueError(f'Cannot snapshot symbolic link: {path}')
        if path.exists() and not path.is_file():
            raise ValueError(f'Cannot snapshot non-file: {path}')
        if path.is_file():
            with path.open('rb') as f:
                result[path] = hashlib.file_digest(f, 'sha256').hexdigest()
        else:
            result[path] = None
    return result


def _validated_sources(project: Path, before: dict) -> tuple[list[Path], str, list[str]]:
    output = project / 'output'
    if before[output / '.render-publishing'] is not None:
        raise ValueError('Render publishing is incomplete; recover or rerender before saving')
    manifest_path = output / 'render_manifest.json'
    if before[manifest_path] is None:
        raise ValueError('Render manifest missing; rerender to verify video and captions before saving')
    try:
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        script = json.loads((project / 'script.json').read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise ValueError('Invalid render manifest or script; rerender before saving') from exc
    if not isinstance(manifest, dict) or type(manifest.get('schema_version')) is not int or manifest['schema_version'] != 1 or not isinstance(manifest.get('presets'), dict) or not manifest['presets']:
        raise ValueError('Invalid render manifest; rerender before saving')
    if (not isinstance(script, dict) or script.get('status') != 'approved' or
            not isinstance(script.get('audience'), str) or not script['audience']):
        raise ValueError('Approved script or audience missing; rerender before saving')
    presets = sorted(manifest['presets'])
    if any(p not in PRESETS for p in presets):
        raise ValueError('Unknown render preset; rerender before saving')
    sources = [manifest_path, project / 'script.json']
    caption_hashes = set()
    expected_videos = set()
    for preset in presets:
        item = manifest['presets'][preset]
        if not isinstance(item, dict):
            raise ValueError('Invalid render metadata; rerender before saving')
        video, captions = f'demo_{preset}.mp4', f'captions_{preset}.srt'
        if item.get('video') != video or item.get('captions') != captions:
            raise ValueError('Unsafe or unexpected render filenames; rerender before saving')
        duration = item.get('duration_s')
        if type(duration) not in (int, float) or not math.isfinite(duration) or duration <= 0 or item.get('audience') != script['audience']:
            raise ValueError('Invalid render audience or duration; rerender before saving')
        for name, key in ((video, 'video_sha256'), (captions, 'captions_sha256')):
            path = output / name
            digest = item.get(key)
            if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest) or before.get(path) != digest:
                raise ValueError(f'Render checksum mismatch or missing {name}; rerender before saving')
            sources.append(path)
        if (output / captions).stat().st_size == 0:
            raise ValueError('Empty captions; rerender before saving')
        if item.get('script_sha256') != before.get(project / 'script.json'):
            raise ValueError('Script checksum mismatch; rerender before saving')
        caption_hashes.add(item['captions_sha256'])
        expected_videos.add(video)
        try:
            probe = subprocess.run(['ffprobe', '-v', 'error', '-show_streams',
                                    '-show_format', '-of', 'json', str(output / video)],
                                   capture_output=True, text=True, timeout=30, check=True)
            data = json.loads(probe.stdout)
            kinds = {stream.get('codec_type') for stream in data['streams']}
            actual_duration = float(data['format']['duration'])
            if not {'video', 'audio'} <= kinds or not math.isfinite(actual_duration) or actual_duration <= 0 or abs(actual_duration - duration) > 0.1:
                raise ValueError('Missing audio/video or duration mismatch')
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
            raise ValueError(f'Video is not playable or ffprobe unavailable: {video}; rerender before saving') from exc
    actual_videos = {p.name for p, digest in before.items() if p.parent == output and p.suffix.lower() == '.mp4' and digest is not None}
    if actual_videos != expected_videos:
        raise ValueError('Unmanifested video found; remove it or rerender before saving')
    legacy = [project / 'captions.srt', output / 'captions.srt']
    present = [p for p in legacy if before.get(p) is not None]
    if any(before[p] not in caption_hashes for p in present) or len({before[p] for p in present}) > 1:
        raise ValueError('Legacy captions do not match verified captions; rerender before saving')
    if present:
        sources.append(present[0])
    return sources, script['audience'], presets


def _save(project_id: str, project: Path, versions: Path) -> int:
    entries = _read_index(versions)
    before = _fingerprints(project)
    sources, audience, presets = _validated_sources(project, before)
    existing = [int(m.group(1)) for p in versions.iterdir()
                if (m := re.fullmatch(r'v([1-9][0-9]*)', p.name))]
    number = max(existing + [e['version'] for e in entries], default=0) + 1
    destination = versions / f'v{number}'
    stage = Path(tempfile.mkdtemp(dir=versions, prefix='.snapshot-'))
    temp = None
    journal_created = False
    try:
        files = []
        for source in sources:
            target = stage / source.name
            shutil.copy2(source, target)
            with target.open('rb') as f:
                if hashlib.file_digest(f, 'sha256').hexdigest() != before[source]:
                    raise RuntimeError(f'Snapshot source changed: {source}')
            files.append(source.name)
        if _fingerprints(project) != before:
            raise RuntimeError('Snapshot sources changed during copy')
        hashes = {p.name: before[p] for p in sources}
        latest = max(entries, key=lambda e: e['version'], default=None)
        preset = presets[0] if len(presets) == 1 else 'multiple'
        if (latest and latest.get('content_sha256') == hashes and latest.get('audience') == audience
                and latest.get('preset') == preset and latest.get('presets') == presets):
            old = versions / f"v{latest['version']}"
            if all((old / name).is_file() and not (old / name).is_symlink() and
                   hashlib.sha256((old / name).read_bytes()).hexdigest() == digest
                   for name, digest in hashes.items()):
                return latest['version']
        entry = {'version': number, 'created_at': datetime.now(timezone.utc).isoformat(),
                 'audience': audience, 'preset': preset, 'presets': presets,
                 'files': files, 'content_sha256': hashes}
        fd, temp = tempfile.mkstemp(dir=versions, prefix='.versions-', suffix='.tmp')
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(entries + [entry], f, ensure_ascii=False, indent=2)
            f.write(chr(10))
            f.flush()
            os.fsync(f.fileno())
        if destination.exists():
            raise FileExistsError(f'Version already exists: {destination}')
        import uuid
        token = uuid.uuid4().hex
        (stage / '.history-owner').write_text(token, encoding='ascii')
        index = versions / 'versions.json'
        record = {'token': token, 'stage': stage.name, 'temp': Path(temp).name,
                  'destination': destination.name, 'old_index': _digest_bytes(index.read_bytes()) if index.exists() else None,
                  'new_index': _digest_bytes(Path(temp).read_bytes()), 'hashes': hashes}
        journal = versions / '.history-journal'
        journal_fd, journal_tmp = tempfile.mkstemp(dir=versions, prefix='.history-journal-', suffix='.tmp')
        try:
            with os.fdopen(journal_fd, 'w', encoding='utf-8') as f:
                json.dump(record, f)
                f.flush()
                os.fsync(f.fileno())
            os.link(journal_tmp, journal)
            journal_created = True
        finally:
            Path(journal_tmp).unlink(missing_ok=True)
        os.rename(stage, destination)
        os.replace(temp, index)
        temp = None
        _recover(versions)
        journal_created = False
    except BaseException:
        if journal_created:
            _recover(versions)
        elif temp is not None:
            Path(temp).unlink(missing_ok=True)
        raise
    finally:
        if stage.exists() and not journal_created:
            shutil.rmtree(stage)
    return number

def save_version(project_id: str) -> int:
    # Serialize duplicate saves while keeping the wait bounded if another
    # project operation is still active.
    with project_lock(project_id, blocking=True):
        project = _project(project_id)
        output = project / 'output'
        versions = output / 'versions'
        if output.is_symlink() or versions.is_symlink():
            raise ValueError('Cannot snapshot through a symbolic-link output or versions directory')
        with _lock(versions):
            return _save(project_id, project, versions)


def _isolated_replay(project: Path, project_id: str, replay, generate) -> dict:
    with project_lock(project_id, blocking=False):
        return _isolated_replay_locked(project, project_id, replay, generate)


def _isolated_replay_locked(project: Path, project_id: str, replay, generate) -> dict:
    """Exercise trusted injected runners on disposable copies; never publish.

    Runners receive a data root and project ID and must honor that root. This
    is not a sandbox for untrusted callbacks or for external browser actions.
    """
    storage._check_id(project_id)
    project = Path(project)
    if project.name != project_id or project.is_symlink() or not project.is_dir():
        raise ValueError('Expected a non-symlink project directory matching project ID')
    for root, dirs, files in os.walk(project, followlinks=False):
        for name in dirs + files:
            if (Path(root) / name).is_symlink():
                raise ValueError('Cannot stage a project containing symbolic links')
    with tempfile.TemporaryDirectory(prefix='replay-stage-') as tmp:
        root = Path(tmp)
        # Preserve a separate copy before any runner can change the staged tree.
        preserved = root / 'preserved' / project_id
        staged_root = root / 'work'
        shutil.copytree(project, preserved)
        shutil.copytree(preserved, staged_root / project_id)
        summary = replay(staged_root, project_id)
        if (not isinstance(summary, dict) or type(summary.get('steps_ok')) is not int or
                summary['steps_ok'] < 1 or type(summary.get('steps_failed')) is not int or
                summary['steps_failed'] != 0):
            detail = summary.get('first_failure') if isinstance(summary, dict) else None
            raise ValueError(f'Replay incomplete: {detail or "invalid or empty replay summary"}')
        result = generate(staged_root, project_id)
        try:
            draft = json.loads((staged_root / project_id / 'script.json').read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            raise ValueError('Generated draft script missing or invalid') from exc
        if (not isinstance(result, dict) or result != draft or draft.get('status') != 'draft' or
                not isinstance(draft.get('segments'), list) or not draft['segments']):
            raise ValueError('Generated draft script is incomplete or inconsistent')
        return {'summary': summary, 'draft': draft}


def _run_replay_worker(data_dir: Path, project_id: str) -> dict:
    """Run real replay and generation in a separate process with its own root."""
    import sys
    storage._check_id(project_id)
    env = os.environ.copy()
    env['DATA_DIR'] = str(Path(data_dir).resolve())
    try:
        result = subprocess.run([sys.executable, '-m', 'core.replay_worker', project_id],
                                env=env, cwd=str(Path(__file__).resolve().parent.parent),
                                capture_output=True, text=True, timeout=3600)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError('Replay worker failed to start or timed out') from exc
    if result.returncode != 0:
        # Browser/LLM diagnostics can contain credentials; never return them.
        raise RuntimeError('Replay worker failed; no staged result was published')
    try:
        payload = json.loads(result.stdout)
        if not isinstance(payload, dict):
            raise ValueError('invalid payload')
        return payload
    except ValueError as exc:
        raise RuntimeError('Replay worker returned invalid output') from exc


def regeneration_ready(project_id: str) -> tuple[bool, str]:
    """Check transaction and replay prerequisites without taking actions."""
    return _experimental_regeneration_ready(project_id)


def _experimental_regeneration_ready(project_id: str) -> tuple[bool, str]:
    """Check basic prerequisites without replaying or modifying the project."""
    try:
        if shutil.which('ffprobe') is None:
            raise ValueError('ffprobe is required to validate the replay recording before publishing')
        from core.regeneration_transaction import digest
        with project_lock(project_id):
            project = _project(project_id)
            if project.is_symlink() or project.resolve().parent != storage._data_dir().resolve():
                raise ValueError('Unsafe project directory')
            if not (project / 'output').is_dir():
                return False, 'Build a video on the Review page before creating a new version.'
            digest(project)
            _validated_sources(project, _fingerprints(project))
            project_data = storage.read_project(project_id)
            steps = storage.read_steps(project_id)
            if (not isinstance(project_data, dict) or not isinstance(project_data.get('app_url'), str)
                    or not project_data['app_url'].strip()):
                raise ValueError('A project URL is required for replay')
            if (not isinstance(steps, list) or not steps or
                    any(not isinstance(step, dict) or not step.get('instruction') for step in steps)):
                raise ValueError('At least one valid recorded step is required')
            from core.capture import validate_replay_steps
            from core.script_engine import VALID_AUDIENCES
            from urllib.parse import urlsplit
            url = urlsplit(project_data['app_url'].strip())
            if url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password:
                raise ValueError('Project URL must be an HTTP(S) address without credentials')
            validate_replay_steps(steps, project_data['app_url'].strip())
            if any(not isinstance(step.get('expected_screen'), str) or not step['expected_screen'].strip() for step in steps):
                raise ValueError('Each replay step needs an expected screen description')
            if any(type(step.get('step_id')) is not int or step['step_id'] < 1 for step in steps) or len({step['step_id'] for step in steps}) != len(steps):
                raise ValueError('Replay step IDs must be unique positive integers')
            brief = storage.read_brief(project_id)
            if (not isinstance(brief, dict) or str(brief.get('audience') or '').strip().lower() not in VALID_AUDIENCES
                    or brief.get('preset') not in PRESETS):
                raise ValueError('The demo brief needs a supported audience and preset')
            from core.rag import _document_files
            if not _document_files(project_id):
                raise ValueError(NO_DOCS_FOR_VERSION)
        return True, 'Confirmation required: replay may cause external actions and paid AI calls.'
    except OSError as exc:
        import logging
        logging.getLogger(__name__).warning('Regeneration readiness file error: type=%s errno=%s', type(exc).__name__, exc.errno)
        return False, 'Project files are unavailable. Reopen the project and check its saved files.'
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning('Regeneration readiness error: type=%s', type(exc).__name__)
        if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError):
            message = str(exc)
            safe = {
                'ffprobe is required to validate the replay recording before publishing',
                'Unsafe project directory', 'A project URL is required for replay',
                'At least one valid recorded step is required',
                'Project URL must be an HTTP(S) address without credentials',
                'Each replay step needs an expected screen description',
                'Replay step IDs must be unique positive integers',
                'The demo brief needs a supported audience and preset',
                NO_DOCS_FOR_VERSION,
                'Invalid replay origin URL', 'Invalid replay origin port',
                'Replay requires at least one stored step',
                'Render publishing is incomplete; recover or rerender before saving',
            }
            replay_reasons = (
                r'is not an object',
                r'has a missing or malformed stored action',
                r'navigation origin mismatch',
                r"types into a one-time or verification code field\. These codes change every time, so this step can't be replayed automatically\.",
                r'types a saved value into a credential field\. Only the demo login placeholders can be replayed\.',
                r'uses a demo login placeholder that cannot be replayed\. A placeholder must be the whole value of a typing step\.',
                r"types the demo login, but the product's address is unknown, so the page cannot be checked first\.",
            )
            if message in safe or re.fullmatch(r'Replay step [0-9]+ (?:' + '|'.join(replay_reasons) + r')', message):
                return False, message
            if message.endswith('rerender before saving') or message == 'Render publishing is incomplete; recover or rerender before saving':
                return False, 'The existing video or approved script cannot be verified. Rebuild the video before creating a new version.'
        return False, 'Project data could not be checked. Review the project setup and try again.'


def start_new_version(project_id: str, confirm_external_actions: bool = False) -> str:
    """Snapshot, replay in an isolated root, and publish under a project lock."""
    if confirm_external_actions is not True:
        return ('Safe replay requires confirmation: replay may perform irreversible external actions '
                'and incur paid AI calls. No snapshot, replay, or generation was started.')
    return _experimental_start_new_version(project_id)


def _validate_staged_draft(original, steps, log, draft, brief):
    """Reject altered replay inputs or a draft Review cannot safely use."""
    if (not isinstance(original, list) or not original or not isinstance(steps, list)
            or not isinstance(log, list) or not isinstance(draft, dict)
            or not isinstance(brief, dict) or draft.get('status') != 'draft'
            or draft.get('audience') != str(brief.get('audience') or '').strip().lower()
            or draft.get('preset') != brief.get('preset') or draft.get('preset') not in PRESETS
            or not isinstance(draft.get('segments'), list)
            or not (len(original) == len(steps) == len(log) == len(draft['segments']))):
        raise ValueError('Replay artifacts are inconsistent')
    step_ids, segment_ids = set(), set()
    keys = ('step_id', 'instruction', 'expected_screen', 'action', 'target', 'value')
    for before, after, entry, segment in zip(original, steps, log, draft['segments']):
        if not all(isinstance(x, dict) for x in (before, after, entry, segment)):
            raise ValueError('Replay artifacts are inconsistent')
        step_id, segment_id = before.get('step_id'), segment.get('segment_id')
        if (type(step_id) is not int or step_id < 1 or step_id in step_ids
                or type(segment_id) is not int or segment_id < 1 or segment_id in segment_ids
                or any(before.get(k) != after.get(k) for k in keys)
                or entry.get('step_id') != step_id or entry.get('status') != 'ok'
                or segment.get('step_id') != step_id or segment.get('approved') is not False
                or type(segment.get('supported')) is not bool
                or not isinstance(segment.get('support_reason'), str)
                or not isinstance(segment.get('narration'), str) or not segment['narration'].strip()
                or not isinstance(segment.get('sources'), list)
                or any(not isinstance(s, str) or not s.strip() for s in segment['sources'])):
            raise ValueError('Replay artifacts are inconsistent')
        step_ids.add(step_id)
        segment_ids.add(segment_id)
        for key in ('start_s', 'end_s'):
            v, expected = segment.get(key), entry.get(key)
            if (type(v) not in (int, float) or type(expected) not in (int, float)
                    or not math.isfinite(v) or v != expected):
                raise ValueError('Replay artifacts have invalid timing')
        if segment['start_s'] < 0 or segment['end_s'] <= segment['start_s']:
            raise ValueError('Replay artifacts have invalid timing')


def _validate_staged_media(stage: Path, log: list[dict]) -> None:
    """Reject broken recordings and screenshots before changing live files."""
    video = stage / 'recording' / 'video.webm'
    if video.is_symlink() or not video.is_file() or video.stat().st_size == 0:
        raise ValueError('Replay recording missing or empty')
    try:
        result = subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format',
                                 '-of', 'json', str(video)], capture_output=True,
                                text=True, timeout=30, check=True)
        info = json.loads(result.stdout)
        duration = float(info['format']['duration'])
        if (not math.isfinite(duration) or duration <= 0 or
                not any(isinstance(s, dict) and s.get('codec_type') == 'video'
                        and s.get('width', 0) > 0 and s.get('height', 0) > 0
                        for s in info['streams'])):
            raise ValueError('missing video stream or duration')
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
        raise ValueError('Replay recording is invalid or ffprobe is unavailable') from exc
    from PIL import Image
    for entry in log:
        shot = entry.get('screenshot') if isinstance(entry, dict) else None
        if (not isinstance(entry, dict) or type(entry.get('step_id')) is not int or
                shot != f"screens/step_{entry['step_id']:02d}.png"):
            raise ValueError('Invalid replay screenshot path')
        image = stage / shot
        if image.is_symlink() or not image.is_file() or image.stat().st_size == 0:
            raise ValueError('Replay screenshot missing or empty')
        try:
            with Image.open(image) as picture:
                picture.verify()
        except (OSError, ValueError) as exc:
            raise ValueError('Replay screenshot is invalid') from exc


def _experimental_start_new_version(project_id: str) -> str:
    """Stage replay and publish validated artifacts under the project lock."""
    from core.regeneration_transaction import NAMES, digest, publish, recover
    import uuid
    root = storage._data_dir().resolve()
    with project_lock(project_id):
        project = _project(project_id)
        if project.is_symlink() or project.parent.resolve() != root:
            raise ValueError('Unsafe project directory')
        recover(project, root)
        ready, reason = _experimental_regeneration_ready(project_id)
        if not ready:
            raise ValueError(reason)
        # Build or refresh the documentation index so the staged copy uses current documents.
        from core import rag
        rag.ensure_index(project_id)
        # Stage only trees without links, including output and snapshot history.
        digest(project)
        save_version(project_id)
        project_before = digest(project)
        old = {name: digest(project / name) for name in NAMES}
        tx = root / ('.regeneration-' + uuid.uuid4().hex)
        tx.mkdir()
        publication_started = False
        try:
            stage_root = tx / 'work'
            stage_root.mkdir()
            stage = stage_root / project_id
            shutil.copytree(project, stage)
            for name in ('recording', 'screens'):
                # Keep unrelated existing files in place. Replay replaces only the
                # recording and screenshot names it actually produces.
                (stage / name).mkdir(exist_ok=True)
            try:
                original_steps = json.loads((project / 'steps.json').read_text(encoding='utf-8'))
                original_brief = json.loads((project / 'brief.json').read_text(encoding='utf-8'))
            except (OSError, ValueError) as exc:
                raise ValueError('Original replay inputs are missing or invalid') from exc
            # A failed worker must never pass validation by leaving old media in place.
            (stage / 'recording' / 'video.webm').unlink(missing_ok=True)
            for step in original_steps:
                (stage / 'screens' / f"step_{step['step_id']:02d}.png").unlink(missing_ok=True)
            payload = _run_replay_worker(stage_root, project_id)
            summary = payload.get('summary') if isinstance(payload, dict) else None
            draft = payload.get('draft') if isinstance(payload, dict) else None
            if (not isinstance(summary, dict) or type(summary.get('steps_ok')) is not int or summary['steps_ok'] < 1
                    or type(summary.get('steps_failed')) is not int or summary['steps_failed'] != 0):
                raise ValueError('Replay incomplete; no staged result was published')
            try:
                disk_draft = json.loads((stage / 'script.json').read_text(encoding='utf-8'))
                steps = json.loads((stage / 'steps.json').read_text(encoding='utf-8'))
                log = json.loads((stage / 'action_log.json').read_text(encoding='utf-8'))
            except (OSError, ValueError) as exc:
                raise ValueError('Replay artifacts missing or invalid') from exc
            if (not isinstance(draft, dict) or draft != disk_draft or draft.get('status') != 'draft'
                    or not isinstance(draft.get('segments'), list) or not draft['segments']
                    or not isinstance(steps, list) or not steps or not isinstance(log, list)
                    or len(log) != len(steps) or len(log) != summary['steps_ok']
                    or any(not isinstance(entry, dict) or entry.get('status') != 'ok' for entry in log)
                    or any(not isinstance(step, dict) or 'step_id' not in step for step in steps)
                    or any('step_id' not in entry for entry in log)
                    or [step['step_id'] for step in steps] != [entry['step_id'] for entry in log]
                    or any(not isinstance(segment, dict) or 'step_id' not in segment for segment in draft['segments'])
                    or [segment['step_id'] for segment in draft['segments']] != [entry['step_id'] for entry in log]):
                raise ValueError('Replay artifacts are inconsistent')
            _validate_staged_draft(original_steps, steps, log, draft, original_brief)
            _validate_staged_media(stage, log)
            candidate = tx / 'candidate'
            candidate.mkdir()
            for name in NAMES:
                source = stage / name
                digest(source)
                os.rename(source, candidate / name)
            new = {name: digest(candidate / name) for name in NAMES}
            if digest(project) != project_before:
                raise ValueError('Project changed during staged replay; no result was published')
            publication_started = True
            publish(project, root, tx, old, new)
        finally:
            if not publication_started:
                shutil.rmtree(tx, ignore_errors=True)
        return 'New version ready. Review and approve the script on the Review screen.'

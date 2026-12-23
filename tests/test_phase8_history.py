import json
import sys
import types
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import pytest
import config
from core import history, storage

@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    storage.create_project('demo')
    storage.write_project('demo', {'demo_name': 'Example'})
    storage.write_brief('demo', {'audience': 'buyers', 'preset': 'website_3min'})
    storage.write_script('demo', {'status': 'approved'})
    root = storage.project_path('demo')
    (root / 'output/demo_website_3min.mp4').write_bytes(b'video')
    (root / 'output/captions.srt').write_text('captions')
    _verified_render(root)
    return root

def test_failed_history_journal_write_does_not_publish_partial_journal(project, monkeypatch):
    original_dump = history.json.dump
    def interrupt(record, file, *args, **kwargs):
        if isinstance(record, dict) and 'destination' in record:
            file.write('{')
            raise OSError('simulated interrupted journal write')
        return original_dump(record, file, *args, **kwargs)
    monkeypatch.setattr(history.json, 'dump', interrupt)
    with pytest.raises(OSError, match='simulated interrupted'):
        history.save_version('demo')
    assert not (project / 'output/versions/.history-journal').exists()
    monkeypatch.setattr(history.json, 'dump', original_dump)
    assert history.save_version('demo') == 1


def test_list_versions_refuses_busy_project(project):
    from concurrent.futures import ThreadPoolExecutor
    from core.project_lock import project_lock
    with project_lock('demo'):
        with ThreadPoolExecutor(max_workers=1) as pool:
            with pytest.raises(RuntimeError, match='busy'):
                pool.submit(history.list_versions, 'demo').result(timeout=5)


def test_regeneration_readiness_requires_verified_current_output_and_steps(project):
    (project / 'project.json').write_text(json.dumps({'project_id': 'demo', 'app_url': 'https://example.test'}))
    (project / 'steps.json').write_text(json.dumps([{'step_id': 1, 'instruction': 'Open page', 'expected_screen': 'Ready', 'action': 'wait'}]))
    (project / 'brief.json').write_text(json.dumps({'audience': 'new_user', 'preset': 'website_3min'}))
    (project / 'docs/guide.md').write_text('# Guide\n\nOpen the page to get started.')
    ready, reason = history._experimental_regeneration_ready('demo')
    assert ready, reason
    (project / 'output/.render-publishing').write_text('interrupted')
    ready, reason = history._experimental_regeneration_ready('demo')
    assert not ready and 'publish' in reason.lower()


def test_readiness_rejects_missing_recorded_action(project):
    (project / 'project.json').write_text(json.dumps({'project_id': 'demo', 'app_url': 'https://example.test'}))
    (project / 'steps.json').write_text(json.dumps([{'step_id': 1, 'instruction': 'Open'}]))
    ready, reason = history._experimental_regeneration_ready('demo')
    assert not ready and 'action' in reason.lower()
    assert not (project / 'output/versions').exists()


def test_readiness_rejects_missing_expected_screen_before_replay(project):
    (project / 'project.json').write_text(json.dumps({'project_id': 'demo', 'app_url': 'https://example.test'}))
    (project / 'steps.json').write_text(json.dumps([{'step_id': 1, 'instruction': 'Open', 'action': 'wait'}]))
    ready, reason = history._experimental_regeneration_ready('demo')
    assert not ready and 'expected' in reason.lower()


def test_readiness_rejects_invalid_brief_and_missing_index(project):
    (project / 'project.json').write_text(json.dumps({'project_id': 'demo', 'app_url': 'https://example.test'}))
    (project / 'steps.json').write_text(json.dumps([{'step_id': 1, 'instruction': 'Open', 'expected_screen': 'Ready', 'action': 'wait'}]))
    (project / 'brief.json').write_text(json.dumps({'audience': 'bogus', 'preset': 'website_3min'}))
    ready, _ = history._experimental_regeneration_ready('demo')
    assert not ready
    (project / 'brief.json').write_text(json.dumps({'audience': 'new_user', 'preset': 'website_3min'}))
    ready, reason = history._experimental_regeneration_ready('demo')
    assert not ready and 'document' in reason.lower()


def test_regeneration_checks_preconditions_before_snapshot_or_worker(project, monkeypatch):
    (project / 'project.json').write_text(json.dumps({'project_id': 'demo', 'app_url': 'https://example.test'}))
    (project / 'steps.json').write_text(json.dumps([{'step_id': 1, 'instruction': 'Open'}]))
    called = []
    monkeypatch.setattr(history, 'save_version', lambda _: called.append('snapshot'))
    monkeypatch.setattr(history, '_run_replay_worker', lambda *args: called.append('worker'))
    with pytest.raises(ValueError, match='action'):
        history._experimental_start_new_version('demo')
    assert called == []


def test_real_snapshot_preserved_during_mocked_regeneration(project, monkeypatch):
    import shutil
    import subprocess
    from PIL import Image
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('ffmpeg and ffprobe required')
    (project / 'recording').mkdir(exist_ok=True)
    (project / 'screens').mkdir(exist_ok=True)
    (project / 'recording/video.webm').write_bytes(b'previous recording')
    (project / 'screens/old.png').write_bytes(b'previous screenshot')
    (project / 'screens/user-notes.txt').write_text('keep this file')
    (project / 'project.json').write_text(json.dumps({'project_id': 'demo', 'app_url': 'https://example.test'}))
    (project / 'steps.json').write_text(json.dumps([{'step_id': 1, 'instruction': 'Open', 'expected_screen': 'Ready', 'action': 'wait'}]))
    (project / 'brief.json').write_text(json.dumps({'audience': 'new_user', 'preset': 'website_3min'}))
    (project / 'docs/guide.md').write_text('# Guide\n\nOpen the page to get started.')
    (project / 'action_log.json').write_text('[{"step_id": 1}]')
    old_script = (project / 'script.json').read_bytes()
    old_video = (project / 'output/demo_website_3min.mp4').read_bytes()
    def worker(root, project_id):
        stage = root / project_id
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        'color=black:s=64x64:r=10:d=1', '-c:v', 'libvpx-vp9', '-y',
                        str(stage / 'recording/video.webm')], check=True)
        Image.new('RGB', (8, 8)).save(stage / 'screens/step_01.png')
        (stage / 'action_log.json').write_text(json.dumps([{'step_id': 1, 'status': 'ok', 'screenshot': 'screens/step_01.png', 'start_s': 0, 'end_s': 1}]))
        draft = {'status': 'draft', 'audience': 'new_user', 'preset': 'website_3min', 'segments': [{'segment_id': 1, 'step_id': 1, 'start_s': 0, 'end_s': 1, 'narration': 'New draft', 'sources': [], 'supported': False, 'support_reason': '', 'approved': False}]}
        (stage / 'script.json').write_text(json.dumps(draft))
        return {'summary': {'steps_ok': 1, 'steps_failed': 0}, 'draft': draft}
    monkeypatch.setattr(history, '_run_replay_worker', worker)
    from core import rag
    monkeypatch.setattr(rag, 'ensure_index', lambda project_id: False)
    message = history._experimental_start_new_version('demo')
    assert 'New version ready' in message
    assert (project / 'output/versions/v1/script.json').read_bytes() == old_script
    assert (project / 'output/versions/v1/demo_website_3min.mp4').read_bytes() == old_video
    assert (project / 'output/demo_website_3min.mp4').read_bytes() == old_video
    assert (project / 'screens/user-notes.txt').read_text() == 'keep this file'
    assert json.loads((project / 'script.json').read_text())['status'] == 'draft'
    tx = next(project.parent.glob('.regeneration-*'))
    assert (tx / 'backup/recording/video.webm').read_bytes() == b'previous recording'
    assert (tx / 'backup/screens/old.png').read_bytes() == b'previous screenshot'


def test_save_and_list_guide_format(project):
    assert history.list_versions('demo') == []
    assert history.save_version('demo') == 1
    _change_script(project)
    assert history.save_version('demo') == 2
    versions = history.list_versions('demo')
    assert [v['version'] for v in versions] == [2, 1]
    first = versions[1]
    assert first['audience'] == 'actual' and first['preset'] == 'website_3min'
    datetime.fromisoformat(first['created_at'])
    assert set(first['files']) == {'demo_website_3min.mp4', 'captions.srt', 'captions_website_3min.srt', 'render_manifest.json', 'script.json'}
    assert (project / 'output/versions/v1/demo_website_3min.mp4').read_bytes() == (project / 'output/demo_website_3min.mp4').read_bytes()
    assert (project / 'output/versions/v1/script.json').exists()
    assert json.loads((project / 'output/versions/versions.json').read_text()) == list(reversed(versions))

def test_existing_unlisted_directory_is_not_overwritten(project):
    existing = project / 'output/versions/v1'
    existing.mkdir(parents=True)
    (existing / 'keep').write_text('safe')
    assert history.save_version('demo') == 2
    assert (existing / 'keep').read_text() == 'safe'

def test_missing_script_is_rejected(project):
    (project / 'script.json').unlink()
    with pytest.raises(ValueError, match='script'):
        history.save_version('demo')


def test_unmanifested_uppercase_mp4_is_rejected(project):
    (project / 'output/alternate.MP4').write_bytes(b'video')
    with pytest.raises(ValueError, match='Unmanifested'):
        history.save_version('demo')

def test_copy_failure_rolls_back(project, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError('copy failed')
    monkeypatch.setattr(history.shutil, 'copy2', fail)
    with pytest.raises(OSError, match='copy failed'):
        history.save_version('demo')
    assert history.list_versions('demo') == []
    assert not (project / 'output/versions/v1').exists()

def test_concurrent_saves_have_unique_entries(project):
    with ThreadPoolExecutor(max_workers=8) as pool:
        nums = list(pool.map(history.save_version, ['demo'] * 8))
    assert nums == [1] * 8
    assert [v['version'] for v in history.list_versions('demo')] == [1]

def test_missing_writer_fails_before_saving_or_capture(project, monkeypatch):
    calls = []
    monkeypatch.setitem(sys.modules, 'core.capture', types.SimpleNamespace(run_capture=lambda *a, **k: calls.append('capture')))
    monkeypatch.setitem(sys.modules, 'core.script_engine', types.SimpleNamespace())
    message = history.start_new_version('demo')
    assert 'safe replay' in message.lower()
    assert not calls and history.list_versions('demo') == []

def test_replay_fails_closed_even_with_dependencies(project, monkeypatch):
    calls = []
    monkeypatch.setitem(sys.modules, 'core.capture', types.SimpleNamespace(run_capture=lambda *a, **k: calls.append('capture')))
    monkeypatch.setitem(sys.modules, 'core.script_engine', types.SimpleNamespace(write_script=lambda *a: calls.append('write')))
    original = (project / 'script.json').read_bytes()
    message = history.start_new_version('demo')
    assert 'safe' in message.lower() and 'replay' in message.lower()
    assert not calls and history.list_versions('demo') == []
    assert (project / 'script.json').read_bytes() == original

def test_malformed_index_is_not_overwritten(project):
    index = project / 'output/versions/versions.json'
    index.parent.mkdir()
    index.write_text('{bad')
    with pytest.raises(ValueError):
        history.save_version('demo')
    assert index.read_text() == '{bad'

def test_index_write_failure_preserves_previous_version(project, monkeypatch):
    history.save_version('demo')
    index = project / 'output/versions/versions.json'
    previous = index.read_bytes()
    _change_script(project)
    def fail(*args):
        raise OSError('replace failed')
    monkeypatch.setattr(history.os, 'replace', fail)
    with pytest.raises(OSError, match='replace failed'):
        history.save_version('demo')
    assert index.read_bytes() == previous
    assert not (index.parent / 'v2').exists()

def test_root_captions_and_conflict(project):
    (project / 'captions.srt').write_text('root')
    with pytest.raises(ValueError, match='caption'):
        history.save_version('demo')
    (project / 'captions.srt').write_text('caption')
    (project / 'output/captions.srt').unlink()
    history.save_version('demo')
    assert (project / 'output/versions/v1/captions.srt').read_text() == 'caption'


def test_source_mutation_during_copy_aborts(project, monkeypatch):
    history.save_version('demo')
    index = (project / 'output/versions/versions.json').read_bytes()
    _change_script(project)
    real_copy = history.shutil.copy2
    def mutate(source, dest):
        result = real_copy(source, dest)
        (project / 'brief.json').write_text('{"audience": "changed"}')
        return result
    monkeypatch.setattr(history.shutil, 'copy2', mutate)
    with pytest.raises(RuntimeError, match='changed'):
        history.save_version('demo')
    assert (project / 'output/versions/versions.json').read_bytes() == index
    assert not (project / 'output/versions/v2').exists()


def test_final_directory_not_visible_during_copy(project, monkeypatch):
    real_copy = history.shutil.copy2
    def check(source, dest):
        assert not (project / 'output/versions/v1').exists()
        return real_copy(source, dest)
    monkeypatch.setattr(history.shutil, 'copy2', check)
    history.save_version('demo')
    assert (project / 'output/versions/v1/script.json').exists()


def _verified_render(project):
    import hashlib, subprocess
    script = {"status": "approved", "audience": "actual"}
    storage.write_script("demo", script)
    output = project / "output"
    video = output / "demo_website_3min.mp4"
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=size=16x16:rate=1:duration=1", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:v", "mpeg4", "-c:a", "aac", str(video)], check=True, capture_output=True)
    captions = output / "captions_website_3min.srt"
    captions.write_text("caption")
    (output / "captions.srt").write_text("caption")
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    manifest = {"schema_version": 1, "presets": {"website_3min": {"video": video.name, "video_sha256": digest(video), "captions": captions.name, "captions_sha256": digest(captions), "script_sha256": digest(project / "script.json"), "audience": "actual", "duration_s": 1}}}
    (output / "render_manifest.json").write_text(json.dumps(manifest))
    return manifest

def test_verified_manifest_snapshot_and_direct_duplicate(project):
    _verified_render(project)
    assert history.save_version("demo") == 1
    assert history.save_version("demo") == 1
    entry = history.list_versions("demo")[0]
    assert entry["audience"] == "actual"
    assert entry["preset"] == "website_3min"
    assert {"render_manifest.json", "captions_website_3min.srt", "captions.srt"} <= set(entry["files"])

def test_manifest_hash_mismatch_rejected(project):
    _verified_render(project)
    (project / "output/captions_website_3min.srt").write_text("tampered")
    with pytest.raises(ValueError, match="(?i)(hash|checksum|mismatch)"):
        history.save_version("demo")
    assert not (project / "output/versions/v1").exists()


def _change_script(project):
    import hashlib
    script = project / 'script.json'
    data = json.loads(script.read_text())
    data['revision'] = data.get('revision', 0) + 1
    script.write_text(json.dumps(data))
    manifest_path = project / 'output/render_manifest.json'
    manifest = json.loads(manifest_path.read_text())
    for item in manifest['presets'].values():
        item['script_sha256'] = hashlib.sha256(script.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest))


@pytest.mark.parametrize("case", ["marker", "missing_manifest", "bad_path", "stale_script", "invalid_video", "legacy_caption"])
def test_inconsistent_render_fails_closed(project, case):
    import hashlib
    output = project / 'output'
    manifest_path = output / 'render_manifest.json'
    manifest = json.loads(manifest_path.read_text())
    item = manifest['presets']['website_3min']
    if case == 'marker':
        (output / '.render-publishing').write_text('pending')
    elif case == 'missing_manifest':
        manifest_path.unlink()
    elif case == 'bad_path':
        item['video'] = '../demo_website_3min.mp4'
        manifest_path.write_text(json.dumps(manifest))
    elif case == 'stale_script':
        (project / 'script.json').write_text('{"audience":"actual","changed":true}')
    elif case == 'invalid_video':
        video = output / item['video']
        video.write_bytes(b'not a video')
        item['video_sha256'] = hashlib.sha256(video.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(manifest))
    else:
        (output / 'captions.srt').write_text('wrong')
    with pytest.raises(ValueError):
        history.save_version('demo')
    assert history.list_versions('demo') == []

def test_multiple_presets_preserve_caption_associations(project):
    import hashlib, shutil
    output = project / 'output'
    path = output / 'render_manifest.json'
    manifest = json.loads(path.read_text())
    original = manifest['presets']['website_3min']
    for preset in ('social_60s', 'full_walkthrough'):
        video = output / f'demo_{preset}.mp4'
        shutil.copy2(output / original['video'], video)
        captions = output / f'captions_{preset}.srt'
        captions.write_text(preset)
        manifest['presets'][preset] = {**original, 'video': video.name, 'captions': captions.name, 'captions_sha256': hashlib.sha256(captions.read_bytes()).hexdigest()}
    path.write_text(json.dumps(manifest))
    history.save_version('demo')
    entry = history.list_versions('demo')[0]
    assert entry['preset'] == 'multiple'
    assert entry['presets'] == sorted(manifest['presets'])
    for preset in manifest['presets']:
        assert (output / 'versions/v1' / f'captions_{preset}.srt').read_bytes() == (output / f'captions_{preset}.srt').read_bytes()


def test_marker_directory_has_recovery_diagnostic(project):
    (project / 'output/.render-publishing').mkdir()
    with pytest.raises(ValueError, match='(?i)recover|rerender'):
        history.save_version('demo')


def test_empty_manifest_captions_rejected(project):
    import hashlib
    out = project / 'output'
    captions = out / 'captions_website_3min.srt'
    captions.write_bytes(b'')
    (out / 'captions.srt').unlink()
    path = out / 'render_manifest.json'
    manifest = json.loads(path.read_text())
    manifest['presets']['website_3min']['captions_sha256'] = hashlib.sha256(b'').hexdigest()
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='(?i)caption'):
        history.save_version('demo')


def test_silent_video_rejected(project):
    import hashlib, subprocess
    out = project / 'output'
    video = out / 'demo_website_3min.mp4'
    subprocess.run(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'color=size=16x16:rate=1:duration=1', '-c:v', 'mpeg4', str(video)], check=True, capture_output=True)
    path = out / 'render_manifest.json'
    manifest = json.loads(path.read_text())
    manifest['presets']['website_3min']['video_sha256'] = hashlib.sha256(video.read_bytes()).hexdigest()
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='(?i)playable|audio'):
        history.save_version('demo')


@pytest.mark.parametrize('phase', ['before_rename', 'rename', 'replace'])
def test_abrupt_child_crash_recovers(project, phase):
    import subprocess
    history.save_version('demo')
    _change_script(project)
    versions = project / 'output/versions'
    old = (versions / 'v1/script.json').read_bytes()
    code = r"""
import os, sys, config
from pathlib import Path
from core import history
config.DATA_DIR = Path(sys.argv[1])
phase = sys.argv[2]
if phase in ('before_rename', 'rename'):
    original = history.os.rename
    def crash(a, b):
        if phase == 'before_rename':
            os._exit(71)
        result = original(a, b)
        os._exit(71)
    history.os.rename = crash
else:
    original = history.os.replace
    def crash(a, b):
        if str(b).endswith('versions.json'):
            original(a, b)
            os._exit(71)
        return original(a, b)
    history.os.replace = crash
history.save_version('demo')
"""
    child = subprocess.run([sys.executable, '-c', code, str(project.parent), phase], timeout=45)
    assert child.returncode == 71
    assert history.save_version('demo') == 2
    assert [x['version'] for x in history.list_versions('demo')] == [2, 1]
    assert (versions / 'v1/script.json').read_bytes() == old
    assert (versions / 'v2/script.json').read_bytes() == (project / 'script.json').read_bytes()


@pytest.mark.parametrize('streams,duration', [(['video'], '1'), (['audio'], '1'), (['video', 'audio'], 'nan'), (['video', 'audio'], '3')])
def test_invalid_ffprobe_results_rejected(project, monkeypatch, streams, duration):
    result = types.SimpleNamespace(stdout=json.dumps({'streams': [{'codec_type': s} for s in streams], 'format': {'duration': duration}}))
    monkeypatch.setattr(history.subprocess, 'run', lambda *args, **kwargs: result)
    with pytest.raises(ValueError, match='playable'):
        history.save_version('demo')
    assert history.list_versions('demo') == []


def test_recovery_refuses_modified_snapshot(project):
    import subprocess
    code = r"""
import os, sys, config
from pathlib import Path
from core import history
config.DATA_DIR = Path(sys.argv[1])
original = history.os.rename
def crash(a, b):
    original(a, b)
    os._exit(71)
history.os.rename = crash
history.save_version('demo')
"""
    result = subprocess.run([sys.executable, '-c', code, str(project.parent)], timeout=45)
    assert result.returncode == 71
    dest = project / 'output/versions/v1'
    (dest / 'user-file').write_text('preserve')
    with pytest.raises(ValueError, match='recovery'):
        history.save_version('demo')
    assert (dest / 'user-file').read_text() == 'preserve'
    assert history.list_versions('demo') == []

import json
from pathlib import Path

import pytest

from core import assembler


def test_title_card_uses_approved_script_audience(tmp_path, monkeypatch):
    recording = tmp_path / 'recording' / 'video.webm'
    recording.parent.mkdir()
    recording.touch()
    monkeypatch.setattr(assembler.storage, 'project_path', lambda _: tmp_path)
    monkeypatch.setattr(assembler.storage, 'read_project', lambda _: {'demo_name': 'Demo'})
    monkeypatch.setattr(assembler.storage, 'read_brief', lambda _: {'audience': 'developers'})
    monkeypatch.setattr(assembler.storage, 'read_script', lambda _: {
        'status': 'approved', 'audience': 'business_buyers',
        'segments': [{'segment_id': 1, 'approved': True, 'start_s': 0, 'end_s': 1}],
    })
    monkeypatch.setattr(assembler, '_probe_duration', lambda _: 2)
    monkeypatch.setattr(assembler.tts, 'make_voiceover', lambda _: [{'segment_id': 1, 'duration_s': 1}])
    class Source:
        def without_audio(self):
            return self
        def close(self):
            pass
    monkeypatch.setattr(assembler, 'VideoFileClip', lambda _: Source())
    monkeypatch.setattr(assembler.storage, 'read_steps', lambda _: [])
    cards = []
    def capture_card(text, width, height, **kwargs):
        cards.append((text, kwargs.get('subtitle')))
        raise RuntimeError('captured title')
    monkeypatch.setattr(assembler, '_card_image', capture_card)
    with pytest.raises(RuntimeError, match='captured title'):
        assembler._build_video('project', 'social_60s')
    assert cards == [('Demo', f'Business Buyers · {assembler.PRESET_LABELS["social_60s"]}')]


def test_render_publishes_bound_preset_captions(tmp_path, monkeypatch):
    (tmp_path / 'script.json').write_text(json.dumps({'status': 'approved', 'audience': 'buyers'}))
    monkeypatch.setattr(assembler.storage, 'project_path', lambda _: tmp_path)
    class Base:
        duration = 2.0
        def write_videofile(self, path, **kwargs):
            Path(path).write_bytes(b'video')
    monkeypatch.setattr(assembler, '_build_video', lambda *_: (Base(), [{'start': 0, 'end': 1, 'text': 'hello'}], [], None))
    monkeypatch.setattr(assembler, '_probe_output', lambda _: 2.0, raising=False)
    assembler.render('project', 'social_60s')
    manifest = json.loads((tmp_path / 'output/render_manifest.json').read_text())
    entry = manifest['presets']['social_60s']
    assert entry['audience'] == 'buyers'
    assert (tmp_path / 'output' / entry['captions']).read_text().endswith('hello\n')
    assert assembler.verify_render_manifest(tmp_path / 'output', 'social_60s')


def setup_fake(tmp_path, monkeypatch):
    (tmp_path / 'script.json').write_text(json.dumps({'status': 'approved', 'audience': 'buyers'}))
    monkeypatch.setattr(assembler.storage, 'project_path', lambda _: tmp_path)
    class Base:
        duration = 2
        def write_videofile(self, path, **kwargs):
            Path(path).write_bytes(Path(path).name.encode())
    def build(_, preset):
        return Base(), [{'start': 0, 'end': 1, 'text': preset}], [], None
    monkeypatch.setattr(assembler, '_build_video', build)
    monkeypatch.setattr(assembler, '_probe_output', lambda _: 2.0)


def test_preset_order_and_tamper(tmp_path, monkeypatch):
    setup_fake(tmp_path, monkeypatch)
    for preset in ('website_3min', 'social_60s', 'website_3min'):
        assembler.render('p', preset)
    output = tmp_path / 'output'
    for preset in ('website_3min', 'social_60s'):
        assert assembler.verify_render_manifest(output, preset)
        assert preset in (output / f'captions_{preset}.srt').read_text()
    assert 'website_3min' in (output / 'captions.srt').read_text()
    (output / 'captions_social_60s.srt').write_text('tampered')
    assert not assembler.verify_render_manifest(output, 'social_60s')


def test_publish_failure_restores_all_bytes(tmp_path, monkeypatch):
    setup_fake(tmp_path, monkeypatch)
    assembler.render('p', 'social_60s')
    output = tmp_path / 'output'
    old = {p.name: p.read_bytes() for p in output.iterdir() if p.is_file() and not p.name.startswith('.')}
    original = assembler.os.replace
    calls = []
    def fail(src, dst):
        calls.append(dst)
        if len(calls) == 3:
            raise KeyboardInterrupt()
        original(src, dst)
    monkeypatch.setattr(assembler.os, 'replace', fail)
    with pytest.raises(KeyboardInterrupt):
        assembler.render('p', 'social_60s')
    assert {name: (output / name).read_bytes() for name in old} == old
    assert assembler.verify_render_manifest(output, 'social_60s')


def test_interrupted_publication_recovers_before_next_render(tmp_path, monkeypatch):
    setup_fake(tmp_path, monkeypatch)
    assembler.render('p', 'social_60s')
    output = tmp_path / 'output'
    names = ['captions.srt', 'demo_social_60s.mp4', 'captions_social_60s.srt', 'render_manifest.json']
    old = {n: (output / n).read_bytes() for n in names}
    marker = output / '.render-publishing'
    marker.mkdir()
    for n in names:
        (marker / n).write_bytes(old[n])
    (marker / 'journal.json').write_text(json.dumps({n: True for n in names}))
    (output / names[0]).write_text('partial')
    assert not assembler.verify_render_manifest(output, 'social_60s')
    monkeypatch.setattr(assembler, '_build_video', lambda *_: (_ for _ in ()).throw(RuntimeError('stop')))
    with pytest.raises(RuntimeError, match='stop'):
        assembler.render('p', 'social_60s')
    assert {n: (output / n).read_bytes() for n in names} == old
    assert assembler.verify_render_manifest(output, 'social_60s')


def test_encode_failure_preserves_prior_publication(tmp_path, monkeypatch):
    setup_fake(tmp_path, monkeypatch)
    assembler.render('p', 'social_60s')
    output = tmp_path / 'output'
    old = {p.name: p.read_bytes() for p in output.iterdir() if p.is_file() and not p.name.startswith('.')}
    class Bad:
        def write_videofile(self, path, **kwargs):
            Path(path).write_bytes(b'partial')
            raise RuntimeError('encode failed')
    monkeypatch.setattr(assembler, '_build_video', lambda *_: (Bad(), [{'start': 0, 'end': 1, 'text': 'hello'}], [], None))
    with pytest.raises(RuntimeError, match='encode failed'):
        assembler.render('p', 'social_60s')
    assert {name: (output / name).read_bytes() for name in old} == old


def test_empty_captions_do_not_replace_previous_publication(tmp_path, monkeypatch):
    setup_fake(tmp_path, monkeypatch)
    assembler.render('p', 'social_60s')
    output = tmp_path / 'output'
    old = {p.name: p.read_bytes() for p in output.iterdir() if p.is_file() and not p.name.startswith('.')}
    class Base:
        def write_videofile(self, path, **kwargs):
            Path(path).write_bytes(b'new video')
    monkeypatch.setattr(assembler, '_build_video', lambda *_: (Base(), [], [], None))
    with pytest.raises(RuntimeError, match='(?i)caption'):
        assembler.render('p', 'social_60s')
    assert {name: (output / name).read_bytes() for name in old} == old
    assert assembler.verify_render_manifest(output, 'social_60s')


def test_render_lock_is_exclusive(tmp_path):
    with assembler._render_lock(tmp_path):
        with pytest.raises(RuntimeError, match='already in progress'):
            with assembler._render_lock(tmp_path):
                pass


def test_missing_ffprobe_gives_installation_guidance(tmp_path, monkeypatch):
    monkeypatch.setattr(assembler.shutil, 'which', lambda _: None)
    with pytest.raises(RuntimeError, match=r'(?i)install.*ffprobe.*PATH'):
        assembler._probe_output(tmp_path / 'video.mp4')


def test_malformed_ffprobe_streams_fail_cleanly(tmp_path, monkeypatch):
    import subprocess
    monkeypatch.setattr(assembler.shutil, 'which', lambda _: 'ffprobe')
    monkeypatch.setattr(assembler.subprocess, 'run', lambda *a, **kw: subprocess.CompletedProcess(a, 0, '{"streams":[null],"format":{"duration":"1"}}', ''))
    with pytest.raises(RuntimeError, match='Invalid encoded video'):
        assembler._probe_output(tmp_path / 'broken.mp4')


def test_real_ffprobe_checks_streams(tmp_path):
    import shutil
    import subprocess
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg or not shutil.which('ffprobe'):
        pytest.skip('ffmpeg and ffprobe are required')
    video = tmp_path / 'valid.mp4'
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'color=c=black:s=64x64:r=10:d=1', '-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=mono', '-t', '1', '-c:v', 'libx264', '-c:a', 'aac', '-y', str(video)], check=True)
    assert 0.9 <= assembler._probe_output(video) <= 1.2
    silent = tmp_path / 'silent.mp4'
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'color=c=black:s=64x64:r=10:d=1', '-c:v', 'libx264', '-y', str(silent)], check=True)
    with pytest.raises(RuntimeError, match='missing audio/video'):
        assembler._probe_output(silent)

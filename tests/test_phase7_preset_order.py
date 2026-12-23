"""Regression: each render order keeps all three preset/caption associations."""
import json
from pathlib import Path
import pytest
from core import assembler

@pytest.mark.parametrize('order', [
    ('social_60s', 'website_3min', 'full_walkthrough'),
    ('full_walkthrough', 'website_3min', 'social_60s'),
])
def test_three_preset_orders_keep_their_own_captions(tmp_path, monkeypatch, order):
    (tmp_path / 'script.json').write_text(json.dumps({'status': 'approved', 'audience': 'buyers'}))
    monkeypatch.setattr(assembler.storage, 'project_path', lambda _: tmp_path)
    class MockClip:
        def __init__(self, preset): self.preset = preset
        def write_videofile(self, path, **kwargs): Path(path).write_bytes(self.preset.encode())
    def build(_, preset):
        return MockClip(preset), [{'start': 0, 'end': 1, 'text': preset}], [], None
    monkeypatch.setattr(assembler, '_build_video', build)
    monkeypatch.setattr(assembler, '_probe_output', lambda _: 1.0)
    for preset in order:
        assembler.render('qa', preset)
    output = tmp_path / 'output'
    for preset in order:
        assert assembler.verify_render_manifest(output, preset)
        assert preset in (output / f'captions_{preset}.srt').read_text()
    assert order[-1] in (output / 'captions.srt').read_text()

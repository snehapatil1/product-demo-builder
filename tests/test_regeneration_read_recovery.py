"""Readers must recover interrupted regeneration before seeing project files."""
import json
import config
from core import storage
from core import regeneration_transaction as txmod


def test_read_recovers_interrupted_publication(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    project = tmp_path / 'demo'
    project.mkdir()
    tx = tmp_path / ('.regeneration-' + 'e' * 32)
    backup = tx / 'backup'; candidate = tx / 'candidate'
    backup.mkdir(parents=True); candidate.mkdir()
    (backup / 'script.json').write_text(json.dumps({'status': 'approved'}))
    (project / 'script.json').write_text(json.dumps({'status': 'draft'}))
    old = {name: None for name in txmod.NAMES}
    new = dict(old)
    old['script.json'] = txmod.digest(backup / 'script.json')
    new['script.json'] = txmod.digest(project / 'script.json')
    (project / txmod.JOURNAL).write_text(json.dumps({'transaction': tx.name, 'old': old, 'new': new}))
    assert storage.read_script('demo') == {'status': 'approved'}
    assert not (project / txmod.JOURNAL).exists()

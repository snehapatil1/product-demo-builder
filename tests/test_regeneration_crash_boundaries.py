"""Process-death recovery boundaries for regeneration publication."""
import os
import subprocess
import sys

import pytest
from core import regeneration_transaction as txmod


@pytest.mark.parametrize('boundary', range(1, 11))
def test_process_death_recovers_every_publication_rename(tmp_path, boundary):
    project = tmp_path / 'demo'
    project.mkdir()
    tx = tmp_path / ('.regeneration-' + 'd' * 32)
    candidate = tx / 'candidate'
    candidate.mkdir(parents=True)
    for name in txmod.NAMES:
        live, new = project / name, candidate / name
        if name in ('recording', 'screens'):
            live.mkdir(); new.mkdir()
            (live / 'artifact').write_text('old-' + name)
            (new / 'artifact').write_text('new-' + name)
        else:
            live.write_text('old-' + name)
            new.write_text('new-' + name)
    before = {n: txmod.digest(project / n) for n in txmod.NAMES}
    code = '''
import os, sys
from pathlib import Path
from core import regeneration_transaction as t
root, number = Path(sys.argv[1]), int(sys.argv[2])
project = root / 'demo'; tx = root / ('.regeneration-' + 'd' * 32)
old = {n:t.digest(project/n) for n in t.NAMES}
new = {n:t.digest(tx/'candidate'/n) for n in t.NAMES}
original = t.os.rename; counter = [0]
def kill_after(src, dst):
    original(src, dst); counter[0] += 1
    if counter[0] == number: os._exit(64)
t.os.rename = kill_after
t.publish(project, root, tx, old, new)
'''
    process = subprocess.run([sys.executable, '-c', code, str(tmp_path), str(boundary)],
                             capture_output=True, text=True, timeout=25)
    assert process.returncode == 64, (process.returncode, process.stderr)
    assert (project / txmod.JOURNAL).exists()
    txmod.recover(project, tmp_path)
    assert {n: txmod.digest(project / n) for n in txmod.NAMES} == before
    assert not (project / txmod.JOURNAL).exists()

"""Tests for the isolated project-lock primitive; not yet wired to writers."""
import subprocess
import sys
import threading
import time

import config
import pytest
from core.project_lock import project_lock


def test_reentrancy_and_different_project(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    results = []
    def contender():
        try:
            with project_lock('demo'):
                results.append('entered')
        except RuntimeError:
            results.append('busy')
    with project_lock('demo'):
        with project_lock('demo'):
            t = threading.Thread(target=contender)
            t.start()
            t.join()
        with project_lock('other'):
            pass
    assert results == ['busy']


def test_process_crash_releases_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    code = "import config,sys; config.DATA_DIR=sys.argv[1]; from core.project_lock import project_lock;\nwith project_lock('demo'):\n print('ready',flush=True); sys.stdin.read()"
    p = subprocess.Popen([sys.executable, '-u', '-c', code, str(tmp_path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == 'ready'
        with pytest.raises(RuntimeError):
            with project_lock('demo'):
                pass
        with project_lock('other'):
            pass
        p.kill()
        p.wait()
        deadline = time.monotonic() + 3
        while True:
            try:
                with project_lock('demo'):
                    break
            except RuntimeError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.05)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        p.stdin.close()
        p.stdout.close()


def test_invalid_project_ids_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    for value in ('../escape', '', 'a/b', 'x\n'):
        with pytest.raises(ValueError):
            with project_lock(value):
                pass

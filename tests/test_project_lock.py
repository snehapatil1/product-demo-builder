import subprocess
import sys
import threading
import time

import pytest
import config
from core.project_lock import project_lock
from core import storage


def test_storage_writer_respects_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    storage.write_project('demo', {'value': 'original'})
    results = []
    def contender():
        try:
            storage.write_project('demo', {'value': 'changed'})
        except RuntimeError:
            results.append('busy')
    with project_lock('demo'):
        t = threading.Thread(target=contender)
        t.start(); t.join()
    assert results == ['busy']
    assert storage.read_project('demo') == {'value': 'original'}


def test_reentrant_and_thread_exclusion(tmp_path, monkeypatch):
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
            t.start(); t.join()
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
        p.kill(); p.wait()
        deadline = time.monotonic() + 3
        while True:
            try:
                with project_lock('demo'):
                    break
            except RuntimeError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)
    finally:
        if p.poll() is None:
            p.kill(); p.wait()
        p.stdin.close(); p.stdout.close()


def test_blocking_lock_has_bounded_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    result = []
    def attempt():
        try:
            with project_lock('demo', blocking=True, timeout=.1):
                result.append('entered')
        except RuntimeError:
            result.append('busy')
    with project_lock('demo'):
        t = threading.Thread(target=attempt)
        t.start(); t.join(2)
        assert not t.is_alive()
    assert result == ['busy']


def test_invalid_ids_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    for name in ('../escape', '', 'a/b', 'x\n'):
        with pytest.raises(ValueError):
            with project_lock(name):
                pass

"""Start an isolated Review test server; all external operations are mocked."""
import os
import socket
import sys
import time
from pathlib import Path

root = Path(sys.argv[1])
port = sys.argv[2]
repo = Path(__file__).resolve().parents[1]
os.environ['DATA_DIR'] = str(root / 'projects')
sys.path.insert(0, str(repo))

# Defense in depth: the QA server cannot initiate external network connections.
_original_connect = socket.socket.connect

def _local_connect(sock, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1', 'localhost'):
        raise OSError('External network blocked in Review QA')
    return _original_connect(sock, address)

socket.socket.connect = _local_connect
from core import storage, capture, script_engine, rag, assembler

pid = 'qa-review'
storage.create_project(pid)
storage.write_project(pid, {'demo_name': 'Review QA fixture', 'app_url': 'http://127.0.0.1:9/'})
storage.write_brief(pid, {'audience': 'executive', 'preset': 'website_3min'})
storage.write_steps(pid, [{'step_id': 1, 'instruction': 'Open synthetic dashboard'},
                          {'step_id': 2, 'instruction': 'View synthetic report'}])
storage.write_script(pid, {'status': 'draft', 'audience': 'executive', 'preset': 'website_3min',
    'segments': [{'segment_id': i, 'step_id': i, 'narration': f'Synthetic narration {i}',
                  'sources': ['qa.md'], 'supported': True, 'approved': False,
                  'support_reason': 'Synthetic fixture', 'start_s': 0, 'end_s': 1} for i in (1, 2)]})
other = 'qa-other'
storage.create_project(other)
storage.write_project(other, {'demo_name': 'Second QA project'})
storage.write_steps(other, [{'step_id': 1, 'instruction': 'Second project step'}])
storage.write_script(other, {'status': 'draft', 'audience': 'executive', 'segments': [
    {'segment_id': 1, 'step_id': 1, 'narration': 'Second project narration', 'supported': True, 'approved': False}]})

def fake_capture(project_id, replay=False):
    time.sleep(0.5)
    return {'steps_ok': 2, 'steps_failed': 0}

def fake_write(project_id, audience=None):
    script = storage.read_script(project_id)
    script['audience'] = audience or 'executive'
    storage.write_script(project_id, script)
    return script

def fake_rewrite(project_id, segment_id, request=None):
    return None

capture.run_capture = fake_capture
script_engine.write_script = fake_write
script_engine.rewrite_segment = fake_rewrite
script_engine.check_accuracy = lambda project_id: []
rag.ensure_index = lambda project_id: False
assembler.render = lambda project_id: 'Synthetic render (not saved)'

from streamlit.web import cli
sys.argv = ['streamlit', 'run', str(repo / 'app.py'), '--server.address=127.0.0.1',
            '--server.port=' + port, '--server.headless=true', '--server.fileWatcherType=none',
            '--browser.gatherUsageStats=false']
cli.main()

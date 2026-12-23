"""Subprocess entry point for replay in an explicitly isolated DATA_DIR.

The caller owns staging, validation, and publication; this worker is not a
sandbox for browser actions or third-party services.
"""
import contextlib
import json
import sys


def main(project_id):
    from core import capture, script_engine, rag
    with contextlib.redirect_stdout(sys.stderr):
        rag._open_index(project_id)
        summary = capture.run_capture(project_id, replay=True)
        if (not isinstance(summary, dict) or type(summary.get('steps_ok')) is not int
                or summary['steps_ok'] < 1 or type(summary.get('steps_failed')) is not int
                or summary['steps_failed'] != 0):
            raise ValueError('Replay incomplete; script generation was not started')
        draft = script_engine.write_script(project_id)
    print(json.dumps({'summary': summary, 'draft': draft}))


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Expected one project ID')
    main(sys.argv[1])

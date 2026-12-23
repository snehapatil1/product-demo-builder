"""Conservative, process-crash recoverable regeneration publication.

All callers must hold the project writer lock. Unrecognized state is retained for
manual recovery; this is not a defense against uncooperative concurrent writers.
"""
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

NAMES = ('recording', 'screens', 'steps.json', 'action_log.json', 'script.json')
JOURNAL = '.regeneration-journal'


def digest(path):
    if path.is_symlink():
        raise ValueError(f'Symbolic link not allowed: {path}')
    if not path.exists():
        return None
    h = hashlib.sha256()
    def visit(p, rel):
        if p.is_symlink():
            raise ValueError(f'Symbolic link not allowed: {p}')
        if p.is_dir():
            h.update(b'D' + rel.encode('utf-8') + b'\0')
            for child in sorted(p.iterdir(), key=lambda x: x.name):
                visit(child, rel + '/' + child.name)
        elif p.is_file():
            h.update(b'F' + rel.encode('utf-8') + b'\0')
            with p.open('rb') as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b''):
                    h.update(chunk)
        else:
            raise ValueError(f'Unsupported artifact: {p}')
    visit(path, '')
    return h.hexdigest()


def _remove(path):
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def recover(project, root):
    journal = project / JOURNAL
    if not journal.exists() and not journal.is_symlink():
        return
    try:
        if journal.is_symlink() or not journal.is_file():
            raise ValueError('unsafe journal')
        rec = json.loads(journal.read_text(encoding='utf-8'))
        token = rec['transaction']
        if not isinstance(token, str) or not re.fullmatch(r'\.regeneration-[0-9a-f]{32}', token):
            raise ValueError('invalid transaction name')
        tx = root / token
        if tx.is_symlink() or not tx.is_dir() or (tx / 'backup').is_symlink() or not (tx / 'backup').is_dir() or (tx / 'candidate').is_symlink() or not (tx / 'candidate').is_dir():
            raise ValueError('transaction directories missing or unsafe')
        old, new = rec['old'], rec['new']
        if set(old) != set(NAMES) or set(new) != set(NAMES):
            raise ValueError('invalid artifact list')
        for name in NAMES:
            for value in (old[name], new[name]):
                if value is not None and (not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{64}', value)):
                    raise ValueError('invalid digest')
            live, backup, candidate = (digest(p / name) for p in (project, tx / 'backup', tx / 'candidate'))
            if backup not in (None, old[name]) or candidate not in (None, new[name]):
                raise ValueError(f'changed transaction artifact: {name}')
            if live not in (None, old[name], new[name]):
                raise ValueError(f'live artifact edited: {name}')
            if old[name] is not None and live != old[name] and backup != old[name]:
                raise ValueError(f'original artifact missing: {name}')
            if live is None and backup is None and old[name] is not None:
                raise ValueError(f'original artifact missing: {name}')
        # Prevalidation above ensures no changes are made for an ambiguous record.
        for name in NAMES:
            live, backup = project / name, tx / 'backup' / name
            if digest(live) == old[name]:
                continue
            if digest(live) is not None:
                _remove(live)
            if old[name] is not None:
                os.rename(backup, live)
        if any(digest(project / n) != old[n] for n in NAMES):
            raise ValueError('rollback verification failed')
        journal.unlink()
        # The transaction directory may contain unrecognized user data. Leave it
        # intact rather than risking deletion of anything not journaled.
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        raise ValueError(f'Regeneration recovery required; preserve journal and backup: {exc}') from exc


def publish(project, root, tx, old, new):
    backup, candidate = tx / 'backup', tx / 'candidate'
    backup.mkdir()
    record = {'transaction': tx.name, 'old': old, 'new': new}
    journal = project / JOURNAL
    # Publish only a fully written journal, without replacing an existing one.
    fd, temp_name = tempfile.mkstemp(prefix='.regeneration-journal-', dir=project)
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(record, f, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.link(temp, journal)
    finally:
        temp.unlink(missing_ok=True)
    try:
        for name in NAMES:
            live = project / name
            if digest(live) != old[name] or digest(candidate / name) != new[name]:
                raise ValueError(f'Artifact changed before publication: {name}')
            if old[name] is not None:
                os.rename(live, backup / name)
            if new[name] is not None:
                os.rename(candidate / name, live)
        if any(digest(project / n) != new[n] for n in NAMES):
            raise ValueError('Published artifact verification failed')
        journal.unlink()
    except BaseException:
        recover(project, root)
        raise

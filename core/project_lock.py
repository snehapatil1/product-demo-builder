"""Process-released, per-project writer locks. Lock files must never be deleted."""
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
import os
import errno
import re
import threading
import time

import config

class ProjectBusyError(RuntimeError):
    """Another operation currently owns this project lock."""


_guard = threading.Lock()
_locks = {}
_local = threading.local()


@contextmanager
def project_lock(project_id, blocking=False, timeout=30.0):
    if not isinstance(project_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', project_id):
        raise ValueError(f'Invalid project_id: {project_id!r}')
    root = Path(config.DATA_DIR).resolve()
    path = root / '.project-locks' / (project_id + '.lock')
    key = os.path.normcase(str(path))
    with _guard:
        mutex = _locks.setdefault(key, threading.RLock())
    if timeout < 0:
        raise ValueError('Lock timeout must not be negative')
    deadline = time.monotonic() + timeout
    acquired = mutex.acquire(timeout=timeout) if blocking else mutex.acquire(blocking=False)
    if not acquired:
        raise ProjectBusyError(f"Project {project_id!r} is busy; wait for its current operation to finish and retry.")
    held = getattr(_local, 'held', None)
    if held is None:
        held = _local.held = {}
    try:
        if key in held:
            held[key] += 1
            try:
                yield
            finally:
                held[key] -= 1
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a+b') as lock:
            if os.name == 'nt':
                import msvcrt
                while True:
                    try:
                        lock.seek(0)
                        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError as err:
                        if err.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                            raise
                        if not blocking or time.monotonic() >= deadline:
                            raise ProjectBusyError(f"Project {project_id!r} is busy; wait for its current operation to finish and retry.") from err
                        time.sleep(0.05)
            else:
                import fcntl
                while True:
                    try:
                        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError as err:
                        if not blocking or time.monotonic() >= deadline:
                            raise ProjectBusyError(f"Project {project_id!r} is busy; wait for its current operation to finish and retry.") from err
                        time.sleep(0.05)
            held[key] = 1
            try:
                # A previous process may have died mid-publication. Recover
                # under the same project lock before any cooperating access.
                project = root / project_id
                journal = project / '.regeneration-journal'
                if journal.exists() or journal.is_symlink():
                    from core.regeneration_transaction import recover
                    recover(project, root)
                yield
            finally:
                del held[key]
                if os.name == 'nt':
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    finally:
        mutex.release()


def locked_project(function):
    """Wrap a function whose first argument is its project ID."""
    @wraps(function)
    def wrapper(project_id, *args, **kwargs):
        with project_lock(project_id):
            return function(project_id, *args, **kwargs)
    return wrapper

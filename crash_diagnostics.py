"""Phone-friendly startup and crash logging for Chess Review Lab."""
from __future__ import annotations
import os
import sys
import threading
import traceback
from datetime import datetime

LOG_NAME = "ChessReviewLab-diagnostics.txt"
LOG_PATH = None
_LOCK = threading.RLock()

def _candidate_paths():
    paths = []
    external = os.environ.get("EXTERNAL_STORAGE")
    if external:
        paths.append(os.path.join(external, "Download", LOG_NAME))
    paths.append(os.path.join("/storage/emulated/0", "Download", LOG_NAME))
    private = os.environ.get("ANDROID_PRIVATE")
    if private:
        paths.extend([os.path.join(private, "files", LOG_NAME),
                      os.path.join(private, LOG_NAME)])
    paths.append(os.path.join(os.path.expanduser("~"), LOG_NAME))
    return list(dict.fromkeys(paths))

def _write(message):
    global LOG_PATH
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    payload = f"[{stamp}] {message}\n"
    with _LOCK:
        candidates = ([LOG_PATH] if LOG_PATH else []) + _candidate_paths()
        for path in candidates:
            if not path:
                continue
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "a", encoding="utf-8") as stream:
                    stream.write(payload)
                    stream.flush()
                LOG_PATH = path
                return path
            except Exception:
                continue
    return None

def mark(stage):
    _write("STARTUP: " + str(stage))

def log_exception(context, exc_info=None):
    if exc_info is None:
        exc_info = sys.exc_info()
    details = "".join(traceback.format_exception(*exc_info))
    _write(context + "\n" + details)

def _exception_hook(exc_type, exc_value, exc_tb):
    log_exception("UNHANDLED PYTHON EXCEPTION", (exc_type, exc_value, exc_tb))
    try:
        sys.__excepthook__(exc_type, exc_value, exc_tb)
    except Exception:
        pass

def _thread_exception_hook(args):
    log_exception("UNHANDLED THREAD EXCEPTION",
                  (args.exc_type, args.exc_value, args.exc_traceback))

def install():
    sys.excepthook = _exception_hook
    if hasattr(threading, "excepthook"):
        threading.excepthook = _thread_exception_hook
    _write("===== Chess Review Lab diagnostic session started =====")
    mark("Diagnostic logger installed")

def read_report():
    """Return the saved report and its location, or a helpful message."""
    candidates = ([LOG_PATH] if LOG_PATH else []) + _candidate_paths()
    for path in dict.fromkeys(p for p in candidates if p):
        try:
            with open(path, "r", encoding="utf-8") as stream:
                return stream.read(), path
        except (OSError, UnicodeError):
            continue
    return "No diagnostic log could be read. The app may not have been able to write to storage.", None

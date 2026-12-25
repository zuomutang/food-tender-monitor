import threading
import time
from datetime import datetime

import db

_collection_lock = threading.Lock()
_stop_event = threading.Event()
_thread = None
_last_run_date = None


def is_running():
    return _collection_lock.locked()


def run_collection(progress=None):
    if not _collection_lock.acquire(blocking=False):
        return {"message": "已有采集任务正在运行，请稍后查看结果。"}
    try:
        from collector import collect_once
        return collect_once(progress=progress)
    except Exception as exc:
        db.add_log("ERROR", f"采集任务异常：{exc}")
        return {"message": f"采集失败：{exc}"}
    finally:
        _collection_lock.release()


def _loop():
    global _last_run_date
    # 启动后自动采集一次，确保后台不是空壳。
    time.sleep(2)
    if db.get_settings().get("auto_collect_enabled") == "1":
        _last_run_date = datetime.now().strftime("%Y-%m-%d %H:%M")
        run_collection()
    while not _stop_event.wait(20):
        settings = db.get_settings()
        if settings.get("auto_collect_enabled") != "1":
            continue
        now = datetime.now()
        current = now.strftime("%Y-%m-%d %H:%M")
        times = [t.strip() for t in settings.get("collect_times", "08:30,17:00").split(",") if t.strip()]
        if current[-5:] in times and _last_run_date != current:
            _last_run_date = current
            run_collection()


def start_scheduler():
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop_event.clear()
    _thread = threading.Thread(target=_loop, name="tender-scheduler", daemon=True)
    _thread.start()


def stop_scheduler():
    _stop_event.set()

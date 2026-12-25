import json
import sqlite3
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "data" / "tender.db"


def get_conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    conn = get_conn()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS mail_queue(id INTEGER PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS project_map(code TEXT PRIMARY KEY,ann INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS announcements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        canonical_key TEXT NOT NULL UNIQUE,
        source TEXT NOT NULL,
        source_name TEXT NOT NULL,
        external_id TEXT NOT NULL,
        title TEXT NOT NULL,
        url TEXT NOT NULL,
        region TEXT DEFAULT '待识别',
        category TEXT DEFAULT '其他',
        buyer TEXT DEFAULT '',
        publish_date TEXT DEFAULT '',
        deadline TEXT DEFAULT '',
        budget TEXT DEFAULT '',
        summary TEXT DEFAULT '',
        matched_keywords TEXT DEFAULT '[]',
        source_urls TEXT DEFAULT '[]',
        is_food INTEGER DEFAULT 1,
        status TEXT DEFAULT '待查看',
        notified INTEGER DEFAULT 0,
        first_seen_at TEXT NOT NULL,
        last_seen_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_ann_publish ON announcements(publish_date DESC);
    CREATE INDEX IF NOT EXISTS idx_ann_status ON announcements(status);
    CREATE INDEX IF NOT EXISTS idx_ann_notified ON announcements(notified);

    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS collection_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        started_at TEXT NOT NULL,
        finished_at TEXT DEFAULT '',
        status TEXT DEFAULT '运行中',
        fetched INTEGER DEFAULT 0,
        inserted INTEGER DEFAULT 0,
        updated INTEGER DEFAULT 0,
        food_matches INTEGER DEFAULT 0,
        notified INTEGER DEFAULT 0,
        message TEXT DEFAULT ''
    );

    CREATE TABLE IF NOT EXISTS logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        level TEXT DEFAULT 'INFO',
        message TEXT NOT NULL
    );
    """)
    # 服务被强制关闭时，将未完成的采集标记为中断，避免后台永久显示“运行中”。
    conn.execute("UPDATE collection_runs SET status='已中断',finished_at=?,message='服务在上次采集完成前停止，请重新采集。' WHERE status='运行中'", (datetime.now().isoformat(timespec="seconds"),))
    if not conn.execute("SELECT 1 FROM settings WHERE key='dates_v4'").fetchone():
        import analyst
        conn.execute("ALTER TABLE announcements ADD COLUMN legacy_deadline TEXT DEFAULT ''") if "legacy_deadline" not in [r[1] for r in conn.execute("PRAGMA table_info(announcements)")] else None
        for row in conn.execute("SELECT id,summary,category FROM announcements").fetchall():
            d=analyst.unique(analyst.moments(row["summary"] or "")["bid"]) if row["category"] not in analyst.CLOSED else ""
            conn.execute("UPDATE announcements SET legacy_deadline=deadline,deadline=? WHERE id=?",(d,row["id"]))
    defaults = {
        "dates_v4":"1",
        "wecom_webhook": "",
        "notify_enabled": "0",
        "auto_collect_enabled": "1",
        "collect_times": "08:30,17:00",
        "keywords": json.dumps([
            "校园餐", "供餐", "配餐", "学生餐", "营养改善计划", "食材", "食堂", "餐厅服务", "餐饮", "食品", "粮油", "大米", "面粉",
            "食用油", "蔬菜", "水果", "猪肉", "牛肉", "羊肉", "鸡肉", "鸭肉",
            "鸡蛋", "鸭蛋", "水产品", "鱼类", "海鲜", "调味品", "干货", "副食",
            "乳制品", "牛奶", "酸奶", "豆制品", "豆腐", "冻品", "营养餐", "团餐",
            "农产品", "农副产品", "食堂原材料", "食材配送"
        ], ensure_ascii=False),
        "exclude_keywords": json.dumps([
            "工程施工", "道路工程", "桥梁", "监理", "设计", "测绘", "保洁", "物业",
            "电梯", "车辆", "汽车", "软件", "信息化", "监控", "消防", "药品",
            "医疗器械", "印刷", "办公用品", "课桌", "图书", "肥料", "农药", "饲料",
            "装修", "广告", "垃圾", "污水处理", "管网", "路灯", "食品加工项目", "餐饮油烟"
        ], ensure_ascii=False),
    }
    now = datetime.now().isoformat(timespec="seconds")
    for key, value in defaults.items():
        conn.execute("INSERT OR IGNORE INTO settings(key,value,updated_at) VALUES(?,?,?)", (key, value, now))
    conn.commit()
    conn.close()


def get_settings():
    conn = get_conn()
    rows = conn.execute("SELECT key,value FROM settings").fetchall()
    conn.close()
    return {r["key"]: r["value"] for r in rows}


def save_settings(values):
    conn = get_conn()
    now = datetime.now().isoformat(timespec="seconds")
    for key, value in values.items():
        conn.execute(
            "INSERT INTO settings(key,value,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
            (key, str(value), now),
        )
    conn.commit()
    conn.close()


def add_log(level, message):
    conn = get_conn()
    conn.execute("INSERT INTO logs(created_at,level,message) VALUES(?,?,?)", (
        datetime.now().isoformat(timespec="seconds"), level, message[:4000]
    ))
    conn.commit()
    conn.close()


def start_run():
    conn = get_conn()
    cur = conn.execute("INSERT INTO collection_runs(started_at,status) VALUES(?,?)", (
        datetime.now().isoformat(timespec="seconds"), "运行中"
    ))
    conn.commit()
    run_id = cur.lastrowid
    conn.close()
    return run_id


def finish_run(run_id, status, fetched=0, inserted=0, updated=0, food_matches=0, notified=0, message=""):
    conn = get_conn()
    conn.execute(
        "UPDATE collection_runs SET finished_at=?,status=?,fetched=?,inserted=?,updated=?,food_matches=?,notified=?,message=? WHERE id=?",
        (datetime.now().isoformat(timespec="seconds"), status, fetched, inserted, updated, food_matches, notified, message, run_id)
    )
    conn.commit()
    conn.close()


def get_runs(limit=10):
    conn = get_conn()
    rows = conn.execute("SELECT * FROM collection_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_logs(limit=30):
    conn = get_conn()
    rows = conn.execute("SELECT * FROM logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

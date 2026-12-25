import csv
import io
import json
import os
import secrets
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path

from flask import Flask, Response, flash, g, jsonify, redirect, render_template, request, session, url_for

import db
import scheduler
import desk,analyst

BASE_DIR = Path(__file__).resolve().parent
LOCAL_DIR = BASE_DIR / ".local"
LOCAL_DIR.mkdir(exist_ok=True)
PASSWORD_FILE = LOCAL_DIR / "admin_password"


def get_admin_password():
    env_password = os.environ.get("TENDER_ADMIN_PASSWORD")
    if env_password:
        return env_password
    if PASSWORD_FILE.exists():
        return PASSWORD_FILE.read_text(encoding="utf-8").strip()
    password = secrets.token_urlsafe(9)
    PASSWORD_FILE.write_text(password, encoding="utf-8")
    print("\n" + "=" * 56)
    print("食材招标后台初始管理员密码：", password)
    print("登录后可在系统设置中修改。请勿把密码发到群里。")
    print("=" * 56 + "\n", flush=True)
    return password


def create_app():
    db.init_db()
    app = Flask(__name__)
    app.secret_key = os.environ.get("TENDER_SECRET_KEY") or secrets.token_hex(24)
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
    get_admin_password()

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get("logged_in"):
                if request.path.startswith("/api/"):
                    return jsonify({"error": "请先登录"}), 401
                return redirect(url_for("login", next=request.path))
            return view(*args, **kwargs)
        return wrapped

    @app.before_request
    def load_settings():
        g.settings = db.get_settings()

    @app.context_processor
    def inject_settings():
        return {"app_settings": g.settings}

    @app.route("/health")
    def health():
        return jsonify({"status": "ok", "time": datetime.now().isoformat(timespec="seconds")})

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            password = request.form.get("password", "")
            if secrets.compare_digest(password, get_admin_password()):
                session["logged_in"] = True
                return redirect(request.args.get("next") or url_for("index"))
            flash("密码不正确，请重新输入。", "error")
        return render_template("login.html")

    @app.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.route("/")
    @login_required
    def index():
        return render_template("index.html")

    @app.route("/settings")
    @login_required
    def settings_page():
        return render_template("settings.html")

    @app.route("/api/stats")
    @login_required
    def api_stats():
        conn = db.get_conn()
        today = datetime.now().strftime("%Y-%m-%d")
        row = conn.execute("""
            SELECT COUNT(*) total,
                   SUM(CASE WHEN substr(publish_date,1,10)=? THEN 1 ELSE 0 END) today,
                   SUM(CASE WHEN notified=0 THEN 1 ELSE 0 END) unnotified,
                   SUM(CASE WHEN status='已报名' THEN 1 ELSE 0 END) applied,
                   SUM(CASE WHEN status='已跟进' THEN 1 ELSE 0 END) following
            FROM announcements WHERE is_food=1
        """, (today,)).fetchone()
        runs = conn.execute("SELECT * FROM collection_runs ORDER BY id DESC LIMIT 8").fetchall()
        logs = conn.execute("SELECT * FROM logs ORDER BY id DESC LIMIT 20").fetchall()
        conn.close()
        return jsonify({
            "total": row["total"] or 0,
            "today": row["today"] or 0,
            "unnotified": row["unnotified"] or 0,
            "applied": row["applied"] or 0,
            "following": row["following"] or 0,
            "collecting": scheduler.is_running(),
            "runs": [dict(r) for r in runs],
            "logs": [dict(r) for r in logs],
        })

    @app.route("/api/items")
    @login_required
    def api_items():
        q = request.args.get("q", "").strip()
        region = request.args.get("region", "").strip()
        category = request.args.get("category", "").strip()
        status = request.args.get("status", "").strip()
        page = max(1, int(request.args.get("page", 1)))
        page_size = min(100, max(5, int(request.args.get("page_size", 20))))
        where = ["is_food=1"]
        params = []
        if q:
            where.append("(title LIKE ? OR buyer LIKE ? OR summary LIKE ?)")
            params.extend([f"%{q}%"] * 3)
        if region:
            where.append("region=?")
            params.append(region)
        unit=request.args.get("unit","")
        if unit:
            where.append("unit_group(title,buyer)=?")
            params.append(unit)
        if category=="campus":
            words="学校 小学 初中 高中 中学 学院 大学 幼儿园 教育 校园 学生 营养餐 职专".split()
            where.append("("+" OR ".join(["(title LIKE ? OR buyer LIKE ?)"]*len(words))+")")
            for word in words:
                params.extend(["%"+word+"%"]*2)
        elif category:
            where.append("category=?")
            params.append(category)
        if status:
            where.append("status=?")
            params.append(status)
        where_sql = " AND ".join(where)
        conn = db.get_conn()
        conn.create_function("unit_group",2,analyst.sector)
        total = conn.execute(f"SELECT COUNT(*) FROM announcements WHERE {where_sql}", params).fetchone()[0]
        prefs=desk.profile()
        conn.create_function("priority",4,lambda t,r,c,d:analyst.rank(t,r,c,d,prefs)[0])
        order="priority(title,region,category,deadline) DESC," if request.args.get("sort")=="rank" else ""
        rows = conn.execute(
            f"SELECT * FROM announcements WHERE {where_sql} ORDER BY {order}publish_date DESC,id DESC LIMIT ? OFFSET ?",
            params + [page_size, (page - 1) * page_size],
        ).fetchall()
        conn.close()
        items=[]
        for row in rows:
            r=dict(row)
            r["unit"]=analyst.sector(r["title"],r["buyer"])
            r["rank"],r["reason"]=analyst.rank(r["title"],r["region"],r["category"],r["deadline"],prefs)
            dates=analyst.moments(r["summary"])
            r["file_date"]=analyst.unique(dates["file"])
            r["open_date"]=analyst.unique(dates["open"])
            r["summary"]=r["summary"][:300]
            items.append(r)
        return jsonify({"items": items, "total": total, "page": page, "page_size": page_size})

    @app.route("/api/items/<int:item_id>", methods=["PATCH"])
    @login_required
    def update_item(item_id):
        data = request.get_json(silent=True) or {}
        allowed = {"待查看", "待跟进", "已跟进", "已报名", "已投标", "已放弃"}
        status = data.get("status")
        if status not in allowed:
            return jsonify({"error": "无效的状态"}), 400
        conn = db.get_conn()
        conn.execute("UPDATE announcements SET status=? WHERE id=?", (status, item_id))
        conn.commit()
        conn.close()
        return jsonify({"ok": True})

    @app.route("/api/items/<int:item_id>/notify", methods=["POST"])
    @login_required
    def notify_item(item_id):
        from notifier import send_wecom
        webhook = g.settings.get("wecom_webhook", "")
        if not webhook:
            return jsonify({"error": "请先在系统设置中配置企业微信群机器人地址"}), 400
        conn = db.get_conn()
        row = conn.execute("SELECT * FROM announcements WHERE id=?", (item_id,)).fetchone()
        conn.close()
        if not row:
            return jsonify({"error": "信息不存在"}), 404
        if send_wecom(dict(row), webhook):
            conn = db.get_conn()
            conn.execute("UPDATE announcements SET notified=1 WHERE id=?", (item_id,))
            conn.commit()
            conn.close()
            db.add_log("INFO", f"手动发送提醒：{row['title']}")
            return jsonify({"ok": True})
        return jsonify({"error": "发送失败，请检查机器人地址和企业微信网络"}), 502

    @app.route("/api/collect", methods=["POST"])
    @login_required
    def api_collect():
        if scheduler.is_running():
            return jsonify({"message": "已有采集任务正在运行，请稍后查看结果。"}), 409
        import threading
        def worker():
            scheduler.run_collection()
        threading.Thread(target=worker, daemon=True).start()
        return jsonify({"ok": True, "message": "采集任务已启动"})

    @app.route("/api/settings", methods=["GET"])
    @login_required
    def api_get_settings():
        safe={k:v for k,v in g.settings.items() if k not in ("EMAIL_PASS","wecom_webhook")}
        safe["has_robot"]=bool(g.settings.get("wecom_webhook"))
        safe["has_smtp"]=bool(g.settings.get("EMAIL_PASS"))
        return jsonify(safe)

    @app.route("/api/settings", methods=["POST"])
    @login_required
    def api_settings():
        data = request.get_json(silent=True) or {}
        values = {}
        for k in ("EMAIL_TO","EMAIL_USER","SMTP_SERVER","SMTP_PORT"):
            if k in data:values[k]=str(data[k]).strip()
        if data.get("EMAIL_PASS"):values["EMAIL_PASS"]=data["EMAIL_PASS"]
        elif any(values.get(k,g.settings.get(k,""))!=g.settings.get(k,"") for k in ("SMTP_SERVER","EMAIL_USER")):
            values["EMAIL_PASS"]=""
        for k in ("mail_enabled","pdf_enabled"):
            if k in data:values[k]="1" if data[k] else "0"
        if str(data.get("lookback")) in ("3","7","14","30"):values["lookback"]=str(data["lookback"])
        if data.get("wecom_webhook"):
            values["wecom_webhook"] = data["wecom_webhook"].strip()
        if "notify_enabled" in data:
            values["notify_enabled"] = "1" if data["notify_enabled"] else "0"
        if "auto_collect_enabled" in data:
            values["auto_collect_enabled"] = "1" if data["auto_collect_enabled"] else "0"
        if "collect_times" in data:
            times = [t.strip() for t in str(data["collect_times"]).split(",") if len(t.strip()) == 5]
            values["collect_times"] = ",".join(times) or "08:30,17:00"
        for key in ("keywords", "exclude_keywords"):
            if key in data:
                items = [str(x).strip() for x in data[key] if str(x).strip()]
                values[key] = json.dumps(items, ensure_ascii=False)
        if "new_password" in data and data["new_password"]:
            if len(data["new_password"]) < 6:
                return jsonify({"error": "新密码至少6位"}), 400
            PASSWORD_FILE.write_text(data["new_password"], encoding="utf-8")
            values["password_updated_at"] = datetime.now().isoformat(timespec="seconds")
        db.save_settings(values)
        db.add_log("INFO", "系统设置已保存")
        return jsonify({"ok": True})

    @app.route("/export.csv")
    @login_required
    def export_csv():
        conn = db.get_conn()
        rows = conn.execute("SELECT * FROM announcements WHERE is_food=1 ORDER BY publish_date DESC,id DESC").fetchall()
        conn.close()
        output = io.StringIO()
        output.write("\ufeff")
        writer = csv.writer(output)
        writer.writerow(["标题", "地区", "类型", "采购人", "发布日期", "截止时间", "预算", "状态", "已提醒", "原文链接"])
        for row in rows:
            writer.writerow([row["title"], row["region"], row["category"], row["buyer"], row["publish_date"], row["deadline"], row["budget"], row["status"], "是" if row["notified"] else "否", row["url"]])
        return Response(output.getvalue(), mimetype="text/csv; charset=utf-8", headers={"Content-Disposition": "attachment; filename=tender_export.csv"})

    desk.mount(app,login_required)
    return app


app = create_app()
if __name__=="__main__":scheduler.start_scheduler()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8080, debug=False, threaded=True)

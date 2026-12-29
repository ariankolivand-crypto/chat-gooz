"""Persistent user/bot message history for the Flask Rubika bot.
Uses PostgreSQL when DATABASE_URL is configured, otherwise SQLite as a safe local fallback.
"""
import os
import sqlite3
import threading
from datetime import datetime, timezone
from flask import jsonify, request

_lock = threading.RLock()
_db_url = os.getenv("DATABASE_URL", "").strip()
_sqlite_path = os.getenv("MESSAGE_LOG_FILE", os.path.join(os.path.dirname(__file__), "data", "messages.sqlite3"))

def _pg_connect():
    import psycopg
    return psycopg.connect(_db_url)

def _init():
    with _lock:
        if _db_url:
            try:
                with _pg_connect() as conn:
                    conn.execute("""
                        CREATE TABLE IF NOT EXISTS bot_messages (
                            id BIGSERIAL PRIMARY KEY,
                            user_id TEXT NOT NULL,
                            user_name TEXT,
                            role TEXT NOT NULL,
                            text TEXT NOT NULL,
                            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                        )
                    """)
                    conn.execute("CREATE INDEX IF NOT EXISTS bot_messages_user_idx ON bot_messages (user_id, id)")
                return
            except Exception as exc:
                print("[messageLog] PostgreSQL init failed; using SQLite fallback:", str(exc))
    os.makedirs(os.path.dirname(_sqlite_path) or ".", exist_ok=True)
    with sqlite3.connect(_sqlite_path) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS bot_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL,
            user_name TEXT, role TEXT NOT NULL, text TEXT NOT NULL,
            created_at TEXT NOT NULL)""")
        conn.execute("CREATE INDEX IF NOT EXISTS bot_messages_user_idx ON bot_messages (user_id, id)")

_init()

def _use_pg():
    return bool(_db_url)

def _add(user_id, user_name, role, text):
    if user_id is None or text is None or str(text) == "":
        return
    values = (str(user_id), str(user_name) if user_name else None, role, str(text)[:20000])
    with _lock:
        if _use_pg():
            try:
                with _pg_connect() as conn:
                    conn.execute("INSERT INTO bot_messages (user_id,user_name,role,text) VALUES (%s,%s,%s,%s)", values)
                return
            except Exception as exc:
                print("[messageLog] PostgreSQL write failed; storing in SQLite fallback:", str(exc))
        os.makedirs(os.path.dirname(_sqlite_path) or ".", exist_ok=True)
        with sqlite3.connect(_sqlite_path) as conn:
            conn.execute("INSERT INTO bot_messages (user_id,user_name,role,text,created_at) VALUES (?,?,?,?,?)",
                         values + (datetime.now(timezone.utc).isoformat(),))

def log_user_message(user_id, user_name, text):
    try:
        _add(user_id, user_name, "user", text)
    except Exception as exc:
        print("[messageLog] user message logging failed:", str(exc))

def log_bot_reply(user_id, user_name, text):
    try:
        _add(user_id, user_name, "bot", text)
    except Exception as exc:
        print("[messageLog] bot reply logging failed:", str(exc))

def update_user_name(user_id, user_name):
    """Apply a verified profile name to all previously stored messages for this user."""
    if not user_id or not user_name:
        return
    values = (str(user_name)[:200], str(user_id))
    with _lock:
        if _use_pg():
            try:
                with _pg_connect() as conn:
                    conn.execute("UPDATE bot_messages SET user_name = %s WHERE user_id = %s", values)
                return
            except Exception as exc:
                print("[messageLog] PostgreSQL name update failed; trying SQLite fallback:", str(exc))
        os.makedirs(os.path.dirname(_sqlite_path) or ".", exist_ok=True)
        with sqlite3.connect(_sqlite_path) as conn:
            conn.execute("UPDATE bot_messages SET user_name = ? WHERE user_id = ?", values)


def _list_users():
    if _use_pg():
        try:
            with _pg_connect() as conn:
                rows = conn.execute("""
                    SELECT user_id, (array_agg(user_name ORDER BY id DESC)
                    FILTER (WHERE user_name IS NOT NULL))[1] AS user_name,
                    COUNT(*) AS count, MAX(created_at) AS last_at
                    FROM bot_messages GROUP BY user_id ORDER BY MAX(id) DESC LIMIT 500
                """).fetchall()
            return [{"userId":r[0],"userName":r[1],"count":r[2],"lastAt":r[3].isoformat() if r[3] else None} for r in rows]
        except Exception as exc:
            print("[messageLog] PostgreSQL list users failed:", str(exc))
    with sqlite3.connect(_sqlite_path) as conn:
        rows = conn.execute("""SELECT user_id, MAX(user_name), COUNT(*), MAX(created_at), MAX(id)
            FROM bot_messages GROUP BY user_id ORDER BY MAX(id) DESC LIMIT 500""").fetchall()
    return [{"userId":r[0],"userName":r[1],"count":r[2],"lastAt":r[3]} for r in rows]

def _list_messages(user_id=None, q=None, limit=200, offset=0):
    limit = min(max(int(limit or 200), 1), 500)
    offset = max(int(offset or 0), 0)
    if _use_pg():
        try:
            where, args = [], []
            if user_id:
                args.append(str(user_id)); where.append(f"user_id = %s")
            if q:
                args.append("%" + str(q).replace("%","\\%").replace("_","\\_") + "%")
                where.append("text ILIKE %s ESCAPE '\\\\'")
            sql = "SELECT id,user_id,user_name,role,text,created_at FROM bot_messages"
            if where: sql += " WHERE " + " AND ".join(where)
            sql += " ORDER BY id DESC LIMIT %s OFFSET %s"
            args.extend([limit, offset])
            with _pg_connect() as conn:
                rows = conn.execute(sql, args).fetchall()
            return [{"id":r[0],"userId":r[1],"userName":r[2],"role":r[3],"text":r[4],"createdAt":r[5].isoformat()} for r in rows]
        except Exception as exc:
            print("[messageLog] PostgreSQL list messages failed:", str(exc))
    sql = "SELECT id,user_id,user_name,role,text,created_at FROM bot_messages"
    clauses, args = [], []
    if user_id: clauses.append("user_id=?"); args.append(str(user_id))
    if q: clauses.append("LOWER(text) LIKE LOWER(?)"); args.append("%"+str(q)+"%")
    if clauses: sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"; args.extend([limit,offset])
    with sqlite3.connect(_sqlite_path) as conn:
        rows = conn.execute(sql,args).fetchall()
    return [{"id":r[0],"userId":r[1],"userName":r[2],"role":r[3],"text":r[4],"createdAt":r[5]} for r in rows]

_PAGE = r'''<!doctype html><html lang="fa" dir="rtl" data-look="glass"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="theme-color" content="#040405"><title>تاریخچه پیام‌های بات</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link href="https://fonts.googleapis.com/css2?family=Vazirmatn:wght@400;600;700;800&display=swap" rel="stylesheet">
<script>try{if(localStorage.getItem("panelLook")==="classic")document.documentElement.setAttribute("data-look","classic")}catch(e){}</script>
<style>
:root{--bg:#040405;--ink:#f5f5f7;--muted:#9097a1;--soft:#cfd2d8;--green:#27d982;--line:rgba(255,255,255,.13);--line-2:rgba(255,255,255,.22);--surface:linear-gradient(150deg,rgba(255,255,255,.17),rgba(255,255,255,.045) 46%,rgba(255,255,255,.1));--surface-soft:linear-gradient(160deg,rgba(255,255,255,.075),rgba(255,255,255,.02));--glass-blur:blur(26px) saturate(170%);--hi:rgba(255,255,255,.4);--shadow:0 30px 80px rgba(0,0,0,.5);--field:rgba(255,255,255,.07);--btn:rgba(255,255,255,.12);--ind:linear-gradient(180deg,rgba(255,255,255,.3),rgba(255,255,255,.1));--ease:cubic-bezier(.2,.8,.2,1)}
html[data-look="classic"]{--line:rgba(255,255,255,.085);--line-2:rgba(255,255,255,.16);--surface:linear-gradient(160deg,rgba(255,255,255,.075),rgba(255,255,255,.02) 45%,rgba(255,255,255,.035));--surface-soft:linear-gradient(160deg,rgba(255,255,255,.075),rgba(255,255,255,.02));--glass-blur:none;--hi:rgba(255,255,255,.07);--shadow:0 24px 70px rgba(0,0,0,.55);--field:rgba(0,0,0,.38);--btn:#25272e;--ind:linear-gradient(180deg,#2b2e36,#1a1c22)}
*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0;min-height:100vh;font-family:Vazirmatn,Tahoma,Arial,sans-serif;color:var(--ink);background:var(--bg);-webkit-font-smoothing:antialiased;overflow-x:hidden}
a{color:inherit}button,input,select{font:inherit}
.bg{position:fixed;inset:0;z-index:-1;overflow:hidden;pointer-events:none}
.bg i{position:absolute;border-radius:50%;opacity:.6;animation:drift 22s ease-in-out infinite alternate}
.bg i:nth-child(1){width:70vmax;height:70vmax;left:-22vmax;top:-26vmax;background:radial-gradient(circle,rgba(39,217,130,.5),transparent 62%)}
.bg i:nth-child(2){width:62vmax;height:62vmax;right:-24vmax;top:-10vmax;background:radial-gradient(circle,rgba(155,108,255,.5),transparent 62%);animation-delay:-6s}
.bg i:nth-child(3){width:66vmax;height:66vmax;left:10vmax;bottom:-34vmax;background:radial-gradient(circle,rgba(111,180,255,.36),transparent 62%);animation-delay:-11s}
.bg i:nth-child(4){width:50vmax;height:50vmax;right:-8vmax;bottom:-18vmax;background:radial-gradient(circle,rgba(255,176,84,.26),transparent 62%);animation-delay:-16s}
@keyframes drift{from{transform:translate3d(0,0,0) scale(1)}to{transform:translate3d(5vmax,4vmax,0) scale(1.1)}}
html[data-look="classic"] .bg{display:none}
.topbar{position:sticky;top:0;z-index:30;display:flex;align-items:center;gap:12px;padding:10px 14px;background:rgba(6,6,8,.5);-webkit-backdrop-filter:var(--glass-blur);backdrop-filter:var(--glass-blur);border-bottom:1px solid var(--line)}
.brand{display:flex;align-items:center;gap:9px;font-weight:800;font-size:15px;white-space:nowrap}
.brand i{width:9px;height:9px;border-radius:50%;background:var(--green);box-shadow:0 0 0 4px rgba(39,217,130,.14),0 0 16px rgba(39,217,130,.85)}
.tabs{position:relative;display:flex;gap:2px;padding:4px;margin:0 auto;max-width:100%;border-radius:999px;background:rgba(255,255,255,.07);border:1px solid var(--line);overflow-x:auto;scrollbar-width:none;-webkit-backdrop-filter:var(--glass-blur);backdrop-filter:var(--glass-blur);box-shadow:inset 0 1px 0 rgba(255,255,255,.1)}
.tabs::-webkit-scrollbar{display:none}
.tabs a{position:relative;z-index:2;flex:0 0 auto;padding:8px 14px;border-radius:999px;text-decoration:none;font-size:13px;color:var(--muted);white-space:nowrap;transition:color .3s var(--ease)}
.tabs a:hover{color:var(--ink)}
.tabs a.active{color:#fff;font-weight:700}
.tabs .ind{position:absolute;z-index:1;top:4px;bottom:4px;left:4px;width:0;border-radius:999px;background:var(--ind);box-shadow:inset 0 1px 0 rgba(255,255,255,.45),0 10px 24px rgba(0,0,0,.35);transition:left .55s var(--ease),width .55s var(--ease)}
.btn{position:relative;display:inline-flex;align-items:center;justify-content:center;height:40px;padding:0 18px;border:0;border-radius:999px;font-size:14px;font-weight:700;color:#fff;text-decoration:none;cursor:pointer;overflow:hidden;background:var(--btn);box-shadow:inset 0 1px 0 var(--hi),0 10px 24px rgba(0,0,0,.35);-webkit-backdrop-filter:var(--glass-blur);backdrop-filter:var(--glass-blur)}
.btn:before{content:"";position:absolute;left:8%;right:8%;top:0;height:52%;border-radius:999px 999px 60% 60%;background:linear-gradient(180deg,rgba(255,255,255,.3),rgba(255,255,255,0));pointer-events:none}
html[data-look="classic"] .btn:before{display:none}
.btn.primary{background:linear-gradient(180deg,rgba(60,233,159,.96),rgba(19,168,103,.96));box-shadow:inset 0 1px 0 rgba(255,255,255,.45),0 12px 28px rgba(19,168,103,.35)}
.btn.ghost{background:var(--field);box-shadow:inset 0 0 0 1px var(--line-2)}
.btn.small{height:36px;padding:0 14px;font-size:13px}
.logout{margin-inline-start:auto}
.wrap{max-width:980px;margin:0 auto;padding:18px 14px 44px}
.hero{margin:14px 2px 6px}
.hero h1{font-size:25px;font-weight:800;margin:0 0 6px}
.hero p{margin:0;color:var(--muted);font-size:13.5px;line-height:1.85}
.card{position:relative;overflow:hidden;isolation:isolate;margin:14px 0;padding:16px;border-radius:24px;background:var(--surface);-webkit-backdrop-filter:var(--glass-blur);backdrop-filter:var(--glass-blur);border:1px solid var(--line);box-shadow:var(--shadow),inset 0 1px 0 var(--hi)}
.toolbar{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
input,select{height:44px;padding:0 16px;border-radius:999px;border:1px solid var(--line-2);background:var(--field);color:var(--ink);outline:none;font-size:14px;-webkit-backdrop-filter:var(--glass-blur);backdrop-filter:var(--glass-blur)}
input{flex:1 1 200px;min-width:0}
select{flex:0 1 220px}
input:focus,select:focus{border-color:rgba(39,217,130,.7);box-shadow:0 0 0 4px rgba(39,217,130,.14)}
.muted{color:var(--muted);font-size:13px;margin-top:10px;min-height:20px}
.msg{padding:15px 16px;margin:10px 0;border-radius:20px;background:var(--surface-soft);border:1px solid var(--line);animation:rise .45s var(--ease) both}
.msg.bot{border-color:rgba(39,217,130,.32);background:linear-gradient(90deg,rgba(39,217,130,.14),rgba(39,217,130,.03))}
.meta{font-size:12px;color:var(--muted);margin-bottom:8px}
.msg>div:last-child{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.9;font-size:14px}
@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@media (max-width:620px){.topbar{flex-wrap:wrap;gap:8px}.brand{width:100%}.tabs{order:3;width:100%;margin:0}.logout{margin-inline-start:0}}
@media (prefers-reduced-motion:reduce){*,*:before,*:after{animation:none!important;transition:none!important}}
</style></head><body>
<div class="bg" aria-hidden="true"><i></i><i></i><i></i><i></i></div>
<header class="topbar"><div class="brand"><i></i>بات روبیکا</div><nav class="tabs" aria-label="بخش‌های پنل"><span class="ind"></span><a href="/admin">پنل اصلی</a><a href="/admin/control">کنترل</a><a href="/admin/dashboard">داشبورد</a><a href="/admin/users">کاربران</a><a class="active" aria-current="page" href="/admin/chat-messages">تاریخچه</a></nav><a class="btn small ghost logout" href="/admin/logout">خروج</a></header>
<main class="wrap">
<section class="hero"><h1>تاریخچه پیام‌های بات</h1><p>همه پیام‌های ثبت‌شده، با فیلتر بر اساس کاربر و جستجو در متن.</p></section>
<section class="card">
<div class="toolbar"><select id="user"><option value="">همه کاربران</option></select><input id="q" placeholder="جستجو در پیام‌ها"><button id="go" class="btn primary small" type="button">جستجو</button></div>
<div id="status" class="muted">در حال بارگذاری…</div>
</section>
<section id="list"></section>
</main>
<script>
(function(){var t=document.querySelector('.tabs'),i=t&&t.querySelector('.ind'),a=t&&t.querySelector('a.active');function p(){if(!i||!a)return;i.style.left=a.offsetLeft+'px';i.style.width=a.offsetWidth+'px'}p();window.addEventListener('resize',p);if(document.fonts&&document.fonts.ready)document.fonts.ready.then(p)})();

const $=id=>document.getElementById(id);
async function api(url){const r=await fetch(url,{credentials:'same-origin',cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);return r.json()}
async function users(){const rows=await api('/admin/api/messages/users');for(const u of rows){const o=document.createElement('option');o.value=u.userId;o.textContent=(u.userName||u.userId)+' ('+u.count+')';$('user').appendChild(o)}}
async function load(){ $('status').textContent='در حال دریافت…';const p=new URLSearchParams({limit:'200'});if($('user').value)p.set('userId',$('user').value);if($('q').value.trim())p.set('q',$('q').value.trim());try{const rows=await api('/admin/api/messages?'+p);$('list').replaceChildren();$('status').textContent='تعداد پیام‌ها: '+rows.length;for(const m of rows){const d=document.createElement('article');d.className='msg '+(m.role==='bot'?'bot':'user');const meta=document.createElement('div');meta.className='meta';meta.textContent=(m.role==='bot'?'بات':(m.userName||m.userId))+' • '+new Date(m.createdAt).toLocaleString('fa-IR');const t=document.createElement('div');t.textContent=m.text;d.append(meta,t);$('list').append(d)}}catch(e){$('status').textContent='خطا در دریافت پیام‌ها: '+e.message}}
$('go').onclick=load;$('user').onchange=load;$('q').onkeydown=e=>{if(e.key==='Enter')load()};users().then(load).catch(load);

</script></body></html>'''

def register_message_routes(app, auth):
    def protect(view):
        return auth(view) if auth else view
    def page():
        from flask import Response
        return Response(_PAGE, mimetype="text/html")
    def users():
        try: return jsonify(_list_users())
        except Exception as exc:
            print("[messageLog] users route failed:", str(exc)); return jsonify({"error":"server error"}),500
    def messages():
        try:
            return jsonify(_list_messages(request.args.get("userId"), request.args.get("q"),
                                          request.args.get("limit",200), request.args.get("offset",0)))
        except Exception as exc:
            print("[messageLog] messages route failed:", str(exc)); return jsonify({"error":"server error"}),500
    app.add_url_rule("/admin/chat-messages", "chat_message_log_page", protect(page), methods=["GET"])
    app.add_url_rule("/admin/api/messages/users", "chat_message_log_users", protect(users), methods=["GET"])
    app.add_url_rule("/admin/api/messages", "chat_message_log_messages", protect(messages), methods=["GET"])
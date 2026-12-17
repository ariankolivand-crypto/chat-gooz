import os, json, sqlite3, secrets
from datetime import datetime, timezone
from functools import wraps
from flask import Flask, request, redirect, url_for, session, render_template_string, flash, jsonify

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
DB = os.environ.get("DATABASE_PATH", "chat_gooz.db")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
NAV = [("overview","نمای کلی","▦"),("messages","تاریخچه پیام‌ها","▤"),("deleted","پیام‌های حذف‌شده","⌫"),("members","اعضا","♙"),("settings","تنظیمات ربات","⚙"),("logs","گزارش فعالیت","◷"),("permissions","دسترسی مدیران","♧"),("appearance","شخصی‌سازی","◈"),("security","امنیت حساب","⛨")]

def db():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row
    return c

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, chat_id TEXT, user_id TEXT, body TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS members(chat_id TEXT, user_id TEXT, name TEXT, role TEXT DEFAULT 'عضو', messages INTEGER DEFAULT 0, warnings INTEGER DEFAULT 0, last_seen TEXT, PRIMARY KEY(chat_id,user_id));
        CREATE TABLE IF NOT EXISTS admins(user_id TEXT PRIMARY KEY, name TEXT, role TEXT DEFAULT 'مدیر', permissions TEXT DEFAULT '[]');
        """)
        defaults={"bot_enabled":"1","welcome_enabled":"1","leave_enabled":"0","group_closed":"0","sleep_mode":"0","warning_limit":"3","auto_delete_seconds":"0","night_lock":"0","auto_replies":"1","language":"fa","theme":"light"}
        for k,v in defaults.items(): c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)",(k,v))
init_db()

def log(kind, chat_id="", user_id="", body=""):
    with db() as c: c.execute("INSERT INTO events(kind,chat_id,user_id,body,created_at) VALUES(?,?,?,?,?)",(kind,str(chat_id),str(user_id),str(body)[:1500],datetime.now(timezone.utc).isoformat()))

def setting_map():
    with db() as c: return {r["key"]:r["value"] for r in c.execute("SELECT * FROM settings")}

def login_required(fn):
    @wraps(fn)
    def wrapper(*a,**kw):
        if not session.get("logged_in"): return redirect(url_for("login"))
        return fn(*a,**kw)
    return wrapper

LOGIN = """<!doctype html><html lang="fa" dir="rtl"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ورود | CHAT GOOZ</title><style>body{margin:0;background:#071522;color:#e8f3fa;font-family:Tahoma,Arial;display:grid;place-items:center;min-height:100vh}.card{width:min(90%,380px);background:#102536;padding:28px;border:1px solid #24485d;border-radius:22px;box-sizing:border-box}input,button{width:100%;padding:14px;border-radius:12px;border:1px solid #31546a;background:#081a29;color:white;box-sizing:border-box;margin-top:12px}button{background:#08a6a0;border:0;font-weight:bold;cursor:pointer}.muted{color:#9bb2c2;font-size:13px}</style><div class="card"><h2>CHAT GOOZ</h2><p class="muted">ورود امن به پنل مدیریت</p>{% with m=get_flashed_messages() %}{% for x in m %}<p>{{x}}</p>{% endfor %}{% endwith %}<form method="post"><input name="password" type="password" placeholder="رمز پنل" required autofocus><button>ورود به پنل</button></form></div></html>"""

PAGE = """<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>CHAT GOOZ Admin</title><style>
:root{--bg:#f3faf5;--panel:#ffffff;--panel2:#eaf6ed;--line:#d5e9d9;--txt:#173326;--muted:#668171;--teal:#16a765;--blue:#279b69}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);font-family:Tahoma,Arial,sans-serif}.layout{display:flex;min-height:100vh}.side{width:245px;background:#e8f5eb;border-left:1px solid var(--line);padding:22px 14px;flex-shrink:0}.brand{font-size:21px;font-weight:bold;padding:8px 12px 24px}.brand small{display:block;color:var(--muted);font-size:11px;margin-top:7px;font-weight:normal}.nav a{display:flex;gap:12px;align-items:center;text-decoration:none;color:#426552;padding:13px 12px;border-radius:12px;margin:4px 0;font-size:13px}.nav a.active,.nav a:hover{background:#d7f0df;color:#174b30}.ico{width:23px;text-align:center;font-size:19px;display:inline-grid;place-items:center;transition:transform .35s cubic-bezier(.2,.8,.2,1),filter .35s;animation:iconFloat 3.8s ease-in-out infinite;filter:drop-shadow(0 0 7px currentColor)}.nav a:nth-child(1) .ico{color:#42e8ff}.nav a:nth-child(2) .ico{color:#7c9cff;animation-delay:.15s}.nav a:nth-child(3) .ico{color:#ff6b9d;animation-delay:.3s}.nav a:nth-child(4) .ico{color:#63f0ad;animation-delay:.45s}.nav a:nth-child(5) .ico{color:#ffc45e;animation-delay:.6s}.nav a:nth-child(6) .ico{color:#b69cff;animation-delay:.75s}.nav a:nth-child(7) .ico{color:#ff8c65;animation-delay:.9s}.nav a:nth-child(8) .ico{color:#52e0d0;animation-delay:1.05s}.nav a:nth-child(9) .ico{color:#f5e56b;animation-delay:1.2s}.nav a{position:relative;overflow:hidden;transition:background .35s,transform .35s,box-shadow .35s}.nav a:before{content:"";position:absolute;inset:0;transform:translateX(110%);background:linear-gradient(105deg,transparent,rgba(255,255,255,.10),transparent);transition:transform .7s}.nav a:hover:before,.nav a.active:before{transform:translateX(-110%)}.nav a:hover{transform:translateX(-4px);box-shadow:0 0 18px rgba(22,167,101,.13)}.nav a:hover .ico,.nav a.active .ico{transform:scale(1.28) rotate(-8deg);filter:drop-shadow(0 0 11px currentColor)}.nav a.active{background:linear-gradient(100deg,#d9f4e1,#edf9f0);box-shadow:inset -3px 0 #16a765,0 4px 16px rgba(22,167,101,.12)}@keyframes iconFloat{0%,100%{transform:translateY(0) scale(1)}50%{transform:translateY(-3px) scale(1.04)}}@media(prefers-reduced-motion:reduce){.ico,.nav a,.nav a:before{animation:none;transition:none}}.main{flex:1;padding:26px;min-width:0}.top{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:25px}.top h1{font-size:22px;margin:0}.muted{color:var(--muted);font-size:12px}.btn{background:var(--teal);border:0;color:#032b2b;padding:10px 16px;border-radius:10px;font-weight:bold;cursor:pointer;text-decoration:none}.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}.card{background:var(--panel);border:1px solid var(--line);border-radius:17px;padding:18px;min-width:0}.stat{font-size:27px;font-weight:bold;margin:10px 0 4px}.section{margin-top:18px}.section h3{font-size:15px;margin:0 0 14px}.row{display:flex;justify-content:space-between;align-items:center;gap:14px;padding:13px 0;border-bottom:1px solid #1e3b4e}.row:last-child{border:0}.pill{font-size:11px;padding:5px 9px;border-radius:20px;background:#def4e5;color:#16804b}.tablewrap{overflow:auto}table{width:100%;border-collapse:collapse;font-size:12px;min-width:500px}th,td{text-align:right;padding:13px;border-bottom:1px solid var(--line)}th{color:#9eb5c4;font-weight:normal}input,select,textarea{background:#fbfffc;color:var(--txt);border:1px solid #c9dfcf;border-radius:9px;padding:11px;width:100%;font:inherit}label{font-size:12px;color:#adc3d0;display:block;margin:12px 0 7px}.formgrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.check{display:flex;align-items:center;gap:9px;margin:12px 0}.check input{width:auto}.notice{background:#fff8df;border:1px solid #ead89b;color:#715a16;border-radius:12px;padding:13px;font-size:12px;line-height:1.9}.flash{background:#e1f6e8;color:#17633a;padding:12px;border-radius:10px;margin-bottom:14px}.mobile{display:none}
@media(max-width:850px){.side{width:74px;padding:15px 8px}.brand{font-size:12px;padding:8px 4px 20px;text-align:center}.brand small,.nav .txt{display:none}.nav a{justify-content:center;padding:13px 4px}.main{padding:18px}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:520px){.main{padding:14px}.top h1{font-size:17px}.formgrid{grid-template-columns:1fr}.grid{gap:9px}.card{padding:13px}.stat{font-size:22px}}
</style></head><body><div class="layout"><aside class="side"><div class="brand">CHAT GOOZ<small>پنل مدیریت ربات گپ</small></div><nav class="nav">{% for key,title,ico in nav %}<a class="{{'active' if page==key else ''}}" href="{{url_for('section',name=key)}}"><span class="ico">{{ico}}</span><span class="txt">{{title}}</span></a>{% endfor %}</nav></aside><main class="main"><div class="top"><div><h1>{{title}}</h1><div class="muted">مدیریت و پایش ربات</div></div><a class="btn" href="{{url_for('logout')}}">خروج</a></div>{% with m=get_flashed_messages() %}{% for x in m %}<div class="flash">{{x}}</div>{% endfor %}{% endwith %}
{% if page=='overview' %}<div class="grid"><div class="card"><div class="muted">پیام‌های دریافتی</div><div class="stat">{{stats.messages}}</div><span class="pill">ثبت‌شده در وب‌هوک</span></div><div class="card"><div class="muted">اعضای شناخته‌شده</div><div class="stat">{{stats.members}}</div><span class="pill">بر اساس رویدادها</span></div><div class="card"><div class="muted">رویدادهای امروز</div><div class="stat">{{stats.today}}</div><span class="pill">۲۴ ساعت اخیر</span></div><div class="card"><div class="muted">وضعیت پنل</div><div class="stat">فعال</div><span class="pill">سرویس وب</span></div></div><div class="card section"><h3>وضعیت اتصال</h3><div class="row"><span>وب‌سرور پنل</span><span class="pill">فعال</span></div><div class="row"><span>توکن ربات</span><span class="pill">{{'تنظیم شده' if token_set else 'نیازمند تنظیم در Render'}}</span></div><div class="row"><span>دریافت وب‌هوک</span><span class="pill">آدرس: /webhook</span></div></div><div class="notice section">توجه: پنل و پایگاه‌داده آماده‌اند؛ امکانات مدیریتی گروه فقط پس از اتصال و تأیید قابلیت‌های رسمی API گپ فعال می‌شوند. فعلاً داده‌های آماری از رویدادهایی که به وب‌هوک برسند ساخته می‌شوند.</div>
{% elif page=='messages' or page=='deleted' or page=='logs' %}<div class="card"><h3>{{title}}</h3><div class="tablewrap"><table><tr><th>نوع</th><th>شناسه گروه</th><th>شناسه کاربر</th><th>شرح / متن</th><th>زمان</th></tr>{% for e in events %}<tr><td>{{e.kind}}</td><td>{{e.chat_id}}</td><td>{{e.user_id}}</td><td>{{e.body}}</td><td>{{e.created_at}}</td></tr>{% else %}<tr><td colspan="5">هنوز رویدادی ثبت نشده است.</td></tr>{% endfor %}</table></div></div>
{% elif page=='members' %}<div class="card"><h3>فهرست اعضای ثبت‌شده</h3><div class="tablewrap"><table><tr><th>نام</th><th>شناسه کاربر</th><th>گروه</th><th>نقش</th><th>پیام‌ها</th><th>هشدار</th><th>آخرین فعالیت</th></tr>{% for m in members %}<tr><td>{{m.name}}</td><td>{{m.user_id}}</td><td>{{m.chat_id}}</td><td>{{m.role}}</td><td>{{m.messages}}</td><td>{{m.warnings}}</td><td>{{m.last_seen or '—'}}</td></tr>{% else %}<tr><td colspan="7">با دریافت رویدادهای معتبر اعضا در این بخش ظاهر می‌شوند.</td></tr>{% endfor %}</table></div></div>
{% elif page=='settings' %}<form method="post"><div class="card"><h3>تنظیمات عمومی ربات</h3><div class="formgrid">{% for key,label in fields %}<div><label>{{label}}</label>{% if key in toggles %}<select name="{{key}}"><option value="1" {{'selected' if cfg.get(key)=='1'}}>فعال</option><option value="0" {{'selected' if cfg.get(key)=='0'}}>غیرفعال</option></select>{% else %}<input name="{{key}}" value="{{cfg.get(key,'')}}" />{% endif %}</div>{% endfor %}</div></div>{% for group,items in settings_groups %}<div class="card section"><h3>{{group}}</h3><div class="formgrid">{% for key,label in items %}<div><label>{{label}}</label><select name="{{key}}"><option value="0" {{'selected' if cfg.get(key,'0')=='0'}}>غیرفعال</option><option value="1" {{'selected' if cfg.get(key,'0')=='1'}}>فعال</option></select></div>{% endfor %}</div></div>{% endfor %}<div class="notice section">این گزینه‌ها در پنل ذخیره می‌شوند. اجرای واقعی قفل‌ها، اخطارها و مدیریت گروه تا اتصال handlerهای سازگار با API رسمی گپ فعال نیست؛ هیچ عملکردی به‌صورت کاذب فعال اعلام نمی‌شود.</div><div class="section" style="display:flex;gap:10px;flex-wrap:wrap"><button class="btn" name="action" value="save">ذخیره همه تنظیمات</button><button class="btn" name="action" value="unlock_all" style="background:#e2f5e8;color:#17633a;border:1px solid #9ed7ae">باز کردن همه قفل‌ها</button></div></form>
{% elif page=='permissions' %}<div class="card"><h3>سطوح دسترسی مدیران</h3><p class="muted">مدیران پنل و مجوزهایشان پس از تعیین روش احراز هویت مدیران گروه گپ به این قسمت متصل می‌شوند.</p><div class="notice">فعلاً فقط حساب مالک پنل اجازه ورود دارد. هیچ مدیر گروهی به‌صورت خودکار مجاز نشده است.</div></div>
{% elif page=='appearance' %}<form method="post" class="card"><h3>شخصی‌سازی پنل</h3><label>پوسته</label><select name="theme"><option value="light">روشن - سفید و سبز (فعلی)</option><option value="dark">تیره</option></select><label>زبان</label><select name="language"><option value="fa">فارسی</option></select><button class="btn" style="margin-top:16px">ذخیره</button></form>
{% elif page=='security' %}<div class="card"><h3>امنیت حساب</h3><div class="row"><span>ورود با رمز عبور محیطی</span><span class="pill">فعال</span></div><div class="row"><span>کوکی نشست امن</span><span class="pill">فعال</span></div><div class="row"><span>توکن ربات</span><span class="pill">{{'در محیط سرور تنظیم شده' if token_set else 'تنظیم نشده'}}</span></div><div class="notice section">رمز پنل را در متغیر ADMIN_PASSWORD و توکن را فقط در GAP_BOT_TOKEN در تنظیمات محیطی Render وارد کن. توکن را داخل کد یا GitHub قرار نده.</div></div>{% endif %}</main></div></body></html>"""

@app.get("/health")
def health(): return jsonify(ok=True, service="chat-gooz-panel")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method=="POST":
        if not ADMIN_PASSWORD: flash("ابتدا ADMIN_PASSWORD را در محیط سرور تنظیم کن.")
        elif secrets.compare_digest(request.form.get("password","").encode("utf-8"), ADMIN_PASSWORD.encode("utf-8")):
            session.clear(); session["logged_in"]=True; return redirect(url_for("section",name="overview"))
        else: flash("رمز ورود صحیح نیست.")
    return render_template_string(LOGIN)

@app.get("/logout")
def logout(): session.clear(); return redirect(url_for("login"))

def gap_send_text(chat_id, text):
    token=os.environ.get("GAP_BOT_TOKEN","").strip()
    if not token or not chat_id:
        return False, "missing_token_or_chat_id"
    from urllib.parse import urlencode
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError, URLError
    data=urlencode({"chat_id":str(chat_id),"type":"text","data":str(text)[:3500]}).encode("utf-8")
    req=Request("https://api.gap.im/sendMessage",data=data,headers={"token":token,"Content-Type":"application/x-www-form-urlencoded"},method="POST")
    try:
        with urlopen(req,timeout=12) as response:
            raw=response.read(4096).decode("utf-8","replace")
            if response.status==200:
                return True, raw
            return False, "http_"+str(response.status)
    except HTTPError as e:
        return False, "http_"+str(e.code)
    except (URLError,TimeoutError) as e:
        return False, type(e).__name__
    except Exception as e:
        return False, type(e).__name__

@app.post("/webhook")
def webhook():
    payload=request.get_json(silent=True)
    if not isinstance(payload,dict):
        payload=request.form.to_dict() or {}
    chat_id=str(payload.get("chat_id") or payload.get("chatId") or "")
    event_type=str(payload.get("type") or "unknown")
    sender=payload.get("from") or {}
    if isinstance(sender,str):
        try: sender=json.loads(sender)
        except Exception: sender={"name":sender}
    if not isinstance(sender,dict): sender={}
    user_id=str(sender.get("id") or payload.get("user_id") or payload.get("userId") or chat_id)
    name=str(sender.get("name") or sender.get("username") or "کاربر")[:120]
    raw_data=payload.get("data","")
    data=raw_data
    if isinstance(raw_data,str) and raw_data[:1] in ("{","["):
        try: data=json.loads(raw_data)
        except Exception: data=raw_data
    body=data if isinstance(data,str) else json.dumps(data,ensure_ascii=False)
    if event_type=="join":
        with db() as conn:
            conn.execute("INSERT INTO members(chat_id,user_id,name,role,last_seen) VALUES(?,?,?,'عضو',?) ON CONFLICT(chat_id,user_id) DO UPDATE SET name=excluded.name,last_seen=excluded.last_seen",(chat_id,user_id,name,datetime.now(timezone.utc).isoformat()))
        log("join",chat_id,user_id,name)
        cfg=setting_map()
        if cfg.get("bot_enabled","1")=="1" and cfg.get("welcome_enabled","1")=="1":
            gap_send_text(chat_id,"سلام "+name+"! به ربات CHAT GOOZ خوش آمدی.")
    elif event_type=="leave":
        log("leave",chat_id,user_id,name)
        with db() as conn: conn.execute("UPDATE members SET last_seen=? WHERE chat_id=? AND user_id=?",(datetime.now(timezone.utc).isoformat(),chat_id,user_id))
    elif event_type=="text":
        text_body=str(body)
        with db() as conn:
            conn.execute("INSERT INTO members(chat_id,user_id,name,messages,last_seen) VALUES(?,?,?,1,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET name=excluded.name,messages=members.messages+1,last_seen=excluded.last_seen",(chat_id,user_id,name,datetime.now(timezone.utc).isoformat()))
        log("incoming",chat_id,user_id,text_body)
        cfg=setting_map()
        if cfg.get("bot_enabled","1")=="1" and cfg.get("auto_replies","1")=="1":
            normalized=text_body.strip().lower()
            if normalized in ("/start","start","سلام","درود","hi","hello"):
                reply="سلام "+name+"! پیام شما دریافت شد. برای راهنما، «راهنما» را بفرست."
                gap_send_text(chat_id,reply)
            elif normalized in ("راهنما","help","/help"):
                gap_send_text(chat_id,"راهنمای CHAT GOOZ: پیام متنی بفرست تا دریافت آن ثبت شود. قابلیت‌های مدیریتی گروه هنوز به API جداگانه و مجوزهای لازم نیاز دارند.")
    else:
        log("incoming_"+event_type,chat_id,user_id,body)
    return jsonify(ok=True)

@app.route("/", defaults={"name":"overview"}, methods=["GET"])
@app.route("/<name>", methods=["GET","POST"])
@login_required
def section(name):
    allowed={x[0] for x in NAV}
    if name not in allowed: return "Not found",404
    if request.method=="POST":
        if request.form.get("action")=="unlock_all":
            with db() as c:
                keys=[r[0] for r in c.execute("SELECT key FROM settings WHERE key LIKE 'lock_%'").fetchall()]
                keys += ["group_closed","night_lock"]
                for k in set(keys):
                    c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value='0'",(k,"0"))
            log("unlock_all",body=name); flash("همه گزینه‌های قفل در تنظیمات پنل غیرفعال شدند.")
        else:
            for k,v in request.form.items():
                if k!="action":
                    with db() as c: c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(k,v[:500]))
            log("settings_updated",body=name); flash("تنظیمات ذخیره شد.")
        return redirect(url_for("section",name=name))
    cfg=setting_map(); stats={}
    with db() as c:
        stats["messages"]=c.execute("SELECT COUNT(*) FROM events WHERE kind='incoming'").fetchone()[0]
        stats["members"]=c.execute("SELECT COUNT(*) FROM members").fetchone()[0]
        stats["today"]=c.execute("SELECT COUNT(*) FROM events WHERE created_at >= datetime('now','-1 day')").fetchone()[0]
        events=c.execute("SELECT * FROM events WHERE (?!='deleted' OR kind='deleted') ORDER BY id DESC LIMIT 100",(name,)).fetchall()
        members=c.execute("SELECT * FROM members ORDER BY last_seen DESC LIMIT 200").fetchall()
    fields=[("bot_enabled","فعال بودن ربات"),("welcome_enabled","پیام خوش‌آمدگویی"),("leave_enabled","پیام خروج اعضا"),("group_closed","بستن گروه"),("sleep_mode","حالت خواب"),("warning_limit","حداکثر اخطار"),("auto_delete_seconds","زمان حذف خودکار (ثانیه)")]
    settings_groups=[
      ("قفل‌ها و کنترل محتوا",[(k,v) for k,v in [("lock_text","قفل پیام متنی"),("lock_emoji","قفل ایموجی"),("lock_numbers","قفل عدد"),("lock_hashtag","قفل هشتگ"),("lock_keyboard","قفل کیبورد"),("lock_repeated","جلوگیری از پیام تکراری"),("lock_links","قفل لینک"),("lock_username","قفل آیدی و نام کاربری"),("lock_forward","قفل پیام فورواردی"),("lock_phone","قفل شماره تلفن"),("lock_ads","فیلتر تبلیغات"),("lock_media","قفل رسانه"),("lock_photo","قفل عکس"),("lock_video","قفل ویدیو"),("lock_voice","قفل پیام صوتی"),("lock_file","قفل فایل")]]),
      ("اخطار و مدیریت اعضا",[(k,v) for k,v in [("warn_enabled","فعال‌سازی اخطار"),("kick_after_limit","اخراج پس از رسیدن به سقف اخطار"),("delete_banned_messages","حذف پیام کاربر مسدودشده"),("night_lock","قفل شبانه"),("auto_replies","پاسخ‌گویی خودکار"),("anti_spam","ضد هرزنامه"),("anti_flood","محدودیت ارسال پشت‌سرهم")]]),
      ("گفتگو و سرگرمی",[(k,v) for k,v in [("public_speaker","سخنگوی عمومی"),("auto_replies","پاسخ‌گویی خودکار"),("fun_commands","بخش سرگرمی"),("learned_phrases","جمله‌های یادگرفتنی")]]),
      ("رسانه و پیام‌ها",[(k,v) for k,v in [("filter_sticker","فیلتر استیکر"),("filter_gif","فیلتر گیف"),("filter_music","فیلتر موسیقی"),("filter_documents","فیلتر سند و فایل"),("filter_edited","کنترل پیام ویرایش‌شده")]])
    ]
    toggles={"bot_enabled","welcome_enabled","leave_enabled","group_closed","sleep_mode","night_lock"}
    title=dict((x[0],x[1]) for x in NAV)[name]
    return render_template_string(PAGE,nav=NAV,page=name,title=title,stats=stats,events=events,members=members,cfg=cfg,fields=fields,toggles=toggles,settings_groups=settings_groups,token_set=bool(os.environ.get("GAP_BOT_TOKEN")))

if __name__=="__main__": app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)))

import os
import re
import base64
import threading
import time
import logging
import hmac
import hashlib
import sqlite3
import json
from datetime import datetime, timedelta, timezone
import uuid
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from difflib import SequenceMatcher
from flask import Flask, jsonify, redirect, request, session
import requests

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
log = logging.getLogger("rubika-chatbot")
TOKEN = os.getenv("RUBIKA_BOT_TOKEN", "").strip()
BASE = f"https://botapi.rubika.ir/v3/{TOKEN}" if TOKEN else ""
app = Flask(__name__)
from message_log import register_message_routes, log_user_message, log_bot_reply
import message_log as _mlog
app.secret_key = os.getenv('ADMIN_SESSION_SECRET') or hashlib.sha256((os.getenv('ADMIN_PASSWORD', '') + '|rubika-admin-session-v1').encode()).hexdigest()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=True, PERMANENT_SESSION_LIFETIME=8 * 60 * 60)
seen_offset = None
stop_event = threading.Event()
sent_bot_message_ids = set()
group_registry = {}
chat_metadata_cache = {}
message_log = []
seen_message_ids = set()
MAX_MESSAGE_LOG = 500

ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "").strip()

PANEL_THEME_CSS = r''':root{--bg:#040405;--ink:#f5f5f7;--muted:#9097a1;--soft:#cfd2d8;--green:#27d982;--green-2:#13a867;--purple:#9b6cff;--orange:#ffb054;--red:#ff5b73;--blue:#6fb4ff;--line:rgba(255,255,255,.13);--line-2:rgba(255,255,255,.22);--surface:linear-gradient(150deg,rgba(255,255,255,.21),rgba(255,255,255,.06) 44%,rgba(255,255,255,.13));--surface-soft:linear-gradient(160deg,rgba(255,255,255,.075),rgba(255,255,255,.02));--glass-blur:blur(26px) saturate(170%);--hi:rgba(255,255,255,.5);--shadow:0 30px 80px rgba(0,0,0,.55);--field:rgba(255,255,255,.07);--track:rgba(255,255,255,.14);--btn:rgba(255,255,255,.12);--chip:rgba(255,255,255,.1);--ind:linear-gradient(180deg,rgba(255,255,255,.3),rgba(255,255,255,.1));--ease:cubic-bezier(.2,.8,.2,1)}
html[data-look="classic"]{--line:rgba(255,255,255,.085);--line-2:rgba(255,255,255,.16);--surface:linear-gradient(160deg,rgba(255,255,255,.075),rgba(255,255,255,.02) 45%,rgba(255,255,255,.035));--surface-soft:linear-gradient(160deg,rgba(255,255,255,.075),rgba(255,255,255,.02));--glass-blur:none;--hi:rgba(255,255,255,.07);--shadow:0 24px 70px rgba(0,0,0,.55);--field:rgba(0,0,0,.38);--track:linear-gradient(180deg,#25282f,#181a1f);--btn:#25272e;--chip:rgba(255,255,255,.06);--ind:linear-gradient(180deg,#2b2e36,#1a1c22)}
*{box-sizing:border-box}
[hidden]{display:none!important}
html{-webkit-text-size-adjust:100%}
body{margin:0;min-height:100vh;font-family:Vazirmatn,Tahoma,Arial,sans-serif;color:var(--ink);background:var(--bg);-webkit-font-smoothing:antialiased;overflow-x:hidden}
a{color:inherit}
button,input,select{font:inherit}
.bg{position:fixed;inset:0;z-index:-1;overflow:hidden;pointer-events:none}
.bg i{position:absolute;border-radius:50%;opacity:.95;animation:drift 22s ease-in-out infinite alternate;will-change:transform}
.bg i:nth-child(1){width:70vmax;height:70vmax;left:-22vmax;top:-26vmax;background:radial-gradient(circle,rgba(39,217,130,.5),transparent 62%)}
.bg i:nth-child(2){width:62vmax;height:62vmax;right:-24vmax;top:-10vmax;background:radial-gradient(circle,rgba(155,108,255,.5),transparent 62%);animation-delay:-6s}
.bg i:nth-child(3){width:66vmax;height:66vmax;left:10vmax;bottom:-34vmax;background:radial-gradient(circle,rgba(111,180,255,.36),transparent 62%);animation-delay:-11s}
.bg i:nth-child(4){width:50vmax;height:50vmax;right:-8vmax;bottom:-18vmax;background:radial-gradient(circle,rgba(255,176,84,.26),transparent 62%);animation-delay:-16s}
@keyframes drift{from{transform:translate3d(0,0,0) scale(1)}to{transform:translate3d(5vmax,4vmax,0) scale(1.1)}}
html[data-look="classic"] .bg{display:none}
.wrap{max-width:980px;margin:0 auto;padding:18px 14px 44px}
.topbar{position:sticky;top:0;z-index:30;display:flex;align-items:center;gap:12px;padding:10px 14px;background:rgba(6,6,8,.5);-webkit-backdrop-filter:var(--glass-blur);backdrop-filter:var(--glass-blur);border-bottom:1px solid var(--line)}
.brand{display:flex;align-items:center;gap:9px;font-weight:800;font-size:15px;white-space:nowrap}
.brand i{width:9px;height:9px;border-radius:50%;background:var(--green);box-shadow:0 0 0 4px rgba(39,217,130,.14),0 0 16px rgba(39,217,130,.85)}
.tabs{position:relative;display:flex;gap:2px;padding:4px;margin:0 auto;max-width:100%;border-radius:999px;background:rgba(255,255,255,.07);border:1px solid var(--line);overflow-x:auto;scrollbar-width:none;-webkit-backdrop-filter:var(--glass-blur);backdrop-filter:var(--glass-blur);box-shadow:inset 0 1px 0 rgba(255,255,255,.1)}
.tabs::-webkit-scrollbar{display:none}
.tabs a{position:relative;z-index:2;flex:0 0 auto;padding:8px 14px;border-radius:999px;text-decoration:none;font-size:13px;color:var(--muted);white-space:nowrap;transition:color .3s var(--ease)}
.tabs a:hover{color:var(--ink)}
.tabs a.active{color:#fff;font-weight:700}
.tabs .ind{position:absolute;z-index:1;top:4px;bottom:4px;left:4px;width:0;border-radius:999px;background:var(--ind);box-shadow:inset 0 1px 0 rgba(255,255,255,.45),inset 0 -1px 0 rgba(255,255,255,.06),0 10px 24px rgba(0,0,0,.35);transition:left .55s var(--ease),width .55s var(--ease);transform-origin:center}
.btn{position:relative;display:inline-flex;align-items:center;justify-content:center;gap:8px;height:42px;padding:0 18px;border:0;border-radius:999px;font-size:14px;font-weight:700;color:#fff;text-decoration:none;cursor:pointer;overflow:hidden;background:var(--btn);box-shadow:inset 0 1px 0 var(--hi),inset 0 -1px 0 rgba(0,0,0,.25),0 10px 24px rgba(0,0,0,.35);-webkit-backdrop-filter:var(--glass-blur);backdrop-filter:var(--glass-blur);transform:translate(var(--mx,0px),var(--my,0px));transition:transform .25s var(--ease),filter .25s,box-shadow .25s;white-space:nowrap}
.btn:before{content:"";position:absolute;left:8%;right:8%;top:0;height:52%;border-radius:999px 999px 60% 60%;background:linear-gradient(180deg,rgba(255,255,255,.3),rgba(255,255,255,0));pointer-events:none}
html[data-look="classic"] .btn:before{display:none}
.btn:hover{filter:brightness(1.1)}
.btn:active{transform:translate(var(--mx,0px),var(--my,0px)) scale(.97)}
.btn:disabled{opacity:.5;cursor:not-allowed}
.btn.primary{background:linear-gradient(180deg,rgba(60,233,159,.96),rgba(19,168,103,.96));box-shadow:inset 0 1px 0 rgba(255,255,255,.45),inset 0 -2px 0 rgba(0,0,0,.18),0 12px 28px rgba(19,168,103,.35)}
.btn.danger{background:linear-gradient(180deg,#ff7d8f,#d93a55);box-shadow:inset 0 1px 0 rgba(255,255,255,.3),0 12px 26px rgba(217,58,85,.3)}
.btn.ghost{background:var(--field);box-shadow:inset 0 0 0 1px var(--line-2)}
.btn.small{height:36px;padding:0 14px;font-size:13px}
.logout{margin-inline-start:auto}
.hero{margin:14px 2px 6px}
.hero h1{font-size:25px;font-weight:800;margin:0 0 6px;letter-spacing:-.3px}
.hero p{margin:0;color:var(--muted);font-size:13.5px;line-height:1.85}
.who{margin-top:9px;font-size:12.5px;color:var(--soft)}
.actions-row{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:12px 0}
.status-line{min-height:22px;font-size:13px;margin:8px 2px}
.muted{color:var(--muted);font-size:13px;line-height:1.85}
.sec{margin:24px 4px 2px;font-size:14px;font-weight:700;color:var(--soft)}
.card,.stat,.banner,.panel{position:relative;background:var(--surface);-webkit-backdrop-filter:var(--glass-blur);backdrop-filter:var(--glass-blur);border:1px solid var(--line);box-shadow:var(--shadow),inset 0 1px 0 var(--hi)}
.card,.stat,.panel{overflow:hidden;isolation:isolate}
.card{margin:14px 0;padding:18px;border-radius:24px;animation:rise .6s var(--ease) both;color:inherit}
.card h2{margin:0 0 8px;font-size:16px;font-weight:800}
.card.soon{opacity:.72;border-style:dashed}
a.card{display:block;text-decoration:none}
a.card:hover{border-color:var(--line-2)}
.card:before,.stat:before,.panel:before{content:"";position:absolute;inset:0;border-radius:inherit;pointer-events:none;z-index:-1;background:radial-gradient(320px circle at var(--lx,50%) var(--ly,-20%),rgba(255,255,255,.3),transparent 62%);opacity:var(--lo,0);transition:opacity .45s var(--ease)}
.card:after,.stat:after,.panel:after{content:"";position:absolute;inset:0;border-radius:inherit;padding:1.2px;pointer-events:none;background:linear-gradient(150deg,rgba(255,255,255,.7),rgba(255,255,255,.08) 28%,rgba(255,255,255,.02) 58%,rgba(255,255,255,.42));-webkit-mask:linear-gradient(#000 0 0) content-box,linear-gradient(#000 0 0);-webkit-mask-composite:xor;mask-composite:exclude}
html[data-look="classic"] .card:before,html[data-look="classic"] .card:after,html[data-look="classic"] .stat:before,html[data-look="classic"] .stat:after,html[data-look="classic"] .panel:before,html[data-look="classic"] .panel:after{display:none}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px}
.chip{display:inline-flex;align-items:center;gap:7px;height:26px;padding:0 11px;margin-top:8px;border-radius:999px;background:var(--chip);border:1px solid var(--line);font-size:12px;color:var(--soft);white-space:nowrap}
.chip:before{content:"";width:7px;height:7px;border-radius:50%;background:var(--muted)}
.chip.green:before{background:var(--green);box-shadow:0 0 10px var(--green)}
.chip.purple:before{background:var(--purple);box-shadow:0 0 10px var(--purple)}
.chip.orange:before{background:var(--orange);box-shadow:0 0 10px var(--orange)}
.chip.red:before{background:var(--red);box-shadow:0 0 10px var(--red)}
.chip.blue:before{background:var(--blue)}
.banner{display:block;padding:13px 36px 13px 16px;border-radius:20px;font-size:13.5px;line-height:1.9;margin:12px 0}
.banner:before{content:"";position:absolute;right:15px;top:21px;width:9px;height:9px;border-radius:50%;background:var(--muted)}
.banner.ok{background:linear-gradient(90deg,rgba(39,217,130,.17),rgba(39,217,130,.05));border-color:rgba(39,217,130,.36)}
.banner.ok:before{background:var(--green);box-shadow:0 0 12px var(--green)}
.banner.warn{background:linear-gradient(90deg,rgba(255,176,84,.16),rgba(255,176,84,.04));border-color:rgba(255,176,84,.36)}
.banner.warn:before{background:var(--orange);box-shadow:0 0 12px var(--orange)}
.stepper{display:flex;gap:6px;margin:16px 2px 6px}
.stepper span{flex:1;height:4px;border-radius:99px;background:rgba(255,255,255,.12)}
.stepper span.on{background:linear-gradient(90deg,#13a867,#3ce99f);box-shadow:0 0 12px rgba(39,217,130,.5)}
.stepper span.half{background:linear-gradient(90deg,#ff8a3d,#ffb054)}
.row{display:flex;align-items:center;justify-content:space-between;gap:14px;padding:14px 0;border-top:1px solid var(--line)}
.row:first-of-type{border-top:0}
.label{font-size:15px;font-weight:700}
.hint{color:var(--muted);font-size:12.5px;line-height:1.75;margin-top:4px}
.switch{position:relative;display:inline-block;width:56px;height:32px;flex:0 0 auto}
.switch input{position:absolute;opacity:0;width:0;height:0;margin:0}
.slider{position:absolute;inset:0;border-radius:999px;background:var(--track);box-shadow:inset 0 0 0 1px var(--line-2),inset 0 2px 6px rgba(0,0,0,.35);cursor:pointer;transition:background .3s var(--ease),box-shadow .3s}
.slider:before{content:"";position:absolute;width:26px;height:26px;right:3px;top:3px;border-radius:50%;background:linear-gradient(180deg,#ffffff,#d9dde3);box-shadow:0 3px 8px rgba(0,0,0,.45);transition:transform .38s var(--ease)}
.switch input:checked+.slider{background:linear-gradient(180deg,rgba(60,233,159,.96),rgba(19,168,103,.96));box-shadow:inset 0 1px 0 rgba(255,255,255,.35),0 0 22px rgba(39,217,130,.35)}
.switch input:checked+.slider:before{transform:translateX(-24px)}
.switch input:focus-visible+.slider{outline:2px solid var(--green);outline-offset:3px}
.switch input:disabled+.slider{opacity:.5;cursor:not-allowed}
.field{display:block;font-size:12.5px;color:var(--muted);margin:14px 0 8px}
input:not([type=checkbox]),select{display:block;width:100%;max-width:420px;height:46px;padding:0 16px;border-radius:999px;border:1px solid var(--line-2);background:var(--field);color:var(--ink);outline:none;font-size:14px;transition:border-color .25s,box-shadow .25s;-webkit-backdrop-filter:var(--glass-blur);backdrop-filter:var(--glass-blur)}
input:focus,select:focus{border-color:rgba(39,217,130,.7);box-shadow:0 0 0 4px rgba(39,217,130,.14)}
select{appearance:none;-webkit-appearance:none;padding-inline-end:36px;background-image:linear-gradient(45deg,transparent 50%,var(--muted) 50%),linear-gradient(135deg,var(--muted) 50%,transparent 50%);background-position:calc(100% - 20px) 21px,calc(100% - 15px) 21px;background-size:5px 5px,5px 5px;background-repeat:no-repeat}
#threshold{width:120px;height:44px;text-align:center;direction:ltr}
.stat{padding:16px;border-radius:22px;animation:rise .6s var(--ease) both}
.stat .lbl{font-size:12.5px;color:var(--muted)}
.stat .num{font-size:28px;font-weight:800;margin-top:6px;letter-spacing:-.4px;font-variant-numeric:tabular-nums}
.bar-row{display:grid;grid-template-columns:92px 1fr 118px;gap:12px;align-items:center;margin:10px 0;font-size:13px}
.bar{height:12px;border-radius:999px;background:rgba(255,255,255,.08);overflow:hidden;box-shadow:inset 0 1px 2px rgba(0,0,0,.5)}
.bar span{display:block;height:100%;border-radius:999px;background:linear-gradient(90deg,#13a867,#3ce99f);box-shadow:0 0 16px rgba(39,217,130,.45);transition:width .8s var(--ease)}
.bar-row .val{color:var(--muted);text-align:left;direction:ltr;font-size:12px;font-variant-numeric:tabular-nums}
ul.plain{list-style:none;margin:0;padding:0}
ul.plain li{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;align-items:center;padding:12px 2px;border-top:1px solid var(--line);font-size:14px}
ul.plain li:first-child{border-top:0}
ul.notes{margin:0;padding-inline-start:18px;font-size:13px;line-height:1.95;color:var(--muted)}
.user{padding:14px 0;border-top:1px solid var(--line)}
.user:first-child{border-top:0}
.name{font-size:15px;font-weight:800;margin-inline-end:8px}
.pill{display:inline-flex;align-items:center;height:24px;padding:0 10px;margin-inline-end:6px;border-radius:999px;background:var(--chip);border:1px solid var(--line);font-size:12px;color:var(--soft)}
.pill.off{background:rgba(255,91,115,.12);border-color:rgba(255,91,115,.35);color:#ff9aa9}
.inline{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px}
.inline select,.inline input{width:auto;min-width:160px;max-width:100%;height:40px}
.user button,.card button{height:38px;padding:0 16px;border:0;border-radius:999px;font-size:13px;font-weight:700;color:#fff;cursor:pointer;background:var(--btn);box-shadow:inset 0 1px 0 var(--hi),0 8px 18px rgba(0,0,0,.35);transition:filter .2s,transform .2s}
.user button:hover,.card button:hover{filter:brightness(1.12)}
.user button:active,.card button:active{transform:scale(.97)}
.user button.ghost{background:var(--field);box-shadow:inset 0 0 0 1px var(--line-2)}
.user button.danger{background:linear-gradient(180deg,#ff7d8f,#d93a55)}
form button[type=submit]{height:42px;padding:0 20px;margin-top:16px;border:0;border-radius:999px;font-weight:700;color:#fff;cursor:pointer;background:linear-gradient(180deg,rgba(60,233,159,.96),rgba(19,168,103,.96));box-shadow:inset 0 1px 0 rgba(255,255,255,.4),0 12px 26px rgba(19,168,103,.3)}
.message{padding:15px 16px;margin:10px 0;border-radius:20px;background:var(--surface-soft);border:1px solid var(--line);animation:rise .5s var(--ease) both}
.message .meta{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:9px}
.message .tag{display:inline-flex;align-items:center;height:24px;padding:0 10px;border-radius:999px;background:var(--chip);border:1px solid var(--line);font-size:11.5px;color:var(--soft)}
.message .body{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.9;font-size:14px}
.empty{padding:26px;text-align:center;color:var(--muted);border:1px dashed var(--line-2);border-radius:22px;background:var(--surface-soft)}
.forbidden{text-align:center;padding:40px 18px}
@keyframes rise{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
.grid>*:nth-child(3n+2){animation-delay:.06s}
.grid>*:nth-child(3n){animation-delay:.12s}
@media (max-width:620px){.wrap{padding:12px 10px 36px}.topbar{flex-wrap:wrap;gap:8px}.brand{width:100%}.tabs{order:3;width:100%;margin:0}.logout{margin-inline-start:0}.bar-row{grid-template-columns:78px 1fr 92px}.hero h1{font-size:22px}.grid{grid-template-columns:1fr 1fr}.stat .num{font-size:24px}}
@media (prefers-reduced-motion:reduce){*,*:before,*:after{animation:none!important;transition:none!important}}'''

PANEL_JS = r'''(function () {
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var root = document.documentElement;
  var tabs = document.querySelector(".tabs");
  var ind = tabs ? tabs.querySelector(".ind") : null;
  function glass() { return root.getAttribute("data-look") !== "classic"; }
  function moveTo(el, morph) {
    ind.style.left = el.offsetLeft + "px";
    ind.style.width = el.offsetWidth + "px";
    if (morph && glass() && !reduce && ind.animate) {
      ind.animate([{ transform: "scaleX(1.2)" }, { transform: "scaleX(.92)" }, { transform: "scaleX(1)" }],
                  { duration: 600, easing: "cubic-bezier(.2,.8,.2,1)" });
    }
  }
  function activeTab() { return tabs ? tabs.querySelector("a.active") : null; }
  function placeIndicator(morph) {
    if (!tabs || !ind) return;
    var active = activeTab();
    if (!active) { ind.style.width = "0px"; return; }
    moveTo(active, morph);
  }
  if (tabs && ind) {
    placeIndicator(false);
    if (ind.animate && glass() && !reduce) {
      ind.animate([{ transform: "scaleX(.55)", opacity: 0.3 }, { transform: "scaleX(1.08)", opacity: 1 }, { transform: "scaleX(1)" }],
                  { duration: 720, easing: "cubic-bezier(.2,.8,.2,1)" });
    }
    window.addEventListener("resize", function () { placeIndicator(false); });
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { placeIndicator(false); });
    if (!reduce) {
      tabs.addEventListener("pointerover", function (e) {
        var a = e.target.closest ? e.target.closest("a") : null;
        if (a && tabs.contains(a)) moveTo(a, true);
      });
      tabs.addEventListener("pointerleave", function () { placeIndicator(true); });
    }
  }
  if (!reduce) {
    document.querySelectorAll(".card,.stat,.panel").forEach(function (el) {
      el.addEventListener("pointermove", function (e) {
        var r = el.getBoundingClientRect();
        el.style.setProperty("--lx", (e.clientX - r.left) + "px");
        el.style.setProperty("--ly", (e.clientY - r.top) + "px");
        el.style.setProperty("--lo", "1");
      });
      el.addEventListener("pointerleave", function () { el.style.setProperty("--lo", "0"); });
    });
    document.querySelectorAll(".magnetic").forEach(function (el) {
      el.addEventListener("pointermove", function (e) {
        var r = el.getBoundingClientRect();
        var x = (e.clientX - (r.left + r.width / 2)) / r.width;
        var y = (e.clientY - (r.top + r.height / 2)) / r.height;
        el.style.setProperty("--mx", (x * 6).toFixed(1) + "px");
        el.style.setProperty("--my", (y * 4).toFixed(1) + "px");
      });
      el.addEventListener("pointerleave", function () {
        el.style.setProperty("--mx", "0px");
        el.style.setProperty("--my", "0px");
      });
    });
  }
  var toggle = document.querySelector("[data-look-toggle]");
  if (toggle) {
    toggle.checked = glass();
    toggle.addEventListener("change", function () {
      var next = toggle.checked ? "glass" : "classic";
      root.setAttribute("data-look", next);
      try { localStorage.setItem("panelLook", next); } catch (e) {}
      placeIndicator(false);
    });
  }
})();'''

PANEL_FONT_URL = "https://fonts.googleapis.com/css2?family=Vazirmatn:wght@400;600;700;800&display=swap"
PANEL_LOOK_BOOT = '<script>try{if(localStorage.getItem("panelLook")==="classic")document.documentElement.setAttribute("data-look","classic")}catch(e){}</script>'
PANEL_BG = '<div class="bg" aria-hidden="true"><i></i><i></i><i></i><i></i></div>'


NAV_GROUPS = [
    ("گروه", [("members", "/admin/members", "👥", "اعضا"), ("guard", "/admin/guard", "🔒", "قفل‌ها"),
              ("chat", "/admin/chat", "💬", "گفتگو"), ("stats", "/admin/stats", "🚩", "گزارش تخلف")]),
    ("ربات", [("control", "/admin/control", "🎛", "کنترل"), ("more", "/admin/more", "✨", "شخصیت و خوشامد"),
              ("search", "/admin/search", "🔎", "جستجو")]),
    ("پنل", [("main", "/admin", "🏠", "خانه"), ("dashboard", "/admin/dashboard", "📈", "آمار"),
             ("users", "/admin/users", "🔑", "کاربران پنل"), ("backup", "/admin/backup", "💾", "پشتیبان")]),
]
NAV_CSS = """<style>
.nv{position:sticky;top:env(safe-area-inset-top,0px);z-index:30;margin:8px auto;max-width:720px;padding:0 10px}
.nv summary{list-style:none;cursor:pointer;display:flex;justify-content:space-between;align-items:center;
  background:#17171b;color:#fff;border:1px solid #ffffff1f;border-radius:16px;padding:12px 16px;font-weight:700}
.nv summary::-webkit-details-marker{display:none}
.nv .sheet{background:#17171b;border:1px solid #ffffff1f;border-radius:16px;margin-top:6px;padding:6px 12px 12px;
  max-height:70vh;overflow-y:auto;color:#fff}
.nv h4{margin:12px 4px 8px;font-size:13px;opacity:.6}
.nv .grid{display:grid;grid-template-columns:repeat(2,1fr);gap:8px}
.nv .grid a{display:flex;gap:8px;align-items:center;padding:12px;border-radius:12px;background:#ffffff0d;
  color:#fff;text-decoration:none;font-size:14px}
.nv .grid a.active{background:#ffffff2b;outline:1px solid #ffffff55}
.nv .out{display:block;text-align:center;margin-top:12px;color:#ff9b9b;text-decoration:none}
</style>"""


def _panel_nav(active):
    current, groups = "منو", ""
    for title, items in NAV_GROUPS:
        links = ""
        for key, href, icon, label in items:
            if key == active:
                current = icon + " " + label
            links += '<a href="%s"%s><span>%s</span>%s</a>' % (
                href, ' class="active" aria-current="page"' if key == active else "", icon, label)
        groups += '<h4>%s</h4><div class="grid">%s</div>' % (title, links)
    return (NAV_CSS + '<details class="nv"><summary><span>' + current + '</span><span>☰ منو</span></summary>'
            '<div class="sheet">' + groups + '<a class="out" href="/admin/logout">خروج از پنل</a></div></details>')


def _panel_page(title, active, body, script="", extra_css="", main_class="wrap"):
    return ('<!doctype html><html lang="fa" dir="rtl" data-look="glass"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            '<meta name="theme-color" content="#040405"><title>' + title + '</title>'
            '<link rel="preconnect" href="https://fonts.googleapis.com">'
            '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
            '<link href="' + PANEL_FONT_URL + '" rel="stylesheet">'
            + PANEL_LOOK_BOOT +
            '<style>' + PANEL_THEME_CSS + extra_css + '</style></head><body>'
            + PANEL_BG
            + (_panel_nav(active) if active else "")
            + '<main class="' + main_class + '">' + body + '</main>'
            '<script>' + PANEL_JS + script + '</script></body></html>')


LOGIN_CSS = r'''.login-wrap{min-height:100vh;display:grid;place-items:center;padding:24px 16px}
.panel{width:min(92vw,420px);padding:34px 28px 28px;border-radius:30px;text-align:center;animation:rise .7s var(--ease) both}
.logo-dot{width:46px;height:46px;margin:0 auto 14px;border-radius:50%;background:radial-gradient(circle at 35% 30%,#c4ffe6,#27d982 45%,#0b6b44);box-shadow:0 0 34px rgba(39,217,130,.45)}
.panel h1{font-size:22px;margin:0 0 8px;font-weight:800}
.panel .sub{color:var(--muted);font-size:13px;margin:0 0 22px;line-height:1.8}
.panel .field{text-align:right}
.panel input:not([type=checkbox]){max-width:none}
#submit{position:relative;margin-top:22px;width:100%;height:52px;border:0;border-radius:999px;background:linear-gradient(180deg,rgba(60,233,159,.96),rgba(19,168,103,.96));color:#04170e;font-size:15px;font-weight:800;cursor:pointer;box-shadow:inset 0 1px 0 rgba(255,255,255,.45),0 16px 34px rgba(19,168,103,.35);transition:width .42s var(--ease),border-radius .42s var(--ease),background .25s,box-shadow .25s;overflow:hidden}
#submit:hover{box-shadow:inset 0 1px 0 rgba(255,255,255,.5),0 18px 40px rgba(19,168,103,.45)}
#submit:active{transform:scale(.98)}
#submit .label{transition:opacity .15s}
#submit .tick{display:none;font-size:22px}
#submit.busy{width:54px;border-radius:50%;color:transparent;pointer-events:none}
#submit.busy:after{content:"";position:absolute;inset:14px;border:3px solid rgba(4,23,14,.28);border-top-color:#04170e;border-radius:50%;animation:spin .7s linear infinite}
#submit.success{width:54px;border-radius:50%;background:#27d982;color:#fff}
#submit.success .tick{display:inline}
#submit.success .label,#submit.busy .label{opacity:0}
#submit.error{background:linear-gradient(180deg,#ff7d8f,#d93a55);color:#fff;animation:shake .38s ease}
@keyframes spin{to{transform:rotate(360deg)}}
@keyframes shake{0%,100%{transform:translateX(0)}20%,60%{transform:translateX(7px)}40%,80%{transform:translateX(-7px)}}
#error{min-height:22px;margin-top:12px;color:#ff7b8c;font-size:12.5px}
.digit{position:fixed;z-index:5;pointer-events:none;color:#fff;font:700 15px ui-monospace,SFMono-Regular,monospace;text-shadow:0 0 12px #fff;animation:scatter 1.15s ease-out forwards}
@keyframes scatter{0%{opacity:0;transform:translate(0,0) scale(.5)}12%{opacity:1}100%{opacity:0;transform:translate(var(--dx),var(--dy)) rotate(var(--rot)) scale(1.2)}}'''
LOGIN_BODY = r'''<section class="panel">
<div class="logo-dot" aria-hidden="true"></div>
<h1>ورود به پنل مدیریت</h1>
<p class="sub">برای ادامه، اطلاعات حساب مدیر را وارد کن</p>
<form id="login">
<label class="field" for="username">نام کاربری</label>
<input id="username" autocomplete="username" placeholder="نام کاربری" required>
<label class="field" for="password">رمز عبور</label>
<input id="password" type="password" autocomplete="current-password" placeholder="رمز عبور" required>
<button id="submit" type="submit"><span class="label">ورود به پنل</span><span class="tick">✓</span></button>
<div id="error" role="alert"></div>
</form>
</section>'''
LOGIN_SCRIPT = r'''
const form=document.getElementById('login'),btn=document.getElementById('submit'),err=document.getElementById('error');let locked=false;
function numberBurst(){const rect=document.querySelector('.panel').getBoundingClientRect();for(let i=0;i<34;i++){const n=document.createElement('span');n.className='digit';n.textContent=String(Math.floor(Math.random()*10));n.style.left=(rect.left+rect.width/2+(Math.random()-.5)*100)+'px';n.style.top=(rect.top+rect.height/2+(Math.random()-.5)*65)+'px';n.style.setProperty('--dx',((Math.random()-.5)*440)+'px');n.style.setProperty('--dy',((Math.random()-.5)*360)+'px');n.style.setProperty('--rot',((Math.random()-.5)*300)+'deg');document.body.appendChild(n);setTimeout(()=>n.remove(),1250)}}
form.addEventListener('submit',async e=>{e.preventDefault();if(locked)return;locked=true;err.textContent='';btn.className='busy';btn.disabled=true;const controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),12000);try{const r=await fetch('/admin/login',{method:'POST',headers:{'Content-Type':'application/json'},credentials:'same-origin',signal:controller.signal,body:JSON.stringify({username:document.getElementById('username').value,password:document.getElementById('password').value})});let d={};try{d=await r.json()}catch(_){throw Error('پاسخ سرور قابل خواندن نیست؛ دوباره تلاش کن')}if(!r.ok||!d.ok)throw Error(d.error||'نام کاربری یا رمز عبور اشتباه است');btn.className='success';setTimeout(()=>location.reload(),720)}catch(e){btn.className='error';err.textContent=e.name==='AbortError'?'پاسخ سرور بیش از ۱۲ ثانیه طول کشید؛ دوباره تلاش کن':(e.message||'ارتباط با سرور برقرار نشد');numberBurst();setTimeout(()=>{btn.className='';btn.disabled=false;locked=false},1250)}finally{clearTimeout(timeout)}});
'''
LOGIN_HTML = _panel_page("ورود به پنل مدیریت", "", LOGIN_BODY, LOGIN_SCRIPT, LOGIN_CSS, "login-wrap")




OWNER_USERNAME = "admin"
PANEL_PERMISSIONS = {
    "view_stats": "مشاهده آمار و وضعیت گروه",
    "view_history": "مشاهده تاریخچه پیام‌ها",
    "view_deleted": "مشاهده پیام‌های حذف‌شده و ویرایش‌شده",
    "delete_messages": "حذف پیام از گروه",
    "view_members": "مشاهده اعضا",
    "manage_members": "سکوت، مسدودسازی و اخطار اعضا",
    "change_settings": "تغییر تنظیمات ربات",
    "view_activity": "مشاهده گزارش فعالیت پنل",
    "manage_users": "مدیریت کاربران و دسترسی پنل",
    "send_messages": "ارسال پیام دستی از پنل به گروه‌ها و کاربران",
}
ROLE_LABELS = {"owner": "مالک", "manager": "مدیر", "moderator": "ناظر", "viewer": "مشاهده‌گر"}
ROLE_PERMISSIONS = {
    "owner": set(PANEL_PERMISSIONS),
    "manager": set(PANEL_PERMISSIONS) - {"manage_users"},
    "moderator": {"view_stats", "view_history", "view_deleted", "delete_messages", "view_members", "manage_members"},
    "viewer": {"view_stats", "view_history", "view_members"},
}
ASSIGNABLE_ROLES = ("manager", "moderator", "viewer")
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,32}$")
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_FAILURES = 8
_login_failures = {}
_login_lock = threading.Lock()


def permissions_for(role):
    return set(ROLE_PERMISSIONS.get(role, set()))


def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if current_panel_role() is None:
            if request.path == "/admin":
                return LOGIN_HTML
            return jsonify({"ok": False, "error": "ابتدا وارد پنل شوید"}), 401
        return fn(*args, **kwargs)
    return wrapped


def permission_required(permission):
    def decorator(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            role = current_panel_role()
            if role is None:
                return jsonify({"ok": False, "error": "ابتدا وارد پنل شوید"}), 401
            if permission not in permissions_for(role):
                return jsonify({"ok": False, "error": "برای این بخش دسترسی نداری"}), 403
            return fn(*args, **kwargs)
        return wrapped
    return decorator


def login_is_blocked(username):
    now = time.time()
    with _login_lock:
        recent = [t for t in _login_failures.get(username, []) if now - t < LOGIN_WINDOW_SECONDS]
        if recent:
            _login_failures[username] = recent
        else:
            _login_failures.pop(username, None)
        return len(recent) >= LOGIN_MAX_FAILURES


def register_login_failure(username):
    with _login_lock:
        if len(_login_failures) > 5000:
            _login_failures.clear()
        _login_failures.setdefault(username, []).append(time.time())


def clear_login_failures(username):
    with _login_lock:
        _login_failures.pop(username, None)


register_message_routes(app, auth=permission_required("view_history"))


# ---------------------------------------------------------------------------
# Control panel settings. They are stored in the same database as the message
# history (PostgreSQL when DATABASE_URL is set, otherwise SQLite). The defaults keep
# the bot's current behaviour: normal replies stay off until an admin turns them on.
# ---------------------------------------------------------------------------
SETTING_DEFAULTS = {
    "replies_enabled": False,         # master switch for normal replies (FAQ answers, greeting)
    "group_replies_enabled": True,    # the bot may reply inside groups
    "private_replies_enabled": True,  # the bot may reply in private chats
    "dot_reply_enabled": True,        # reply ".." when someone sends a single "."
    "answer_threshold": 0.48,         # minimum similarity needed for an FAQ answer
    "lock_links": False, "lock_username": False, "lock_phone": False,
    "lock_forward": False, "lock_media": False, "lock_sticker": False,
    "lock_photo": False, "lock_video": False, "lock_voice": False, "lock_file": False, "lock_gif": False, "lock_music": False, "lock_english": False, "lock_reply": False, "lock_edit": False, "lock_number": False, "lock_hashtag": False, "lock_emoji": False, "lock_poll": False,
    "warn_limit": 3,                  # warnings before the penalty; 0 = no penalty
    "warn_action": "mute",            # "mute", "kick" or "ban"
    "mute_minutes": 10,
}
SETTINGS_CACHE_SECONDS = 5
_settings_cache = {"at": 0.0, "data": None}
_settings_lock = threading.RLock()


def _coerce_setting(key, value):
    if key == "warn_action":
        if value not in ("mute", "kick", "ban"):
            raise ValueError("مجازات انتخاب‌شده معتبر نیست")
        return value
    if key == "mute_minutes":
        if isinstance(value, bool) or int(value) != float(value) or not 1 <= int(value) <= 10080:
            raise ValueError("مدت سکوت باید از ۱ تا ۱۰۰۸۰ دقیقه باشد")
        return int(value)
    if key == "warn_limit":
        if isinstance(value, bool) or int(value) != float(value) or not 0 <= int(value) <= 20:
            raise ValueError("سقف اخطار باید عددی از ۰ تا ۲۰ باشد")
        return int(value)
    if key == "answer_threshold":
        if isinstance(value, bool):
            raise ValueError("عدد آستانهٔ پاسخ معتبر نیست")
        number = float(value)
        if not 0.3 <= number <= 0.9:
            raise ValueError("عدد آستانهٔ پاسخ باید بین ۰٫۳۰ و ۰٫۹۰ باشد")
        return round(number, 2)
    if not isinstance(value, bool):
        raise ValueError("مقدار این تنظیم باید روشن یا خاموش باشد")
    return value


def _settings_run(sql, params=(), fetch=False):
    """Runs one statement on PostgreSQL when it is configured, otherwise on SQLite."""
    with _settings_lock:
        if _mlog._use_pg():
            try:
                with _mlog._pg_connect() as conn:
                    cursor = conn.execute(sql, params)
                    return cursor.fetchall() if fetch else None
            except Exception as exc:
                log.warning("Settings: PostgreSQL call failed (%s); using SQLite instead.", type(exc).__name__)
        os.makedirs(os.path.dirname(_mlog._sqlite_path) or ".", exist_ok=True)
        conn = sqlite3.connect(_mlog._sqlite_path)
        try:
            cursor = conn.execute(sql.replace("%s", "?"), params)
            rows = cursor.fetchall() if fetch else None
            conn.commit()
            return rows
        finally:
            conn.close()


def _settings_init():
    _settings_run(
        "CREATE TABLE IF NOT EXISTS bot_settings ("
        "key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )


def get_settings(force=False):
    now = time.time()
    cached = _settings_cache["data"]
    if cached is not None and not force and now - _settings_cache["at"] < SETTINGS_CACHE_SECONDS:
        return dict(cached)
    data = dict(SETTING_DEFAULTS)
    try:
        for key, raw in _settings_run("SELECT key, value FROM bot_settings", fetch=True) or []:
            if key in SETTING_DEFAULTS:
                try:
                    data[key] = _coerce_setting(key, json.loads(raw))
                except (ValueError, TypeError):
                    log.warning("Ignoring an invalid stored value for setting %s", key)
    except Exception:
        log.exception("Could not read control panel settings; safe defaults are used.")
    _settings_cache["at"] = now
    _settings_cache["data"] = data
    return dict(data)


def save_settings(changes):
    clean = {}
    for key, value in changes.items():
        if key not in SETTING_DEFAULTS:
            raise KeyError(key)
        clean[key] = _coerce_setting(key, value)
    stamp = datetime.now(timezone.utc).isoformat()
    for key, value in clean.items():
        _settings_run(
            "INSERT INTO bot_settings (key, value, updated_at) VALUES (%s, %s, %s) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at",
            (key, json.dumps(value), stamp),
        )
    with _settings_lock:
        _settings_cache["data"] = None
    return get_settings(force=True)


def is_group_chat(chat_id):
    text = str(chat_id)
    return text in group_registry or text.startswith("g0")


def reply_allowed(chat_id, normal=False):
    settings = get_settings()
    if is_group_chat(chat_id):
        if not settings["group_replies_enabled"]:
            return False
    elif not settings["private_replies_enabled"]:
        return False
    return settings["replies_enabled"] if normal else True


def storage_status():
    if _mlog._use_pg():
        try:
            with _mlog._pg_connect() as conn:
                conn.execute("SELECT 1").fetchall()
            return {"kind": "postgresql", "persistent": True}
        except Exception:
            log.warning("DATABASE_URL is set but PostgreSQL is not reachable; SQLite is used.")
    return {"kind": "sqlite", "persistent": False}


try:
    _settings_init()
except Exception:
    log.exception("Could not prepare the control panel settings table; defaults will be used.")


def admin_page_required(fn):
    from functools import wraps

    @wraps(fn)
    def wrapped(*args, **kwargs):
        if current_panel_role() is None:
            return LOGIN_HTML
        return fn(*args, **kwargs)
    return wrapped


@app.post("/admin/login")
def admin_login():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username") or "").strip()[:64]
    password = str(data.get("password") or "")
    if login_is_blocked(username):
        log_panel_action("login_blocked", "too many failed attempts", username=username or "-", role="-")
        return jsonify({"ok": False, "error": "تلاش ناموفق زیاد بود؛ ۱۵ دقیقه بعد دوباره امتحان کن"}), 429
    role = None
    if username == OWNER_USERNAME and ADMIN_PASSWORD and hmac.compare_digest(
            password.encode("utf-8"), ADMIN_PASSWORD.encode("utf-8")):
        role = "owner"
    elif username and username != OWNER_USERNAME and password:
        try:
            user = panel_user_get(username)
        except Exception:
            log.exception("Could not read panel accounts during login.")
            user = None
        if user and not user["disabled"] and user["role"] in ASSIGNABLE_ROLES \
                and check_password_hash(user["password_hash"], password):
            role = user["role"]
    if role is None:
        register_login_failure(username)
        log_panel_action("login_failed", "", username=username or "-", role="-")
        return jsonify({"ok": False, "error": "نام کاربری یا رمز عبور اشتباه است"}), 401
    clear_login_failures(username)
    session.clear()
    session["admin_authenticated"] = True
    session["panel_user"] = OWNER_USERNAME if role == "owner" else username
    session["panel_role"] = role
    session.permanent = True
    log_panel_action("login", "", username=session["panel_user"], role=role)
    return jsonify({"ok": True})


# 50 everyday chat topics x 6 phrasings = 300 stored questions.
TOPICS = [
("سلام", "سلام! خوبی؟ چه خبر؟"),
("خوبی", "مرسی، خوبم! تو چطوری؟"),
("چه خبر", "سلامتی! این‌طرف خبر خاصی نیست، تو چه خبر؟"),
("چیکار میکنی", "فعلاً دارم باهات گپ می‌زنم! تو مشغول چی هستی؟"),
("حوصلم سر رفته", "یه گپ بزنیم؛ امروز چه اتفاق جالبی برات افتاده؟"),
("خداحافظ", "فعلاً! مراقب خودت باش، هر وقت خواستی برگرد گپ بزنیم."),
("شب بخیر", "شب تو هم بخیر؛ امیدوارم خواب راحتی داشته باشی."),
("صبح بخیر", "صبح تو هم بخیر! امیدوارم روز خوبی شروع کرده باشی."),
("روزت چطور بود", "امیدوارم خوب گذشته باشه! بهترین بخش امروزت چی بود؟"),
("امروز چیکار کردی", "روزت رو چطور گذروندی؟ اتفاق خاصی افتاد؟"),
("خسته ام", "یکم استراحت کن؛ لازم نیست همیشه با سرعت پیش بری."),
("خوشحالم", "چه خوب! چی باعث شده خوشحال باشی؟"),
("ناراحتم", "متأسفم که حالت خوب نیست. دوست داری درباره‌ش حرف بزنی؟"),
("عصبانی ام", "یه مکث کوتاه شاید کمک کنه. چی ناراحتت کرده؟"),
("استرس دارم", "آروم و مرحله‌به‌مرحله پیش برو. دوست داری بگی بابت چی استرس داری؟"),
("میترسم", "می‌فهمم؛ اگه دوست داری بگو چی نگرانت کرده تا با هم بررسی کنیم."),
("تنهایی", "می‌تونیم همین‌جا کمی گپ بزنیم. دوست داری درباره چی حرف بزنیم؟"),
("حوصله ندارم", "اشکالی نداره؛ شاید یه گفت‌وگوی کوتاه یا کمی استراحت حالت رو بهتر کنه."),
("بخندونم", "چرا برنامه‌نویس‌ها طبیعت رو دوست دارن؟ چون پر از باگ‌های طبیعی‌ـه!"),
("جوک بگو", "یه روزی صفر به هشت گفت: چه کمربند قشنگی بستی!"),
("یه سوال دارم", "بپرس، گوشم با توئه!"),
("نظرت چیه", "بگو درباره چی؛ سعی می‌کنم منصفانه نظرم رو بگم."),
("ممنون", "خواهش می‌کنم! هر وقت خواستی."),
("مرسی", "قابلی نداشت!"),
("ببخشید", "اشکالی نداره؛ بگو ببینم چی شده؟"),
("آفرین", "ممنون از لطفت!"),
("دمت گرم", "ممنون از محبتت؛ خوشحالم که به کارت اومد."),
("دوست دارم", "محبت داری! من اینجام که باهات گپ بزنم و کمک کنم."),
("اسم تو چیه", "من چت‌گوزم؛ ربات گپ‌زن این گروه!"),
("چند سالته", "من سن واقعی ندارم؛ یه ربات نرم‌افزاری‌ام."),
("اهل کجایی", "من جای زندگی ندارم؛ توی همین گروه کنارت هستم."),
("چه کارهایی بلدی", "فعلاً برای گپ روزمره، جواب‌های دوستانه و همراهی توی گفتگو ساخته شدم."),
("حرف بزن", "حتماً! از روزت بگو؛ امروز چیزی بوده که ذهنت رو مشغول کنه؟"),
("موضوع بده", "بیا درباره خاطره‌های بامزه، فیلم‌ها یا اتفاق‌های عجیب روزمره حرف بزنیم."),
("بازی کنیم", "پایه‌ام! بازی حدس کلمه: من به یه چیز فکر کردم که توی خونه پیدا می‌شه. حدس بزن!"),
("معما بگو", "چی همیشه جلو می‌ره ولی هیچ‌وقت راه نمی‌ره؟ زمان!"),
("موسیقی دوست داری", "من سلیقه شخصی ندارم، ولی می‌تونیم درباره سبک‌های موسیقی موردعلاقه‌ات حرف بزنیم."),
("فیلم چی ببینم", "اگه ژانر موردعلاقه‌ات رو بگی، چند پیشنهاد مناسب می‌دم."),
("غذا چی بخورم", "بستگی به سلیقه‌ات داره؛ غذای سبک دوست داری یا یه غذای حسابی؟"),
("گرسنمه", "یه خوراکی یا غذای ساده و مقوی انتخاب کن؛ چی توی خونه دارید؟"),
("خوابم میاد", "اگه وقت خوابه، استراحت کن؛ خواب کافی خیلی به تمرکز کمک می‌کنه."),
("امروز هوا چطوره", "من به وضعیت زنده هوا دسترسی ندارم؛ برنامه هواشناسی گوشیت دقیق‌تره."),
("آخر هفته چیکار کنم", "یه برنامه سبک بچین: کمی تفریح، دیدن دوست‌ها و زمانی برای استراحت."),
("کجا بریم", "بستگی به حال‌وهواتون داره؛ پارک، کافه خانوادگی یا یه پیاده‌روی می‌تونه خوب باشه."),
("حوصله درس ندارم", "از یه بخش کوتاه شروع کن و بعدش استراحت بده؛ شروع کوچیک معمولاً راحت‌تره."),
("امتحان دارم", "موفق باشی! مرور نکته‌ها و خواب کافی از شب‌بیداری بهتره."),
("کمکم میکنی", "حتماً؛ بگو دقیقاً چه کمکی لازم داری."),
("نمیدونم", "اشکالی نداره؛ می‌تونیم گزینه‌ها رو یکی‌یکی بررسی کنیم."),
("چی بگم", "هر چیزی که الان توی فکرت هست؛ حتی یه اتفاق ساده از امروز."),
("شوخی بلدی", "آره، ولی قول نمی‌دم همه‌شون خنده‌دار باشن!"),
("فعلا", "فعلاً! به امید گپ بعدی."),
("شب چیکار میکنی", "من همیشه آماده پاسخ‌دادنم؛ تو برای امشب چه برنامه‌ای داری؟"),
]
VARIANTS = [
    lambda q: q,
    lambda q: "یه سوال: " + q,
    lambda q: "میشه بگی " + q,
    lambda q: "راستی " + q,
    lambda q: "لطفا بگو " + q,
    lambda q: q + "؟",
]
FAQ = [(variant(q), answer) for q, answer in TOPICS for variant in VARIANTS]
assert len(FAQ) == len(TOPICS) * len(VARIANTS), "FAQ size does not match topic/variant configuration"

def normalize(value):
    value = str(value or "").lower().strip()
    value = value.replace("ي", "ی").replace("ك", "ک").replace("ۀ", "ه")
    value = re.sub(r"[\u064b-\u065f\u0670]", "", value)
    value = re.sub(r"[؟?!،,.:؛;ـ_()\[\]{}\"'~@#$%^&*+=|<>/\-]", " ", value)
    return re.sub(r"\s+", " ", value).strip()

NORMALIZED_FAQ = [(normalize(q), answer) for q, answer in FAQ]

def find_answer(question):
    q = normalize(question)
    if not q:
        return None
    threshold = get_settings()["answer_threshold"]
    best_score, best_answer = 0.0, None
    q_words = set(q.split())
    for stored, answer in NORMALIZED_FAQ:
        if q == stored:
            return answer
        words = set(stored.split())
        overlap = len(q_words & words) / max(1, len(q_words | words))
        similarity = SequenceMatcher(None, q, stored).ratio()
        score = max(overlap, similarity * 0.85)
        if score > best_score:
            best_score, best_answer = score, answer
    return best_answer if best_score >= threshold else None

PERSIAN_LETTER = "[\u0621-\u063a\u0641-\u064a\u067e\u0686\u0698\u06a9\u06af\u06cc]"


def styled(text):
    """The bot's chosen writing style («فونت»); the dot reply and links are not affected."""
    try:
        font = extra_get().get("font")
    except Exception:
        return text
    if font not in ("broken", "stretched") or len(text) > 1500:
        return text
    if font == "stretched":   # lengthen the last letter of every word
        text = re.sub("(%s)(?!%s)" % (PERSIAN_LETTER, PERSIAN_LETTER), lambda m: m.group(1) * 3, text)
    return re.sub("(?<=%s)(?=%s)" % (PERSIAN_LETTER, PERSIAN_LETTER), "\u200d\u200c", text)


def api(method, payload=None):
    if method == "sendMessage" and payload and payload.get("text") and not payload.get("metadata"):
        payload = {**payload, "text": styled(payload["text"])}
    if not TOKEN:
        raise RuntimeError("RUBIKA_BOT_TOKEN is not configured")

    # getUpdates is safe to repeat with the same offset. Retry temporary gateway
    # and network failures, but never blindly retry sendMessage (duplicate risk).
    retryable_statuses = {408, 425, 429, 500, 502, 503, 504}
    max_attempts = 5 if method == "getUpdates" else 1
    for attempt in range(max_attempts):
        try:
            response = requests.post(
                f"{BASE}/{method}", json=payload or {}, timeout=25,
                headers={"Content-Type": "application/json"}
            )
            if response.status_code >= 400:
                status_code = response.status_code
                if method == "getUpdates" and status_code in retryable_statuses and attempt + 1 < max_attempts:
                    delay = min(2 ** attempt, 12)
                    log.warning("Rubika getUpdates returned HTTP %s; retry %s/%s in %ss",
                                status_code, attempt + 1, max_attempts - 1, delay)
                    time.sleep(delay)
                    continue
                raise RuntimeError(f"Rubika HTTP {status_code} for {method}")
            data = response.json()
            if data.get("status") != "OK":
                raise RuntimeError(f"Rubika API error: {data.get('status_det', data.get('status'))}")
            return data.get("data") or {}
        except (requests.Timeout, requests.ConnectionError) as exc:
            if method != "getUpdates" or attempt + 1 >= max_attempts:
                raise RuntimeError(f"Rubika connection error for {method}: {type(exc).__name__}") from None
            delay = min(2 ** attempt, 12)
            log.warning("Rubika getUpdates network error; retry %s/%s in %ss",
                        attempt + 1, max_attempts - 1, delay)
            time.sleep(delay)
    raise RuntimeError(f"Rubika {method} failed after retries")

# ---------------------------------------------------------------------------
# Dashboard data. Every inbound message and every bot reply is recorded in the
# chat_activity table. The counters below live in memory and restart with the service.
# ---------------------------------------------------------------------------
TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30))
bot_runtime = {"started_at": time.time(), "updates_seen": 0, "last_update_at": 0.0, "replies_sent": 0}


def _chat_activity_init():
    _settings_run(
        "CREATE TABLE IF NOT EXISTS chat_activity ("
        "id TEXT PRIMARY KEY, created_at TEXT NOT NULL, chat_id TEXT NOT NULL, "
        "chat_type TEXT NOT NULL, chat_title TEXT NOT NULL, direction TEXT NOT NULL, "
        "sender_id TEXT NOT NULL, sender_name TEXT NOT NULL, kind TEXT NOT NULL)"
    )
    _settings_run("CREATE INDEX IF NOT EXISTS chat_activity_time ON chat_activity (created_at)")


try:
    _chat_activity_init()
except Exception:
    log.exception("Could not prepare the chat activity table.")


def message_kind(msg, text):
    if text:
        return "text"
    inline = msg.get("file_inline") if isinstance(msg, dict) else None
    if isinstance(inline, dict):
        media = str(inline.get("type") or "").strip().lower()
        if media:
            return media[:20]
    return "other"


def record_chat_activity(chat_id, direction, sender_id, sender_name, kind):
    try:
        chat = str(chat_id)
        group = is_group_chat(chat)
        title = str(group_registry.get(chat, {}).get("title") or "") if group else ""
        _settings_run(
            "INSERT INTO chat_activity (id, created_at, chat_id, chat_type, chat_title, direction, "
            "sender_id, sender_name, kind) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (uuid.uuid4().hex, datetime.now(timezone.utc).isoformat(), chat,
             "group" if group else "private", title[:120], direction,
             str(sender_id)[:64], str(sender_name)[:120], str(kind)[:20]))
    except Exception:
        log.exception("Could not record chat activity.")


def _iso_ms(value):
    try:
        return datetime.fromisoformat(str(value)).astimezone(timezone.utc).isoformat(timespec="milliseconds")
    except (TypeError, ValueError):
        return ""


def dashboard_summary():
    now_utc = datetime.now(timezone.utc)
    today = now_utc.astimezone(TEHRAN_TZ).date()
    since_30 = (now_utc - timedelta(days=30)).isoformat()
    rows = _settings_run(
        "SELECT created_at, chat_id, chat_type, chat_title, direction, sender_id, sender_name, kind "
        "FROM chat_activity WHERE created_at >= %s",
        (since_30,), fetch=True) or []
    day_list = [today - timedelta(days=offset) for offset in range(13, -1, -1)]
    per_day = {d.isoformat(): {"group_in": 0, "private_in": 0, "bot_out": 0} for d in day_list}
    overview = {"inbound_30d": 0, "outbound_30d": 0, "inbound_today": 0, "outbound_today": 0}
    senders, groups, kinds, private_chats = {}, {}, {}, set()
    for (created_at, chat_id, chat_type, chat_title, direction,
         sender_id, sender_name, kind) in rows:
        try:
            stamped = datetime.fromisoformat(created_at)
        except (TypeError, ValueError):
            continue
        local_day = stamped.astimezone(TEHRAN_TZ).date()
        is_today = local_day == today
        if direction == "in":
            overview["inbound_30d"] += 1
            overview["inbound_today"] += int(is_today)
            person = senders.setdefault(sender_id, {"name": sender_name, "count": 0})
            person["count"] += 1
            person["name"] = sender_name or person["name"]
            kinds[kind] = kinds.get(kind, 0) + 1
            if chat_type == "group":
                entry = groups.setdefault(chat_id, {"chat_id": chat_id, "title": chat_title,
                                                    "messages": 0, "last_at": created_at})
                entry["messages"] += 1
                entry["title"] = chat_title or entry["title"]
                if created_at > entry["last_at"]:
                    entry["last_at"] = created_at
            else:
                private_chats.add(chat_id)
        else:
            overview["outbound_30d"] += 1
            overview["outbound_today"] += int(is_today)
        bucket = per_day.get(local_day.isoformat())
        if bucket is not None:
            if direction != "in":
                bucket["bot_out"] += 1
            elif chat_type == "group":
                bucket["group_in"] += 1
            else:
                bucket["private_in"] += 1
    known = _settings_run("SELECT COUNT(DISTINCT chat_id) FROM chat_activity WHERE chat_type = %s",
                          ("group",), fetch=True) or [(0,)]
    overview["groups_known"] = int(known[0][0] or 0)
    overview["groups_30d"] = len(groups)
    overview["users_30d"] = len(senders)
    overview["private_chats_30d"] = len(private_chats)
    top_users = sorted(senders.values(), key=lambda p: p["count"], reverse=True)[:10]
    group_rows = sorted(groups.values(), key=lambda g: g["messages"], reverse=True)[:20]
    for g in group_rows:
        g["last_at"] = _iso_ms(g["last_at"])
    kind_rows = sorted(({"kind": k, "count": v} for k, v in kinds.items()),
                       key=lambda x: x["count"], reverse=True)
    last_update = bot_runtime["last_update_at"]
    return {
        "ok": True,
        "generated_at": _iso_ms(now_utc.isoformat()),
        "storage": storage_status(),
        "overview": overview,
        "days": [dict(date=d, **per_day[d]) for d in per_day],
        "kinds": kind_rows,
        "top_users": top_users,
        "groups": group_rows,
        "bot": {
            "started_at": _iso_ms(datetime.fromtimestamp(bot_runtime["started_at"], timezone.utc).isoformat()),
            "uptime_seconds": int(time.time() - bot_runtime["started_at"]),
            "updates_seen": bot_runtime["updates_seen"],
            "replies_sent": bot_runtime["replies_sent"],
            "last_update_at": (_iso_ms(datetime.fromtimestamp(last_update, timezone.utc).isoformat())
                               if last_update else ""),
        },
    }


def send_text(chat_id, text, reply_to=None):
    # The two-dot acknowledgement is checked in handle_update. Every other reply needs the
    # "replies enabled" switch and an allowed chat type (control panel settings).
    if text != "..":
        if not reply_allowed(chat_id, normal=True):
            log.info("Outgoing message suppressed by control panel settings (replies are off).")
            return {}
    payload = {"chat_id": str(chat_id), "text": str(text)}
    if reply_to:
        payload["reply_to_message_id"] = str(reply_to)
    result = api("sendMessage", payload)
    bot_runtime["replies_sent"] += 1
    record_chat_activity(chat_id, "out", "bot", "بات", "text")
    return result

def fetch_chat_metadata(chat_id):
    """Ask Rubika for authoritative chat metadata instead of guessing from chat_id."""
    now = time.time()
    cached = chat_metadata_cache.get(str(chat_id))
    if cached and now - cached.get("checked_at", 0) < 300:
        return cached
    info = {}
    try:
        data = api("getChat", {"chat_id": str(chat_id)})
        candidate = data.get("chat") if isinstance(data, dict) else None
        info = candidate if isinstance(candidate, dict) else (data if isinstance(data, dict) else {})
    except Exception as exc:
        log.warning("getChat failed for chat prefix %s: %s", str(chat_id)[:4], exc)
    result = {
        "chat_type": str(info.get("chat_type") or info.get("type") or "").lower(),
        "title": str(info.get("title") or info.get("chat_title") or info.get("group_title") or "").strip(),
        "first_name": str(info.get("first_name") or "").strip(),
        "last_name": str(info.get("last_name") or "").strip(),
        "username": str(info.get("username") or "").strip(),
        "checked_at": now,
    }
    chat_metadata_cache[str(chat_id)] = result
    return result


def record_group_if_present(update, msg, chat_id):
    chat = msg.get("chat") or update.get("chat") or {}
    if not isinstance(chat, dict):
        chat = {}
    local_type = str(
        msg.get("chat_type") or update.get("chat_type") or
        chat.get("chat_type") or chat.get("type") or ""
    ).lower()
    local_title = str(
        chat.get("title") or chat.get("chat_title") or chat.get("group_title") or
        msg.get("chat_title") or update.get("chat_title") or ""
    ).strip()

    # Rubika group chat IDs use the documented g0 prefix. Prefer this
    # authoritative identifier so logging does not depend on getChat access.
    chat_id_text = str(chat_id)
    normalized_type = local_type.replace("_", "").replace("-", "").replace(" ", "")
    is_group = normalized_type in (
        "group", "supergroup", "groupchat", "supergroupchat"
    ) or chat_id_text.startswith("g0")

    title = local_title
    if not is_group and chat_id_text.startswith("g0"):
        is_group = True
    if not is_group and normalized_type in ("", "user", "bot"):
        # Private chats must never be treated as groups.
        if chat_id_text.startswith(("b0", "u0")):
            return None
        metadata = fetch_chat_metadata(chat_id_text)
        metadata_type = str(metadata.get("chat_type") or "").lower()
        metadata_type = metadata_type.replace("_", "").replace("-", "").replace(" ", "")
        is_group = metadata_type in ("group", "supergroup", "groupchat", "supergroupchat")
        title = title or metadata.get("title", "")

    if not is_group:
        log.info(
            "Chat is not a group: chat_type=%s chat_id_prefix=%s",
            local_type, chat_id_text[:4]
        )
        return None

    if not title:
        title = "گروه بدون نام · " + chat_id_text[-6:]
    now = int(time.time())
    previous = group_registry.get(str(chat_id), {})
    group_registry[str(chat_id)] = {
        "chat_id": str(chat_id),
        "title": title,
        "first_seen": previous.get("first_seen", now),
        "last_seen": now,
        "messages_seen": previous.get("messages_seen", 0) + (1 if msg else 0)
    }
    return group_registry[str(chat_id)]


def save_group(chat_id):
    info = group_registry.get(str(chat_id))
    if not info:
        return
    try:
        _settings_run("INSERT INTO guard_groups (chat_id, data) VALUES (%s, %s) "
                      "ON CONFLICT (chat_id) DO UPDATE SET data = EXCLUDED.data",
                      (str(chat_id), json.dumps(info, ensure_ascii=False, default=str)))
    except Exception:
        log.exception("Could not save a group.")


def load_groups():
    """Restores saved groups, plus any group that is only known from older records."""
    _settings_run("CREATE TABLE IF NOT EXISTS guard_groups (chat_id TEXT PRIMARY KEY, data TEXT NOT NULL)")
    for chat, data in _settings_run("SELECT chat_id, data FROM guard_groups", fetch=True) or []:
        group_registry[chat] = json.loads(data)
    for table in ("guard_members", "guard_owner", "chat_activity"):
        for (chat,) in _settings_run("SELECT DISTINCT chat_id FROM " + table, fetch=True) or []:
            if str(chat).startswith("g0") and chat not in group_registry:
                group_registry[chat] = {"chat_id": chat, "title": "", "last_seen": 0}


def group_label(chat):
    title = str(group_registry.get(chat, {}).get("title") or "")
    return title or "گروه …" + str(chat)[-6:]


def record_group_message(update, msg, chat_id, group_info):
    """Keep a bounded in-memory log for the authenticated admin dashboard."""
    message_id = str(msg.get("message_id") or "")
    if message_id and message_id in seen_message_ids:
        return
    sender = msg.get("sender") or update.get("sender") or {}
    if not isinstance(sender, dict):
        sender = {}
    sender_id = str(msg.get("sender_id") or sender.get("user_id") or sender.get("id") or "")
    sender_name = (
        sender.get("name") or sender.get("first_name") or sender.get("username") or
        sender.get("user_name") or msg.get("sender_name") or msg.get("author_name") or ""
    )
    last_name = sender.get("last_name") or ""
    if last_name and sender_name:
        sender_name = f"{sender_name} {last_name}"
    elif not sender_name:
        sender_name = sender_id or "کاربر ناشناس"
    raw_time = msg.get("time") or update.get("update_time") or int(time.time())
    try:
        message_time = int(raw_time)
    except (TypeError, ValueError):
        message_time = int(time.time())
    entry = {
        "message_id": message_id,
        "chat_id": str(chat_id),
        "group_title": group_info.get("title", "گروه بدون نام"),
        "sender_name": str(sender_name),
        "sender_id": sender_id,
        "text": str(msg.get("text") or ""),
        "time": message_time,
    }
    message_log.insert(0, entry)
    if message_id:
        seen_message_ids.add(message_id)
    if len(message_log) > MAX_MESSAGE_LOG:
        removed = message_log.pop()
        if removed.get("message_id"):
            seen_message_ids.discard(removed["message_id"])


# ---------------------------------------------------------------------------
# Group guard: ownership, members, locks and warnings
# ---------------------------------------------------------------------------
def _guard_init():
    _settings_run("CREATE TABLE IF NOT EXISTS guard_owner ("
                  "chat_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, created_at TEXT NOT NULL)")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_members ("
                  "chat_id TEXT NOT NULL, user_id TEXT NOT NULL, name TEXT NOT NULL, "
                  "messages INTEGER NOT NULL DEFAULT 0, warnings INTEGER NOT NULL DEFAULT 0, "
                  "banned INTEGER NOT NULL DEFAULT 0, exempt INTEGER NOT NULL DEFAULT 0, "
                  "last_seen TEXT NOT NULL, PRIMARY KEY (chat_id, user_id))")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_mutes (chat_id TEXT NOT NULL, user_id TEXT NOT NULL, "
                  "until_ts BIGINT NOT NULL, PRIMARY KEY (chat_id, user_id))")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_msgs (chat_id TEXT NOT NULL, message_id TEXT NOT NULL, "
                  "user_id TEXT NOT NULL, ts BIGINT NOT NULL, PRIMARY KEY (chat_id, message_id))")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_words (word TEXT PRIMARY KEY)")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_history (ts BIGINT, name TEXT, body TEXT)")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_chatlog (ts BIGINT, chat_id TEXT, message_id TEXT, "
                  "user_id TEXT, name TEXT, body TEXT, reply_to TEXT, from_bot INTEGER)")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_names (user_id TEXT PRIMARY KEY, name TEXT NOT NULL)")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_admins (chat_id TEXT, user_id TEXT, PRIMARY KEY (chat_id, user_id))")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_reports (ts BIGINT, chat_id TEXT, reporter TEXT, target TEXT, body TEXT)")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_scores (chat_id TEXT, user_id TEXT, name TEXT, "
                  "points INTEGER NOT NULL, PRIMARY KEY (chat_id, user_id))")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_photos (kind TEXT, file_id TEXT, PRIMARY KEY (kind, file_id))")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_affection (chat_id TEXT, sender TEXT, target TEXT, "
                  "total INTEGER NOT NULL, PRIMARY KEY (chat_id, sender, target))")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_optout (user_id TEXT PRIMARY KEY)")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_closed (chat_id TEXT PRIMARY KEY, until_ts BIGINT NOT NULL)")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_texts (chat_id TEXT, name TEXT, value TEXT, PRIMARY KEY (chat_id, name))")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_timers (name TEXT PRIMARY KEY, value TEXT, until_ts BIGINT)")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_extra (id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
    _settings_run("CREATE TABLE IF NOT EXISTS guard_deleted (ts BIGINT, chat_id TEXT, name TEXT, body TEXT, reason TEXT)")


try:
    _guard_init()
except Exception:
    log.exception("Could not prepare the group guard tables.")

LINK_PATTERN = re.compile(
    r"(https?://|www\.|\b(?:t\.me|rubika\.ir)\b|\b[a-z0-9-]+\.(?:ir|com|net|org|me|info|xyz)\b)", re.I)
PHONE_PATTERN = re.compile(r"(?<!\d)(?:\+98|0098|0)9\d{9}(?!\d)")
OWN_BOT_USERNAME = os.getenv("BOT_USERNAME", "Chat_gooz_bot").lower()


def lock_violation(msg, text):
    """Returns the Persian name of the lock this message breaks, or None."""
    settings = get_settings()
    plain = text.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    spaced = " %s " % normalize(text)
    if any(" %s " % row[0] in spaced for row in _settings_run("SELECT word FROM guard_words", fetch=True) or []):
        return "کلمه نامناسب"
    if settings["lock_forward"] and (msg.get("forwarded_from") or msg.get("forwarded_no_link")):
        return "فوروارد"
    if settings["lock_links"] and LINK_PATTERN.search(plain):
        return "لینک"
    if settings["lock_username"] and any(
            name.lower() != OWN_BOT_USERNAME for name in re.findall(r"@([A-Za-z0-9_]{3,})", plain)):
        return "آیدی"
    if settings["lock_phone"] and PHONE_PATTERN.search(plain):
        return "شماره تلفن"
    attached = msg.get("file") or msg.get("file_inline")
    if attached:
        ext = str(attached.get("file_name") or "").rsplit(".", 1)[-1].lower()
        kind = {"jpg": "photo", "jpeg": "photo", "png": "photo", "webp": "photo", "mp4": "video", "mov": "video",
                "mkv": "video", "ogg": "voice", "oga": "voice", "mp3": "music", "m4a": "music",
                "gif": "gif"}.get(ext, "file")
        if settings["lock_" + kind]:
            return {"photo": "عکس", "video": "ویدیو", "voice": "ویس", "music": "آهنگ", "gif": "گیف",
                    "file": "فایل"}[kind]
    checks = (("english", "متن انگلیسی", re.search(r"[A-Za-z]{2,}", re.sub(r"@\w+", "", text))),
              ("reply", "ریپلای", msg.get("reply_to_message_id")), ("edit", "ویرایش", msg.get("_edited")),
              ("number", "عدد", re.search(r"\d", plain)), ("hashtag", "هشتگ", "#" in text),
              ("emoji", "ایموجی", re.search("[\U0001F300-\U0001FAFF\u2600-\u27BF]", text)),
              ("poll", "نظرسنجی", msg.get("poll")))
    for key, label, found in checks:
        if settings["lock_" + key] and found:
            return label
    if settings["lock_sticker"] and msg.get("sticker"):
        return "استیکر"
    if settings["lock_media"] and (msg.get("file") or msg.get("file_inline")):
        return "عکس و فایل"
    return None


def guard_owner_of(chat_id):
    rows = _settings_run("SELECT user_id FROM guard_owner WHERE chat_id = %s", (str(chat_id),), fetch=True)
    return rows[0][0] if rows else None


def chat_log(chat, message_id, user, name, body, reply_to="", from_bot=0):
    try:
        _settings_run("INSERT INTO guard_chatlog (ts, chat_id, message_id, user_id, name, body, reply_to, from_bot) "
                      "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                      (int(time.time()), str(chat), str(message_id or ""), str(user), str(name)[:80],
                       str(body)[:1000], str(reply_to or ""), from_bot))
        _settings_run("DELETE FROM guard_chatlog WHERE ts < %s", (int(time.time()) - 30 * 86400,))
    except Exception:
        log.exception("Could not store a chat message.")


def _guard_say(chat_id, text, reply_to=None, remember=False):
    # Guard notices do not depend on the FAQ reply switch, only on "replies in groups".
    if not get_settings()["group_replies_enabled"]:
        return
    payload = {"chat_id": str(chat_id), "text": text}
    if reply_to:
        payload["reply_to_message_id"] = str(reply_to)
    try:
        result = api("sendMessage", payload) or {}
        data = result.get("data") if isinstance(result.get("data"), dict) else result
        chat_log(chat_id, data.get("message_id"), "bot", "چت گوز", text, reply_to, 1)
        if remember and data.get("message_id"):
            _bot_messages[(str(chat_id), str(data["message_id"]))] = text
            while len(_bot_messages) > 500:
                _bot_messages.pop(next(iter(_bot_messages)))
    except Exception:
        log.exception("Could not send a guard notice.")


def _guard_member(chat, user):
    rows = _settings_run("SELECT warnings, exempt, name FROM guard_members WHERE chat_id = %s AND user_id = %s",
                         (chat, user), fetch=True)
    return rows[0] if rows else (0, 0, user)


def _guard_mute(chat, user, minutes):
    _settings_run("INSERT INTO guard_mutes (chat_id, user_id, until_ts) VALUES (%s, %s, %s) "
                  "ON CONFLICT (chat_id, user_id) DO UPDATE SET until_ts = EXCLUDED.until_ts",
                  (chat, user, int(time.time()) + minutes * 60))


def _guard_warn(chat, user, why):
    warnings, _, name = _guard_member(chat, user)
    warnings += 1
    limit = get_settings()["warn_limit"]
    notice = "⚠️ %s: %s اخطار %s" % (name, why, warnings)
    if limit:
        notice += " از %s" % limit
    if limit and warnings >= limit:
        action = get_settings()["warn_action"]
        try:
            if action == "mute":
                minutes = get_settings()["mute_minutes"]
                _settings_run("INSERT INTO guard_mutes (chat_id, user_id, until_ts) VALUES (%s, %s, %s) "
                              "ON CONFLICT (chat_id, user_id) DO UPDATE SET until_ts = EXCLUDED.until_ts",
                              (chat, user, int(time.time()) + minutes * 60))
                notice += "\n🔇 کاربر %s دقیقه سکوت شد." % minutes
            else:
                api("banChatMember", {"chat_id": chat, "user_id": user})
                if action == "kick":
                    # Kick = ban and lift it right away, so the person may join again.
                    api("unbanChatMember", {"chat_id": chat, "user_id": user})
                    notice += "\n🚪 کاربر اخراج شد."
                else:
                    _settings_run("UPDATE guard_members SET banned = 1 WHERE chat_id = %s AND user_id = %s",
                                  (chat, user))
                    notice += "\n⛔ کاربر مسدود شد."
            warnings = 0
        except Exception:
            log.exception("Could not apply the warning penalty.")
    _settings_run("UPDATE guard_members SET warnings = %s WHERE chat_id = %s AND user_id = %s",
                  (warnings, chat, user))
    _guard_say(chat, notice)


EXTRA_DEFAULTS = {"welcome": "", "rules": "", "replies": "", "night_from": "", "night_to": "", "flood": 0, "mood": "fun", "persona": "", "font": ""}
FUN = {"فال": ["امروز خبر خوبی می‌شنوی.", "کمی صبر کن؛ کارت درست می‌شود.", "یک دوست قدیمی یادت می‌کند."],
       "جوک": ["به ساعت گفتم عجله نکن، گفت دست خودم نیست، عقربه‌هام می‌دوند.",
               "معلم: چرا دیر آمدی؟ شاگرد: تابلو گفته بود آهسته، مدرسه!"]}
_flood_times = {}


def extra_get():
    rows = _settings_run("SELECT data FROM guard_extra WHERE id = 1", fetch=True)
    return {**EXTRA_DEFAULTS, **(json.loads(rows[0][0]) if rows else {})}


def guard_delete(chat, message_id, name, text, reason):
    api("deleteMessage", {"chat_id": chat, "message_id": str(message_id)})
    _settings_run("INSERT INTO guard_deleted (ts, chat_id, name, body, reason) VALUES (%s, %s, %s, %s, %s)",
                  (int(time.time()), chat, str(name), str(text)[:300], reason))


def night_now(cfg, hour):
    if cfg["night_from"] == "" or cfg["night_to"] == "":
        return False
    start, end = int(cfg["night_from"]), int(cfg["night_to"])
    return start <= hour < end if start < end else (start != end and (hour >= start or hour < end))


AI_DAILY_LIMIT = 100
_ai_usage = {"day": "", "count": 0}
_ai_memory = {}      # (chat, user) -> (time, last messages); lost on restart
_bot_messages = {}   # (chat, message_id) -> text of an AI answer
_chat_files = {}     # (chat, message_id) -> file_id, so a reply to a photo can be analysed


def rubika_image(file_id):
    """Downloads a Rubika file and returns it as a data URL, or None when it is not a small image."""
    try:
        result = api("getFile", {"file_id": str(file_id)}) or {}
        data = result.get("data") if isinstance(result.get("data"), dict) else result
        response = requests.get(data["download_url"], timeout=20, stream=True)
        response.raise_for_status()
        raw = b""
        for part in response.iter_content(65536):
            raw += part
            if len(raw) > 3_000_000:
                return None
    except Exception as exc:
        log.warning("Photo download failed: %s", type(exc).__name__)
        return None
    for magic, kind in ((b"\xff\xd8\xff", "jpeg"), (b"\x89PNG", "png"), (b"RIFF", "webp")):
        if raw.startswith(magic) and (kind != "webp" or raw[8:12] == b"WEBP"):
            return "data:image/%s;base64,%s" % (kind, base64.b64encode(raw).decode())
    return None
MOODS = {
    "fun": "",
    "polite": "این بار به جای شوخی، مودب، آرام و دقیق جواب بده.",
    "fight": "حالت دعوایی نمایشی داری: غرغرو، حاضرجواب و طلبکار باش و کل‌کل کن، ولی بدون فحش و تحقیر.",
    "random": "",
}


def mood_prompt():
    cfg = extra_get()
    mood = cfg["mood"]
    if mood == "random" and uuid.uuid4().int % 5 == 0:   # "suddenly quarrelsome", about 1 in 5
        mood = "fight"
    extra = MOODS.get(mood, "")
    if cfg["persona"]:
        extra += " توضیح مالک درباره شخصیت تو (قانون‌های بالا همچنان برقرارند): " + cfg["persona"]
    return extra


def ai_question(text):
    """The text after «چت گوز» (bot mention ignored), or None when the message is not for the AI."""
    plain = re.sub(r"@[A-Za-z0-9_]+", "", text).strip()
    match = re.match(r"^\s*چت[\s\u200c]*گوز(?![\w])[\s،,:!؟?]*(.*)$", plain, re.S)
    return match.group(1).strip() if match else None


def ai_answer(question, history=(), image=None, search=False):
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        return None
    today = datetime.now(timezone.utc).date().isoformat()
    if _ai_usage["day"] != today:
        _ai_usage.update(day=today, count=0)
    if _ai_usage["count"] >= AI_DAILY_LIMIT:
        return "سهمیه امروز هوش مصنوعی تمام شده؛ فردا دوباره امتحان کنید."
    _ai_usage["count"] += 1
    content = question[:1500]
    options = {"model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")}
    if image:
        options = {"model": os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b"), "reasoning_effort": "none"}
        content = [{"type": "text", "text": content}, {"type": "image_url", "image_url": {"url": image}}]
    elif search:
        options["tools"] = [{"type": "browser_search"}]
    try:
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions", timeout=60 if search or image else 20,
            headers={"Authorization": "Bearer " + key},
            json={**options, "max_completion_tokens": 2000 if search else 1000, "temperature": 0.9,
                  "messages": [
                      {"role": "system", "content":
                       "تو «چت گوز» هستی، رفیق شوخ و بامزه‌ی یک گروه در روبیکا. "
                       "خیلی خودمانی و محاوره‌ای فارسی حرف بزن، نه رسمی و کتابی. شوخی کن، تیکه‌ی دوستانه بنداز "
                       "و ایموجی به کار ببر. شخصیت و احساس داشته باش: ذوق کن، تعجب کن، ناز کن یا دلخور نمایشی شو. "
                       "جواب‌ها کوتاه باشند (یک تا سه جمله) ولی درست و به‌دردبخور. "
                       "فحش، تحقیر و شوخی جنسی، قومی یا مذهبی ممنوع. اگر کسی ناراحت یا در خطر بود، "
                       "شوخی را کنار بگذار و مهربان و جدی باش. اگر جدی پرسیدند آدمی یا ربات، بگو ربات هستی."},
                      *([{"role": "system", "content": mood}] if (mood := mood_prompt().strip()) else []),
                      *history,
                      {"role": "user", "content": content}]})
        response.raise_for_status()
        answer = (response.json()["choices"][0]["message"].get("content") or "")
        answer = re.sub(r"<think>.*?</think>|【[^】]*】", "", answer, flags=re.S).strip()
    except Exception as exc:
        log.warning("AI request failed: %s", type(exc).__name__ + " " + str(exc)[:150])
        return "الان نتوانستم جواب بدهم؛ کمی بعد دوباره امتحان کنید."
    return answer[:3000] or None


HELP_TEXT = ("📖 راهنما\nچت گوز … ← گفتگو\nچت گوز سرچ … ← جستجو\nریپلای روی ویس: چت گوز متن\n"
             "مسابقه ← سؤال\nامتیازها ← جدول\nریپلای + گزارش ← خبر به مدیر\nقوانین، فال\nسرگرمی ← لیست سرگرمی‌ها")
QUIZ = [("پایتخت ژاپن کجاست؟", "توکیو"), ("بزرگ‌ترین سیاره منظومه شمسی؟", "مشتری"),
        ("حاصل ۷ ضربدر ۸؟", "56"), ("شاعر شاهنامه کیست؟", "فردوسی"), ("سریع‌ترین حیوان خشکی؟", "یوزپلنگ"),
        ("پایتخت ایتالیا کجاست؟", "رم"), ("یک سال کبیسه چند روز است؟", "366")]
_quiz = {}


def guard_games(chat, word, message_id, user, name, replied):
    if word == "راهنما":
        _guard_say(chat, HELP_TEXT, message_id)
    elif word == "گزارش" and replied:
        rows = _settings_run("SELECT name, body FROM guard_chatlog WHERE chat_id = %s AND message_id = %s",
                             (chat, replied), fetch=True)
        target, body = rows[0] if rows else ("نامشخص", "پیام قدیمی")
        _settings_run("INSERT INTO guard_reports (ts, chat_id, reporter, target, body) VALUES (%s, %s, %s, %s, %s)",
                      (int(time.time()), chat, str(name), target, body[:300]))
        _guard_say(chat, "🚩 گزارش ثبت شد و مدیر در پنل می‌بیند.", message_id)
    elif word == "مسابقه":
        if chat not in _quiz:
            _quiz[chat] = QUIZ[uuid.uuid4().int % len(QUIZ)]
        _guard_say(chat, "❓ " + _quiz[chat][0], message_id)
    elif word == "امتیازها":
        rows = _settings_run("SELECT name, points FROM guard_scores WHERE chat_id = %s ORDER BY points DESC LIMIT 10",
                             (chat,), fetch=True) or []
        _guard_say(chat, "🏆 امتیازها\n" + ("\n".join("%s: %s" % (r[0], r[1]) for r in rows) or "هنوز امتیازی نیست."),
                   message_id)
    elif chat in _quiz and word.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")) == normalize(_quiz[chat][1]):
        del _quiz[chat]
        _settings_run("INSERT INTO guard_scores (chat_id, user_id, name, points) VALUES (%s, %s, %s, 1) "
                      "ON CONFLICT (chat_id, user_id) DO UPDATE SET points = guard_scores.points + 1, "
                      "name = EXCLUDED.name", (chat, user, str(name)[:80]))
        _guard_say(chat, "🎉 آفرین %s! یک امتیاز گرفتی." % name, message_id)
    else:
        return False
    return True


def transcribe(file_id):
    """Speech to text for a Rubika voice file (up to 5 MB)."""
    try:
        result = api("getFile", {"file_id": str(file_id)}) or {}
        data = result.get("data") if isinstance(result.get("data"), dict) else result
        audio = requests.get(data["download_url"], timeout=20)
        audio.raise_for_status()
        if len(audio.content) > 5_000_000:
            return None
        response = requests.post(
            "https://api.groq.com/openai/v1/audio/transcriptions", timeout=60,
            headers={"Authorization": "Bearer " + os.getenv("GROQ_API_KEY", "").strip()},
            data={"model": os.getenv("GROQ_AUDIO_MODEL", "whisper-large-v3-turbo"), "language": "fa"},
            files={"file": ("voice.ogg", audio.content)})
        response.raise_for_status()
        return (response.json().get("text") or "").strip()[:3000]
    except Exception as exc:
        log.warning("Transcription failed: %s", type(exc).__name__ + " " + str(exc)[:150])
        return None


def is_guard_admin(chat, user):
    return bool(_settings_run("SELECT 1 FROM guard_admins WHERE chat_id = %s AND user_id = %s", (chat, user), fetch=True))


CHALLENGES = """با کی برای همیشه خدافظی کردی؟
از ارتفاع می‌ترسی یا دریا؟
آخرین بار کی از ته دل خندیدی؟
اولین عشقت هنوز یادته؟
دلت برای کی تنگ شده؟
آخرین دروغی که گفتی چی بود؟
از تنهایی می‌ترسی یا تاریکی؟
شب‌بیداری یا سحرخیز؟
پول یا آرامش؟
آخرین بار برای چی گریه کردی؟
اگه برگردی عقب چی رو عوض می‌کنی؟
کی تو این گروه بیشتر می‌خندونتت؟
بزرگ‌ترین ترست چیه؟
قهر می‌کنی یا حرف می‌زنی؟
بدترین عادتت چیه؟
آخرین آهنگی که گوش دادی چی بود؟
یه خاطره خجالت‌آور تعریف کن.
اگه یه روز نامرئی بشی چی کار می‌کنی؟
دریا یا جنگل؟
کی آخرین بار دلتو شکست؟
چی فوراً عصبانیت می‌کنه؟
بهترین روز زندگیت کدوم بود؟
گذشته رو ببینی یا آینده رو؟
اسم مخاطبی که بیشتر باهاش حرف می‌زنی چی سیو شده؟
زود می‌بخشی یا کینه‌ای هستی؟
چه غذایی رو اصلاً نمی‌تونی بخوری؟
بچگی می‌خواستی چی کاره بشی؟
الان دقیقاً به چی فکر می‌کنی؟
رفیق یا خانواده، با کی راحت‌تری؟
یه چیزی بگو که کسی تو گروه نمی‌دونه.
الان روی کی کراش داری؟ حرف اول اسمش رو بگو.
اکست برگرده قبولش می‌کنی؟
هنوز پروفایل اکستو چک می‌کنی؟
دوست‌دختر یا دوست‌پسرت گوشیتو بگیره، از چی می‌ترسی؟
آخرین بار کی به اکست فکر کردی؟
تا حالا به کراشت گفتی دوستش داری؟
چرا با اکست کات کردی؟
تو رابطه حسودی یا بی‌خیال؟
کراشت همین الان پیام بده چی جواب می‌دی؟
تا حالا دو نفر رو هم‌زمان دوست داشتی؟
بدترین کاری که اکست باهات کرد چی بود؟
اولین قرارت کجا بود؟
کی تو رابطه بیشتر ناز می‌کنه، تو یا اون؟
شده برای جلب توجه کراشت استوری بذاری؟
دوست‌دختر/دوست‌پسر پولدار یا بامزه؟""".split("\n")
FUN_PROMPTS = {
    "دقت": "یک «دقت کردین …؟» تازه و بامزه درباره زندگی روزمره بنویس؛ مثلاً: دقت کردین یه تخمه تلخ "
           "که بخوری، پنجاه تا تخمه سالم هم بعدش بخوری مزه‌ش نمی‌ره؟",
    "جوک": "یک جوک کوتاه و مودبانه تعریف کن.",
    "بیو": "سه بیوی کوتاه و خاص برای پروفایل بنویس.", "پ ن پ": "یک شوخی «پ ن پ» تازه بنویس.",
    "دانستنی": "یک دانستنی جالب و مطمئن بگو.", "فکت": "یک فکت کوتاه و مطمئن علمی بگو.",
    "انگیزشی": "یک جمله انگیزشی کوتاه از خودت بنویس و به کسی نسبت نده.",
    "چیستان": "یک چیستان بگو و جوابش را آخر پیام بنویس.", "داستان": "یک داستان خیلی کوتاه و تازه بنویس.",
    "تکست": "یک تکست کوتاه و قشنگ از خودت بنویس.", "خاطره": "یک خاطره خیالی بامزه تعریف کن و بگو خیالی است.",
}
RELIGIOUS = ("دعا", "حدیث", "خطبه", "فال حافظ", "فال انبیا")   # only the owner's own texts
FUN_MENU = ("🎳 سرگرمی\n" + " • ".join(list(FUN_PROMPTS) + ["کراش سنج", "چالش", "تاس", "فال", "بپرس", "فتوگرافی", "بکگراند"] + list(RELIGIOUS))
            + "\nکلمه را تنها بنویسید.")


_recent_challenges = {}


def new_challenge(chat, online=False):
    """A fresh AI question about the player's own life; falls back to the ready-made list."""
    recent = _recent_challenges.setdefault(chat, [])
    prompt = ("یک سؤال چالشی کوتاه و محاوره‌ای برای بازی گروهی درباره زندگی شخصی خودِ جواب‌دهنده بپرس "
              "(حتماً درباره کراش، دوست‌دختر یا دوست‌پسر، اکس یا رابطه عاشقانه باشد). می‌تواند تند و پررو و کمی بی‌ادبانه باشد، "
              "ولی جنسی، توهین قومی و مذهبی، کار خطرناک یا درخواست رمز و آدرس و شماره ممنوع است. "
              "درباره زندگی خصوصی آدم واقعی دیگری چیزی نگو. فقط متن خود سؤال را بنویس. "
              "این‌ها تکرار نشوند: " + " | ".join(recent[-15:]))
    if online:
        prompt = "سرچ کن که الان چه سؤال‌های چالشی در اینترنت محبوب است و با الهام از آن‌ها: " + prompt
    answer = ai_answer(prompt, search=online)
    if not answer or answer.startswith(("الان نتوانستم", "سهمیه امروز")):
        pool = CHALLENGES[30:] if uuid.uuid4().int % 5 else CHALLENGES[:30]   # 4 of 5 about love
        answer = pool[uuid.uuid4().int % len(pool)]
    answer = answer.strip()[:300]
    recent.append(answer[:80])
    del recent[:-30]
    number = uuid.uuid4().int % 90000 + 1
    return "⌯ #CHALECH\n\n%s%d.%s" % ("🌻🧪🎯🌙🍀🔥"[number % 6], number, answer)


SWEET_WORDS = ("قربون", "قربان", "فدات", "فدای", "عشقم", "نفسم", "عزیزم", "دوست دارم", "دوستت دارم",
               "دلم برات", "بوس", "جیگر", "قشنگم", "خوشگلم", "عاشقتم")
SWEET_EMOJI = ("❤", "😍", "😘", "🥰", "💋", "💘", "💕")


def _squeeze(value):      # «قربونتتت» and «دوستتتت دارم» still match
    return re.sub(r"(.)\1+", r"\1", normalize(value))


def is_sweet(text):
    plain = _squeeze(text)
    return any(_squeeze(word) in plain for word in SWEET_WORDS) or any(e in text for e in SWEET_EMOJI)


def message_author(chat, message_id):
    rows = _settings_run("SELECT user_id, name FROM guard_chatlog WHERE chat_id = %s AND message_id = %s",
                         (chat, message_id), fetch=True) if message_id else []
    return (rows[0][0], rows[0][1]) if rows and rows[0][0] != "bot" else (None, None)


def opted_out(user):
    return bool(_settings_run("SELECT 1 FROM guard_optout WHERE user_id = %s", (user,), fetch=True))


def crush_meter(chat, text, message_id, user, name, replied):
    """Counts sweet replies between two members and answers «کراش سنج». True when answered."""
    word = normalize(text)
    if word in ("کراش سنج خاموش", "کراش سنج روشن"):
        _settings_run("DELETE FROM guard_optout WHERE user_id = %s", (user,))
        if word.endswith("خاموش"):
            _settings_run("INSERT INTO guard_optout (user_id) VALUES (%s)", (user,))
            _settings_run("DELETE FROM guard_affection WHERE sender = %s OR target = %s", (user, user))
        _guard_say(chat, "✅ انجام شد.", message_id)
        return True
    target, target_name = message_author(chat, replied)
    asked = word in ("کراش سنج", "کراشسنج")
    if not asked:
        if target and target != user and is_sweet(text) and not opted_out(user) and not opted_out(target):
            _settings_run("INSERT INTO guard_affection (chat_id, sender, target, total) VALUES (%s, %s, %s, 1) "
                          "ON CONFLICT (chat_id, sender, target) DO UPDATE SET total = guard_affection.total + 1",
                          (chat, user, target))
        return False
    if not target or target == user:
        _guard_say(chat, "روی پیام یک نفر دیگر ریپلای کنید و بنویسید «کراش سنج».", message_id)
    elif opted_out(user) or opted_out(target):
        _guard_say(chat, "یکی از شما کراش‌سنج را خاموش کرده است.", message_id)
    else:
        def count(a, b):
            rows = _settings_run("SELECT total FROM guard_affection WHERE chat_id = %s AND sender = %s "
                                 "AND target = %s", (chat, a, b), fetch=True)
            return rows[0][0] if rows else 0
        mine, theirs = count(user, target), count(target, user)
        percent = min(99, round(100 * (1 - 0.88 ** (mine + theirs))))
        comment = ("فعلاً هیچ خبری نیست 😐" if percent == 0 else "یه چیزایی داره شروع می‌شه 👀" if percent < 40
                   else "اوه اوه، بوی دود میاد 🔥" if percent < 75 else "دیگه تابلو شدین! 💍")
        _guard_say(chat, "💘 کراش‌سنج (شوخی)\n%s و %s: %s٪\nقربون‌صدقه: %s → %s | %s → %s\n%s"
                   % (name, target_name, percent, name, mine, target_name, theirs, comment), message_id)
    return True


def guard_chat(chat, text, message_id, name, first, user="", replied=""):
    """Welcome, rules, custom replies and fun. Returns True when something was answered."""
    mine = group_texts(chat)
    cfg, word = {**extra_get(), **mine}, normalize(text)
    if word and mine.get("cmd:" + word):
        _guard_say(chat, fill_tags(chat, mine["cmd:" + word], name), message_id)
        return True
    if word == "لینک" and mine.get("link"):
        _guard_say(chat, "🔗 " + mine["link"], message_id)
        return True
    if first and cfg["welcome"]:
        _guard_say(chat, fill_tags(chat, cfg["welcome"], name))
    if word == "قوانین" and cfg["rules"]:
        _guard_say(chat, fill_tags(chat, cfg["rules"], name), message_id)
        return True
    if crush_meter(chat, text, message_id, user, name, replied):
        return True
    if guard_games(chat, word, message_id, user, name, replied):
        return True
    question = ai_question(text)
    if question in ("متن", "به متن", "متن ویس") and _chat_files.get((chat, replied)):
        spoken = transcribe(_chat_files[(chat, replied)])
        _guard_say(chat, "🎙 " + spoken if spoken else "نتوانستم این ویس را به متن تبدیل کنم.", message_id)
        return True
    if question == "" and (_chat_files.get((chat, str(message_id))) or _chat_files.get((chat, replied))):
        question = "این عکس را توضیح بده"
    quoted = _bot_messages.get((chat, replied)) if replied else None
    if question is None and quoted and word and not is_stretched_word(text):
        question = text
    if question and get_settings()["group_replies_enabled"]:
        seen, history = _ai_memory.get((chat, user), (0, []))
        if time.time() - seen > 1800:
            history = []
        if quoted and not any(m["content"] == quoted for m in history):
            history = history + [{"role": "assistant", "content": quoted}]
        file_id = _chat_files.get((chat, str(message_id))) or _chat_files.get((chat, replied))
        image = rubika_image(file_id) if file_id and os.getenv("GROQ_API_KEY") else None
        if file_id and not image and os.getenv("GROQ_API_KEY"):
            _guard_say(chat, "این فایل را نتوانستم ببینم؛ فقط عکس تا ۳ مگابایت.", message_id)
            return True
        search = bool(re.match(r"(سرچ|جستجو|جست‌وجو)", question))
        answer = ai_answer(question, history, image, search)
        if answer:
            _ai_memory[(chat, user)] = (time.time(), (history + [
                {"role": "user", "content": question[:500]},
                {"role": "assistant", "content": answer[:500]}])[-12:])
            _guard_say(chat, answer, message_id, remember=True)
            return True
    pairs = [line.partition("=") for line in cfg["replies"].split("\n")]
    matches = [a.strip() for k, sep, a in pairs if sep and word and normalize(k) == word and a.strip()]
    if matches:   # several lines with the same key: pick one at random
        _guard_say(chat, matches[uuid.uuid4().int % len(matches)], message_id)
        return True
    if word == "بپرس":
        rows = _settings_run("SELECT body FROM guard_chatlog WHERE chat_id = %s AND message_id = %s",
                             (chat, replied), fetch=True) if replied else []
        count = len([line for line in rows[0][0].split("\n") if line.strip()]) if rows else 0
        _guard_say(chat, "🔢 %s" % (uuid.uuid4().int % count + 1) if count > 1 else
                   "روی یک متن چند خطی ریپلای کنید و بنویسید «بپرس».", message_id)
        return True
    if word in ("ثبت فتوگرافی", "ثبت بکگراند") and (user == guard_owner_of(chat) or is_guard_admin(chat, user)):
        file_id = _chat_files.get((chat, str(message_id))) or _chat_files.get((chat, replied))
        if file_id:
            _settings_run("INSERT INTO guard_photos (kind, file_id) VALUES (%s, %s) "
                          "ON CONFLICT (kind, file_id) DO NOTHING", (word.split()[1], file_id))
        _guard_say(chat, "✅ عکس ثبت شد." if file_id else "عکس را دوباره بفرستید و رویش ریپلای کنید.", message_id)
        return True
    if word in ("فتوگرافی", "بکگراند"):
        photos = _settings_run("SELECT file_id FROM guard_photos WHERE kind = %s", (word,), fetch=True) or []
        if not photos:
            _guard_say(chat, "هنوز عکسی ثبت نشده؛ مدیر روی یک عکس بنویسد «ثبت %s»." % word, message_id)
            return True
        try:
            api("sendFile", {"chat_id": chat, "file_id": photos[uuid.uuid4().int % len(photos)][0],
                             "reply_to_message_id": str(message_id)})
        except Exception:
            log.exception("Could not send a stored photo.")
            _guard_say(chat, "نتوانستم عکس را بفرستم.", message_id)
        return True
    if word in ("سرگرمی", "راهنمای سرگرمی"):
        _guard_say(chat, FUN_MENU, message_id)
        return True
    if word in ("چالش", "چالش اینترنتی"):
        _guard_say(chat, new_challenge(chat, word != "چالش"), message_id, remember=True)
        return True
    if word == "تاس":
        _guard_say(chat, "🎲 %s" % (uuid.uuid4().int % 6 + 1), message_id)
        return True
    if word in [normalize(name) for name in RELIGIOUS]:
        _guard_say(chat, "هنوز متنی برای «%s» ثبت نشده است." % word, message_id)
        return True
    for name, prompt in FUN_PROMPTS.items():
        if word == normalize(name):
            answer = ai_answer(prompt + " تکراری نباشد.") or (FUN.get(name) or [None])[0]
            if answer:
                _guard_say(chat, answer, message_id, remember=True)
                return True
    if word in FUN:
        _guard_say(chat, FUN[word][int(time.time()) % len(FUN[word])], message_id)
        return True
    return False


LOCK_NAMES = {"لینک": "lock_links", "آیدی": "lock_username", "فوروارد": "lock_forward",
              "شماره تلفن": "lock_phone", "استیکر": "lock_sticker", "عکس": "lock_photo", "ویدیو": "lock_video", "ویس": "lock_voice", "فایل": "lock_file", "گیف": "lock_gif", "آهنگ": "lock_music", "انگلیسی": "lock_english", "ریپلای": "lock_reply", "ویرایش": "lock_edit", "عدد": "lock_number", "هشتگ": "lock_hashtag", "ایموجی": "lock_emoji", "نظرسنجی": "lock_poll"}


TEXT_KEYS = {"خوشامدگویی": "welcome", "قوانین": "rules", "خداحافظی": "goodbye", "لینک": "link"}
WEEKDAYS = ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه"]


def group_texts(chat):
    """Texts this group's owner set from inside the group; they override the panel's shared ones."""
    return dict(_settings_run("SELECT name, value FROM guard_texts WHERE chat_id = %s", (chat,), fetch=True) or [])


def jalali(day):
    offsets = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy, gm, gd = day.year, day.month, day.day
    gy2 = gy + 1 if gm > 2 else gy
    days = 355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400 + gd + offsets[gm - 1]
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    jm, jd = (1 + days // 31, 1 + days % 31) if days < 186 else (7 + (days - 186) // 30, 1 + (days - 186) % 30)
    return "%d/%02d/%02d" % (jy, jm, jd)


def fill_tags(chat, template, name):
    now = datetime.now(timezone(timedelta(hours=3, minutes=30)))
    values = {"#اسم_کاربر": str(name), "{name}": str(name), "#اسم_گروه": group_label(chat),
              "#ساعت": now.strftime("%H:%M"), "#تاریخ_میلادی": now.strftime("%Y-%m-%d"),
              "#تاریخ": jalali(now), "#هفته": WEEKDAYS[now.weekday()],
              "#لینک_گروه": group_texts(chat).get("link", ""), "#عدد_تصادفی": str(uuid.uuid4().int % 10)}
    for tag, value in values.items():
        template = template.replace(tag, value)
    return template


def apply_timers():
    rows = _settings_run("SELECT name, value FROM guard_timers WHERE until_ts <= %s", (int(time.time()),), fetch=True)
    for key, value in rows or []:
        save_settings({key: value == "1"})
        _settings_run("DELETE FROM guard_timers WHERE name = %s", (key,))


def text_command(chat, text, message_id, actor):
    """Owner commands that carry a text or a duration."""
    word = normalize(text)
    say = lambda answer: _guard_say(chat, answer, message_id) or True
    setting = re.match(r"^\s*(تنظیم|حذف|ریست)\s+(خوشامدگویی|قوانین|خداحافظی|لینک)(?:\s+(.+?))?\s*$", text, re.S)
    night = re.match(r"^قفل شبانه (?:(\d{1,2}) تا (\d{1,2})|خاموش)$", word)
    timed = re.match(r"^(.+?) (\d+) ?(دقیقه|ساعت|روز)?$", word)
    lock = None
    if timed:
        for name, key in LOCK_NAMES.items():
            n = normalize(name)
            if timed.group(1) in (n + " قفل", "قفل " + n):
                lock = (name, key)
    if not (setting or night or lock or word == normalize("لیست تایمر")):
        return False
    if actor != guard_owner_of(chat):
        return say("این کار فقط از مالک برمی‌آید.")
    if setting:
        verb, what, value = setting.groups()
        key = TEXT_KEYS[what]
        if verb == "تنظیم" and not value:
            return say("بعد از دستور، متن را هم بنویسید.")
        _settings_run("DELETE FROM guard_texts WHERE chat_id = %s AND name = %s", (chat, key))
        if verb == "تنظیم":
            _settings_run("INSERT INTO guard_texts (chat_id, name, value) VALUES (%s, %s, %s)",
                          (chat, key, value[:2000]))
        return say("✅ %s %s شد." % (what, "تنظیم" if verb == "تنظیم" else "حذف"))
    if night:
        start, end = night.group(1), night.group(2)
        if start and not (int(start) < 24 and int(end) < 24):
            return say("ساعت باید بین ۰ تا ۲۳ باشد.")
        cfg = {**extra_get(), "night_from": str(int(start)) if start else "",
               "night_to": str(int(end)) if start else ""}
        _settings_run("INSERT INTO guard_extra (id, data) VALUES (1, %s) ON CONFLICT (id) DO UPDATE "
                      "SET data = EXCLUDED.data", (json.dumps(cfg, ensure_ascii=False),))
        return say("🌙 قفل شبانه %s." % ("از %s تا %s تنظیم شد" % (start, end) if start else "خاموش شد"))
    if lock:
        minutes = min(int(timed.group(2)) * {"ساعت": 60, "روز": 1440}.get(timed.group(3), 1), 525600)
        _settings_run("DELETE FROM guard_timers WHERE name = %s", (lock[1],))
        _settings_run("INSERT INTO guard_timers (name, value, until_ts) VALUES (%s, %s, %s)",
                      (lock[1], "1" if get_settings()[lock[1]] else "0", int(time.time()) + minutes * 60))
        save_settings({lock[1]: True})
        return say("⏱ قفل %s برای %s دقیقه فعال شد." % (lock[0], minutes))
    rows = _settings_run("SELECT name, until_ts FROM guard_timers", fetch=True) or []
    names = {v: k for k, v in LOCK_NAMES.items()}
    return say("⏱ تایمرها\n" + ("\n".join("قفل %s: %s دقیقه مانده" % (names.get(k, k), max(0, int(u - time.time()) // 60))
                                          for k, u in rows) or "تایمری نیست."))


def rule_command(chat, text, message_id, actor):
    """Warning limit, penalty, word filter and list reset, typed inside the group."""
    word = normalize(text)
    limit = re.match(r"^تنظیم (اخطار|سکوت) (\d+)$", word)
    penalty = re.match(r"^تنظیم مجازات (سکوت|کیک|اخراج|بن)$", word)
    flt = re.match(r"^\s*(فیلتر|حذف فیلتر)\s+(.+?)\s*$", text)
    reset = word in ("پاکسازی لیست فیلتر", "پاکسازی لیست اخطار", "پاکسازی لیست سکوت")
    if not (limit or penalty or flt or reset or word == normalize("لیست فیلتر")):
        return False
    say = lambda answer: _guard_say(chat, answer, message_id) or True
    if actor != guard_owner_of(chat):
        return say("این کار فقط از مالک برمی‌آید.")
    try:
        if limit:
            key = "warn_limit" if limit.group(1) == "اخطار" else "mute_minutes"
            save_settings({key: int(limit.group(2))})
            return say("✅ تنظیم شد.")
    except (ValueError, TypeError):
        return say("عدد واردشده مجاز نیست.")
    if penalty:
        save_settings({"warn_action": {"سکوت": "mute", "بن": "ban"}.get(penalty.group(1), "kick")})
        return say("✅ مجازات: %s" % penalty.group(1))
    if flt:
        value = normalize(flt.group(2))[:50]
        _settings_run("DELETE FROM guard_words WHERE word = %s", (value,))
        if flt.group(1) == "فیلتر" and value:
            _settings_run("INSERT INTO guard_words (word) VALUES (%s)", (value,))
        return say("✅ فهرست فیلتر به‌روز شد.")
    if reset:
        if word.endswith("فیلتر"):
            _settings_run("DELETE FROM guard_words")
        elif word.endswith("اخطار"):
            _settings_run("UPDATE guard_members SET warnings = 0 WHERE chat_id = %s", (chat,))
        else:
            _settings_run("DELETE FROM guard_mutes WHERE chat_id = %s", (chat,))
        return say("🧹 انجام شد.")
    rows = _settings_run("SELECT word FROM guard_words ORDER BY word LIMIT 100", fetch=True) or []
    return say("🚫 کلمه‌های فیلتر\n" + ("\n".join(r[0] for r in rows) or "خالی است."))


_reset_asked = {}


def tool_command(chat, msg, text, message_id, actor):
    """Tag, pin, the group's own commands and reset."""
    word = normalize(text)
    say = lambda answer: _guard_say(chat, answer, message_id) or True
    define = re.match(r"^\s*تعریف دستور\s+([^=]+?)\s*=\s*(.+?)\s*$", text, re.S)
    remove = re.match(r"^حذف دستور (.+)$", word)
    tag = word in ("تگ", "تگ همه", "تگ ادمین")
    pin = word in ("سنجاق", "پین")
    if not (define or remove or tag or pin or word in ("لیست دستور", "ریست گروه", "تایید ریست")):
        return False
    if pin:
        replied = str(msg.get("reply_to_message_id") or "")
        if not replied:
            return say("روی پیام مورد نظر ریپلای کنید.")
        try:
            api("pinChatMessage", {"chat_id": chat, "message_id": replied})
        except Exception:
            log.warning("Pin request was rejected.")
            return say("روبیکا اجازه سنجاق نداد.")
        return say("📌 سنجاق شد.")
    if tag:
        table = "guard_admins" if word == "تگ ادمین" else "guard_members"
        ids = [r[0] for r in _settings_run("SELECT user_id FROM " + table + " WHERE chat_id = %s", (chat,),
                                           fetch=True) or []][:30]
        names = dict(_settings_run("SELECT user_id, name FROM guard_members WHERE chat_id = %s", (chat,), fetch=True) or [])
        nick = dict(_settings_run("SELECT user_id, name FROM guard_names", fetch=True) or [])
        body, parts = "", []
        for user in ids:
            label = re.sub(r"[^\w\s]", "", shown_name(user, names.get(user, user), nick)).strip() or "عضو"
            parts.append({"type": "MentionText", "from_index": len(body), "length": len(label),
                          "mention_text_user_id": user})
            body += label + "، "
        if not parts:
            return say("هنوز کسی برای تگ ثبت نشده است.")
        try:
            api("sendMessage", {"chat_id": chat, "text": body, "metadata": {"meta_data_parts": parts}})
        except Exception:
            log.exception("Tag message failed.")
            return say("تگ انجام نشد.")
        return True
    if actor != guard_owner_of(chat):
        return say("این کار فقط از مالک برمی‌آید.")
    if define or remove:
        name = "cmd:" + normalize(define.group(1) if define else remove.group(1))
        _settings_run("DELETE FROM guard_texts WHERE chat_id = %s AND name = %s", (chat, name))
        if define:
            _settings_run("INSERT INTO guard_texts (chat_id, name, value) VALUES (%s, %s, %s)",
                          (chat, name, define.group(2)[:1500]))
        return say("✅ دستور %s شد." % ("ذخیره" if define else "حذف"))
    if word == "لیست دستور":
        names = [k[4:] for k in group_texts(chat) if k.startswith("cmd:")]
        return say("📋 دستورهای گروه\n" + ("\n".join(names) or "خالی است."))
    if word == "ریست گروه":
        _reset_asked[chat] = time.time()
        return say("متن‌ها، دستورها، اخطارها و سکوت‌های این گروه پاک می‌شود. برای تأیید: تایید ریست")
    if time.time() - _reset_asked.pop(chat, 0) > 60:
        return say("اول بنویسید: ریست گروه")
    for table in ("guard_texts", "guard_mutes", "guard_closed"):
        _settings_run("DELETE FROM " + table + " WHERE chat_id = %s", (chat,))
    _settings_run("UPDATE guard_members SET warnings = 0 WHERE chat_id = %s", (chat,))
    return say("🧹 گروه ریست شد.")


_join_cache = {}       # (channel, user) -> (time, not_joined)
_admin_actions = {}    # (chat, admin) -> times of punishing commands


def not_joined(channel, user):
    """True only when Rubika clearly says the user is not a member; any doubt means False."""
    if channel.startswith("g0"):   # a required group: members are those the bot has seen writing there
        return not _settings_run("SELECT 1 FROM guard_members WHERE chat_id = %s AND user_id = %s AND banned = 0",
                                 (channel, user), fetch=True)
    seen, result = _join_cache.get((channel, user), (0, False))
    if time.time() - seen < (600 if not result else 30):
        return result
    result = False
    try:
        answer = api("getChatMember", {"chat_id": channel, "user_id": user}) or {}
        data = answer.get("data") if isinstance(answer.get("data"), dict) else answer
        member = data.get("chat_member") or data.get("member") or data
        status = str(member.get("status") or "").lower()
        result = member.get("is_member") is False or status in ("left", "kicked", "notmember", "not_member")
    except Exception as exc:
        log.warning("Membership check failed: %s", type(exc).__name__ + " " + str(exc)[:100])
    _join_cache[(channel, user)] = (time.time(), result)
    return result


def security_command(chat, text, message_id, actor):
    word = normalize(text)
    say = lambda answer: _guard_say(chat, answer, message_id) or True
    switch = re.match(r"^(ضد تبچی|ضد خیانت) (روشن|خاموش)$", word)
    channel = re.match(r"^\s*تنظیم عضویت\s+([cg]0\w+)\s*$", text)
    if not (switch or channel or word in ("عضویت اجباری خاموش", "لیست کانال", "شناسه گروه")):
        return False
    if actor != guard_owner_of(chat):
        return say("این کار فقط از مالک برمی‌آید.")
    if word == "شناسه گروه":
        return say(chat)
    if channel and channel.group(1) == chat:
        return say("گروه اجباری نمی‌تواند خود همین گروه باشد.")
    if word == "لیست کانال":
        rows = _settings_run("SELECT DISTINCT chat_id FROM guard_chatlog WHERE chat_id LIKE %s", ("c0%",), fetch=True)
        return say("📢 کانال‌های دیده‌شده\n" + ("\n".join(r[0] for r in rows or []) or
                   "هنوز کانالی دیده نشده؛ ربات را ادمین کانال کنید و در کانال پست بگذارید."))
    if switch:
        name, value = ("adbot" if switch.group(1) == "ضد تبچی" else "betrayal"), switch.group(2) == "روشن"
    else:
        name, value = "channel", channel.group(1) if channel else ""
    _settings_run("DELETE FROM guard_texts WHERE chat_id = %s AND name = %s", (chat, name))
    if value:
        _settings_run("INSERT INTO guard_texts (chat_id, name, value) VALUES (%s, %s, %s)",
                      (chat, name, "1" if value is True else value))
    return say("✅ انجام شد.")


def betrayal_check(chat, actor, text, message_id):
    """A bot admin who punishes too much in a short time loses the role."""
    word = normalize(text).split()
    if not word or word[0] not in ("حذف", "اخطار", "سکوت", "گروه", "گپ") or actor == guard_owner_of(chat):
        return False
    if not group_texts(chat).get("betrayal"):
        return False
    recent = [t for t in _admin_actions.get((chat, actor), []) if time.time() - t < 600] + [time.time()]
    _admin_actions[(chat, actor)] = recent
    if len(recent) <= 10:
        return False
    _settings_run("DELETE FROM guard_admins WHERE chat_id = %s AND user_id = %s", (chat, actor))
    _settings_run("UPDATE guard_members SET exempt = 0 WHERE chat_id = %s AND user_id = %s", (chat, actor))
    _guard_say(chat, "🛡 ضد خیانت: دستورهای پشت سر هم زیاد بود؛ مقام ادمین ربات برداشته شد.", message_id)
    return True


def security_check(chat, user, text, message_id, first, name):
    """Advertising accounts and forced channel membership, for ordinary members."""
    options = group_texts(chat)
    if options.get("adbot") and first and (LINK_PATTERN.search(text) or re.search(r"@\w{4,}", text)):
        try:
            guard_delete(chat, message_id, name, text, "ضد تبچی")
            api("banChatMember", {"chat_id": chat, "user_id": user})
            api("unbanChatMember", {"chat_id": chat, "user_id": user})
        except Exception:
            log.exception("Anti advertiser action failed.")
        return True
    if options.get("channel") and not_joined(options["channel"], user):
        try:
            guard_delete(chat, message_id, name, text, "عضویت اجباری")
            _guard_say(chat, "%s، اول باید %s" % (name, "در گروه اصلی عضو شوید و آنجا یک پیام بفرستید."
                      if options["channel"].startswith("g0") else "عضو کانال گروه شوید."))
        except Exception:
            log.exception("Forced membership action failed.")
        return True
    return False


def manage_command(chat, msg, text, message_id, actor):
    """In-group management words for the owner and bot admins. True when handled."""
    if betrayal_check(chat, actor, text, message_id) or security_command(chat, text, message_id, actor):
        return True
    if tool_command(chat, msg, text, message_id, actor) or rule_command(chat, text, message_id, actor) or text_command(chat, text, message_id, actor):
        return True
    word = normalize(text)
    is_owner = actor == guard_owner_of(chat)
    where = " WHERE chat_id = %s AND user_id = %s"
    say = lambda answer: _guard_say(chat, answer, message_id) or True
    for name, key in LOCK_NAMES.items():
        n = normalize(name)
        on = word in (n + " قفل", "قفل " + n)
        if on or word in (n + " باز", "باز کردن " + n):
            if not is_owner:
                return say("قفل‌ها فقط با مالک است.")
            save_settings({key: on})
            return say("%s قفل %s %s شد." % ("🔒" if on else "🔓", name, "فعال" if on else "غیرفعال"))
    if word == normalize("لیست قفل"):
        now = get_settings()
        return say("\n".join("%s %s" % ("🔒" if now[k] else "🔓", n) for n, k in LOCK_NAMES.items()))
    closed = re.match(r"^(?:گروه|گپ) بسته(?: (\d+) ?(دقیقه|ساعت|روز)?)?$", word)
    if closed or word in ("گروه باز", "باز گروه", "گپ باز"):
        _settings_run("DELETE FROM guard_closed WHERE chat_id = %s", (chat,))
        if not closed:
            return say("🔓 گروه باز شد.")
        size = {"ساعت": 60, "روز": 1440}.get(closed.group(2), 1)
        minutes = min(int(closed.group(1)) * size, 525600) if closed.group(1) else 525600
        _settings_run("INSERT INTO guard_closed (chat_id, until_ts) VALUES (%s, %s)",
                      (chat, int(time.time()) + minutes * 60))
        return say("🔒 گروه بسته شد. برای باز کردن: گروه باز")
    bulk = re.match(r"^حذف (\d+)$", word)
    if bulk:
        rows = _settings_run("SELECT message_id FROM guard_chatlog WHERE chat_id = %s AND message_id <> %s "
                             "AND message_id <> '' ORDER BY ts DESC, LENGTH(message_id) DESC, message_id DESC LIMIT %s",
                             (chat, str(message_id), min(int(bulk.group(1)), 50)), fetch=True) or []
        done = 0
        for (mid,) in rows:
            try:
                api("deleteMessage", {"chat_id": chat, "message_id": mid})
                _settings_run("DELETE FROM guard_chatlog WHERE chat_id = %s AND message_id = %s", (chat, mid))
                done += 1
            except Exception:
                log.warning("Bulk delete skipped one message.")
        return say("🗑 %s پیام حذف شد." % done)
    lists = {"لیست سکوت": "SELECT g.name FROM guard_mutes m JOIN guard_members g ON g.chat_id = m.chat_id "
                          "AND g.user_id = m.user_id WHERE m.chat_id = %%s AND m.until_ts > %d" % time.time(),
             "لیست اخطار": "SELECT name FROM guard_members WHERE chat_id = %s AND warnings > 0",
             "لیست ادمین": "SELECT g.name FROM guard_admins a JOIN guard_members g ON g.chat_id = a.chat_id "
                           "AND g.user_id = a.user_id WHERE a.chat_id = %s",
             "لیست بن": "SELECT name FROM guard_members WHERE chat_id = %s AND banned = 1",
             "لیست معاف": "SELECT name FROM guard_members WHERE chat_id = %s AND exempt = 1"}
    if word in lists:
        rows = _settings_run(lists[word], (chat,), fetch=True) or []
        return say("📋 %s\n%s" % (word, "\n".join(r[0] for r in rows[:50]) or "خالی است."))
    if word == "امار گروه" or word == normalize("آمار گروه"):
        row = _settings_run("SELECT COUNT(*), COALESCE(SUM(messages), 0) FROM guard_members WHERE chat_id = %s",
                            (chat,), fetch=True)[0]
        return say("📊 اعضای ثبت‌شده: %s\nپیام‌ها: %s" % (row[0], row[1]))
    actions = {normalize(a): a for a in ("حذف سکوت", "رفع بن", "انبن", "تعداد اخطار", "حذف اخطار", "معاف",
                                         "حذف معاف", "انتقال مالکیت")}
    action = actions.get(word)
    target, name = message_author(chat, str(msg.get("reply_to_message_id") or ""))
    if not action or not target:
        return False
    if action == "حذف سکوت":
        _settings_run("DELETE FROM guard_mutes" + where, (chat, target))
    elif action == "حذف اخطار":
        _settings_run("UPDATE guard_members SET warnings = 0" + where, (chat, target))
    elif action == "تعداد اخطار":
        return say("⚠️ اخطارهای %s: %s" % (name, _guard_member(chat, target)[0]))
    elif not is_owner:
        return say("این کار فقط از مالک برمی‌آید.")
    elif action in ("رفع بن", "انبن"):
        try:
            api("unbanChatMember", {"chat_id": chat, "user_id": target})
        except Exception:
            return say("انجام نشد.")
        _settings_run("UPDATE guard_members SET banned = 0" + where, (chat, target))
    elif action in ("معاف", "حذف معاف"):
        _settings_run("UPDATE guard_members SET exempt = %s" + where, (int(action == "معاف"), chat, target))
    else:
        _settings_run("UPDATE guard_owner SET user_id = %s WHERE chat_id = %s", (target, chat))
    return say("✅ %s برای %s انجام شد." % (action, name))


def guard_command(chat, msg, text, message_id, actor):
    """Owner commands sent as a reply. Returns True when the text was a command."""
    words = normalize(text).split()
    if not words or words[0] not in ("حذف", "اخطار", "سکوت", "بن", "کیک", "کیل", "اخراج", "آزاد", "ادمین", "برکنار"):
        return False
    command = words[0]
    if len(words) > (2 if command == "سکوت" else 1) or (len(words) == 2 and not words[1].isdecimal()):
        return False
    replied = str(msg.get("reply_to_message_id") or "")
    if not replied:
        return False
    rows = _settings_run("SELECT user_id FROM guard_msgs WHERE chat_id = %s AND message_id = %s",
                         (chat, replied), fetch=True)
    target = rows[0][0] if rows else None
    is_owner = actor == guard_owner_of(chat)
    if not is_owner and (command not in ("حذف", "اخطار", "سکوت")
                         or (target and (target == guard_owner_of(chat) or is_guard_admin(chat, target)))):
        _guard_say(chat, "این کار فقط از مالک برمی‌آید.", message_id)
        return True
    try:
        if command == "حذف":
            api("deleteMessage", {"chat_id": chat, "message_id": replied})
            return True
        if not target:
            _guard_say(chat, "فرستنده آن پیام را نمی‌شناسم؛ روی یک پیام جدیدترِ او ریپلای کنید.", message_id)
            return True
        if target == guard_owner_of(chat):
            _guard_say(chat, "این دستور روی مالک اجرا نمی‌شود.", message_id)
            return True
        name = _guard_member(chat, target)[2]
        where = " WHERE chat_id = %s AND user_id = %s"
        if command in ("ادمین", "برکنار"):
            add = command == "ادمین"
            _settings_run("DELETE FROM guard_admins" + where, (chat, target))
            if add:
                _settings_run("INSERT INTO guard_admins (chat_id, user_id) VALUES (%s, %s)", (chat, target))
            _settings_run("UPDATE guard_members SET exempt = %s" + where, (int(add), chat, target))
            _guard_say(chat, "%s %s" % (name, "ادمین ربات شد (حذف، اخطار، سکوت)." if add else "دیگر ادمین ربات نیست."))
        elif command == "اخطار":
            _guard_warn(chat, target, "از طرف مدیر.")
        elif command == "سکوت":
            minutes = int(words[1]) if len(words) == 2 else get_settings()["mute_minutes"]
            minutes = max(1, min(minutes, 10080))
            _guard_mute(chat, target, minutes)
            _settings_run("UPDATE guard_members SET exempt = 0" + where, (chat, target))
            _guard_say(chat, "🔇 %s برای %s دقیقه سکوت شد." % (name, minutes))
        elif command in ("کیک", "کیل", "اخراج"):
            api("banChatMember", {"chat_id": chat, "user_id": target})
            api("unbanChatMember", {"chat_id": chat, "user_id": target})   # removed, may join again
            _guard_say(chat, "🚪 %s اخراج شد." % name, message_id)
            goodbye = group_texts(chat).get("goodbye")
            if goodbye:
                _guard_say(chat, fill_tags(chat, goodbye, name))
        elif command == "بن":
            api("banChatMember", {"chat_id": chat, "user_id": target})
            _settings_run("UPDATE guard_members SET banned = 1" + where, (chat, target))
            _guard_say(chat, "⛔ %s مسدود شد." % name)
        else:
            _settings_run("DELETE FROM guard_mutes" + where, (chat, target))
            _settings_run("UPDATE guard_members SET warnings = 0" + where, (chat, target))
            _guard_say(chat, "✅ سکوت و اخطارهای %s برداشته شد." % name)
    except Exception:
        log.exception("Owner command failed.")
        _guard_say(chat, "انجام نشد؛ دسترسی ادمین ربات را بررسی کنید.", message_id)
    return True


def guard_process(chat_id, sender_id, sender_name, msg, text, message_id, edited=False):
    """Handles ownership and locks. Returns True when the message needs no other reply."""
    chat, user = str(chat_id), str(sender_id)
    if edited:
        msg = {**msg, "_edited": True}
    if str(msg.get("sender_type") or "").lower() == "bot":
        return False
    if not is_group_chat(chat):   # keep private messages so the panel can answer them
        if not edited:
            chat_log(chat, message_id, user, sender_name, text or "[فایل/رسانه]", msg.get("reply_to_message_id"))
        return False
    apply_timers()
    now = datetime.now(timezone.utc).isoformat()
    count = 0 if edited else 1
    first = not _settings_run("SELECT 1 FROM guard_members WHERE chat_id = %s AND user_id = %s",
                              (chat, user), fetch=True)
    _settings_run(
        "INSERT INTO guard_members (chat_id, user_id, name, messages, last_seen) VALUES (%s, %s, %s, %s, %s) "
        "ON CONFLICT (chat_id, user_id) DO UPDATE SET messages = guard_members.messages + %s, "
        "last_seen = EXCLUDED.last_seen", (chat, user, str(sender_name)[:80], count, now, count))

    if normalize(re.sub(r"@[A-Za-z0-9_]+", "", text)) == "مالکیت":
        _settings_run("INSERT INTO guard_owner (chat_id, user_id, created_at) VALUES (%s, %s, %s) "
                      "ON CONFLICT (chat_id) DO NOTHING", (chat, user, now))
        mine = guard_owner_of(chat) == user
        _guard_say(chat, "✅ شما مالک ربات در این گروه هستید." if mine
                   else "این گروه قبلاً مالک دارد.", message_id)
        return True

    if text:
        _settings_run("INSERT INTO guard_history (ts, name, body) VALUES (%s, %s, %s)",
                      (int(time.time()), str(sender_name)[:80], text[:500]))
        _settings_run("DELETE FROM guard_history WHERE ts < %s", (int(time.time()) - 30 * 86400,))
    if not edited:
        kind = "" if text and not (msg.get("file") or msg.get("file_inline") or msg.get("sticker")) else (
            "[استیکر] " if msg.get("sticker") else "[فایل/رسانه] ")
        chat_log(chat, message_id, user, sender_name, kind + text, msg.get("reply_to_message_id"))
    if message_id and not edited:
        _settings_run("INSERT INTO guard_msgs (chat_id, message_id, user_id, ts) VALUES (%s, %s, %s, %s) "
                      "ON CONFLICT (chat_id, message_id) DO NOTHING",
                      (chat, str(message_id), user, int(time.time())))
        _settings_run("DELETE FROM guard_msgs WHERE ts < %s", (int(time.time()) - 7 * 86400,))

    attached = msg.get("file") or msg.get("file_inline")
    if message_id and isinstance(attached, dict) and attached.get("file_id"):
        _chat_files[(chat, str(message_id))] = attached["file_id"]
        while len(_chat_files) > 500:
            _chat_files.pop(next(iter(_chat_files)))

    owner = guard_owner_of(chat)
    if (not edited and owner and (owner == user or is_guard_admin(chat, user))
            and (manage_command(chat, msg, text, message_id, user)
                 or guard_command(chat, msg, text, message_id, user))):
        return True
    # Without a registered owner nothing is deleted, so the owner can never be punished by mistake.
    if not owner or owner == user:
        return False if edited else guard_chat(chat, text, message_id, sender_name, first, user,
                                                   str(msg.get("reply_to_message_id") or ""))
    _, exempt_now, known_name = _guard_member(chat, user)
    if not exempt_now and message_id and not is_guard_admin(chat, user):
        if security_check(chat, user, text, message_id, first, known_name):
            return True
    if not exempt_now and message_id:
        if _settings_run("SELECT 1 FROM guard_closed WHERE chat_id = %s AND until_ts > %s",
                         (chat, int(time.time())), fetch=True):
            try:
                guard_delete(chat, message_id, known_name, text, "گروه بسته")
            except Exception:
                log.exception("Could not delete a message in a closed group.")
            return True
        cfg = extra_get()
        hour = datetime.now(timezone(timedelta(hours=3, minutes=30))).hour
        if night_now(cfg, hour):
            try:
                guard_delete(chat, message_id, known_name, text, "قفل شبانه")
            except Exception:
                log.exception("Night lock could not delete a message.")
            return True
        if int(cfg["flood"]) and not edited:
            recent = [t for t in _flood_times.get((chat, user), []) if time.time() - t < 10] + [time.time()]
            _flood_times[(chat, user)] = recent
            if len(recent) > int(cfg["flood"]):
                try:
                    guard_delete(chat, message_id, known_name, text, "پیام پشت سر هم")
                    _guard_warn(chat, user, "پیام پشت سر هم نفرستید.")
                    _flood_times[(chat, user)] = []
                except Exception:
                    log.exception("Flood protection failed.")
                return True
    mute = _settings_run("SELECT m.until_ts FROM guard_mutes m JOIN guard_members g "
                         "ON g.chat_id = m.chat_id AND g.user_id = m.user_id "
                         "WHERE m.chat_id = %s AND m.user_id = %s AND g.exempt = 0", (chat, user), fetch=True)
    if mute and mute[0][0] > time.time() and message_id:
        try:
            guard_delete(chat, message_id, known_name, text, "سکوت")
        except Exception:
            log.exception("Could not delete a muted member's message.")
        return True
    reason = lock_violation(msg, text)
    if not reason or not message_id:
        return False if edited else guard_chat(chat, text, message_id, sender_name, first, user,
                                                   str(msg.get("reply_to_message_id") or ""))
    row = _settings_run("SELECT warnings, exempt, name FROM guard_members WHERE chat_id = %s AND user_id = %s",
                        (chat, user), fetch=True)[0]
    warnings, exempt, name = row
    if exempt:
        return False
    try:
        guard_delete(chat, message_id, name, text, reason)
    except Exception:
        log.exception("Could not delete a message; is the bot an admin with delete access?")
        return True
    _guard_warn(chat, user, "ارسال «%s» ممنوع است." % reason)
    return True


def is_stretched_word(value):
    """True for short messages made only of stretched words (a letter repeated 3+ times)."""
    words = re.findall(r"[^\W\d_]+", normalize(value))
    return 0 < len(words) <= 3 and all(re.search(r"(.)\1{2,}", w) for w in words)

def handle_update(update):
    msg = update.get("new_message") or update.get("message") or {}
    inline = update.get("inline_message") or {}
    nested_chat = msg.get("chat") or update.get("chat") or {}
    if not isinstance(nested_chat, dict):
        nested_chat = {}
    chat_id = (
        msg.get("chat_id") or nested_chat.get("chat_id") or nested_chat.get("id") or
        update.get("chat_id") or inline.get("chat_id") or inline.get("sender_id")
    )
    raw_text = msg.get("text") or inline.get("text") or ""
    # Remove invisible characters (zero-width, direction marks) so a "." typed on
    # some keyboards or in groups is still recognised as a single dot.
    text = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]", "", str(raw_text)).strip()
    message_id = msg.get("message_id") or inline.get("message_id")
    # In groups the message may carry a bot mention such as "@bot_id ." - ignore @mentions
    # when checking whether the message is just a single dot.
    dot_candidate = re.sub(r"@[A-Za-z0-9_]+", "", text).strip()
    # Diagnostic line for every update (no message content, only shape and length).
    age = update_age_seconds(update)
    log.info("Update: chat_prefix=%s update_type=%s update_keys=%s message_keys=%s text_len=%s is_dot=%s age_s=%s",
             str(chat_id)[:2] if chat_id else None, update.get("type"),
             sorted(update.keys()), sorted(msg.keys()), len(text), dot_candidate == ".",
             None if age is None else round(age, 1))
    if not chat_id:
        log.warning("Update ignored: no chat_id found")
        return
    group_info = record_group_if_present(update, msg, chat_id)
    sender = msg.get("sender") or update.get("sender") or {}
    if not isinstance(sender, dict):        sender = {}
    sender_id = str(msg.get("sender_id") or sender.get("user_id") or sender.get("id") or chat_id)
    sender_name = str(sender.get("name") or sender.get("first_name") or sender.get("username") or msg.get("sender_name") or sender_id)
    # If the update contains only an ID, ask Rubika for the user's public chat profile.
    profile_name_found = False
    if sender_id and (not sender_name or sender_name == sender_id):
        profile = fetch_chat_metadata(sender_id)
        profile_parts = [profile.get("first_name", ""), profile.get("last_name", "")]
        profile_name = " ".join(part for part in profile_parts if part).strip()
        if not profile_name:
            profile_name = profile.get("username", "").strip()
        if profile_name:
            sender_name = profile_name
            profile_name_found = True
            try:
                _mlog.update_user_name(sender_id, sender_name)
            except Exception:
                log.exception("Could not update historical message display name.")
    if msg and not msg.get("is_edited"):
        bot_runtime["updates_seen"] += 1
        bot_runtime["last_update_at"] = time.time()
        record_chat_activity(chat_id, "in", sender_id, sender_name, message_kind(msg, text))
    # Record everything the bot receives (text, media, edits, deletions, events) for the panel.
    edited = update.get("updated_message") or {}
    if msg:
        kind = message_kind(msg, "")
        if msg.get("file_inline") or not text:
            entry = f"[{kind}] {text}".strip()
        else:
            entry = text
    elif edited:
        entry = f"[ویرایش پیام] {edited.get('text') or ''}".strip()
        sender_id = str(edited.get("sender_id") or sender_id)
        sender_name = sender_id
    elif update.get("removed_message_id"):
        entry = f"[حذف پیام] {update.get('removed_message_id')}"
    else:
        entry = text or f"[رویداد: {update.get('type') or 'نامشخص'}]"
    try:
        log_user_message(sender_id, sender_name, entry)
    except Exception:
        log.exception("Could not save message to history.")
    if group_info and msg:
        record_group_message(update, msg, chat_id, group_info)
        save_group(chat_id)
    try:
        changed = update.get("updated_message") or {}
        if changed:
            guard_process(chat_id, changed.get("sender_id") or chat_id, changed.get("sender_id") or "کاربر",
                          changed, str(changed.get("text") or ""), changed.get("message_id"), edited=True)
        elif msg and guard_process(chat_id, sender_id, sender_name, msg, text, message_id):
            return
    except Exception:
        log.exception("Group guard failed for one message.")
    if not text:
        return

    # An exact single dot gets one two-dot reply, in any chat (group or private).
    if dot_candidate == "." or is_stretched_word(dot_candidate):
        log.info("Single-dot update: chat_prefix=%s group_detected=%s message_id_present=%s",
                 str(chat_id)[:4], bool(group_info), bool(message_id))
        if not (get_settings()["dot_reply_enabled"] and reply_allowed(chat_id)):
            log.info("Single-dot reply skipped by control panel settings.")
            return
        try:
            send_text(chat_id, "..", message_id)
            log_bot_reply(sender_id, sender_name, "..")
            log.info("Two-dot send API returned successfully for chat %s", str(chat_id)[:8])
        except Exception:
            log.exception("Failed to send two-dot acknowledgement")
        return

    # Greet every user who starts the bot in a private chat.
    if normalize(text) in ("/start", "start", "شروع"):
        greeting = "سلام اول! خوش اومدی 👋\nسلام دوم! امیدوارم حالت خوب باشه.\nسلام سوم! هر وقت خواستی گپ بزنیم، من اینجام."
        send_text(chat_id, greeting, message_id)
        log.info("Start command received; greeting sent.")
        return

    reply_obj = msg.get("reply_to_message") or {}
    reply_id = msg.get("reply_to_message_id") or reply_obj.get("message_id")
    is_reply_to_bot = bool(reply_id and str(reply_id) in sent_bot_message_ids)
    # Ignore @mentions so "@bot_id چت گوز سلام" also works.
    plain = re.sub(r"@[A-Za-z0-9_]+", "", text).strip()
    normalized = normalize(plain)
    starts_with_trigger = normalized == "چت گوز" or normalized.startswith("چت گوز ")
    if not (is_reply_to_bot or starts_with_trigger):
        return

    question = re.sub(r"^چت\s*گوز[،,:؛!؟?.\-\s]*", "", plain, flags=re.IGNORECASE).strip() if starts_with_trigger else text
    if not question:
        answer = "جانم؟ سوالت رو بنویس تا جواب بدم."
    else:
        answer = find_answer(question)
        if not answer:
            answer = "این یکی رو هنوز توی جواب‌های روزمره‌ام ندارم 😅 یه جور دیگه بپرس یا اول پیام بنویس «چت گوز» تا متوجه بشم."
    send_text(chat_id, answer, message_id)

# After a restart/wake-up Rubika re-delivers every queued update. These old updates must not
# be answered or stored a second time, so at startup only very recent ones are handled.
STARTUP_RECENT_SECONDS = int(os.getenv("STARTUP_RECENT_SECONDS", "120"))

def update_age_seconds(update):
    """Age of an update in seconds, or None when its time cannot be read reliably."""
    msg = update.get("new_message") or update.get("message") or {}
    raw = msg.get("time") or update.get("update_time")
    try:
        ts = float(raw)
    except (TypeError, ValueError):
        return None
    if ts > 1e12:  # milliseconds
        ts /= 1000.0
    age = time.time() - ts
    return age if age > -60 else None

def drain_backlog():
    global seen_offset
    skipped = handled = 0
    for _ in range(100):
        payload = {"limit": 20}
        if seen_offset:
            payload["offset_id"] = seen_offset
        result = api("getUpdates", payload)
        updates = result.get("updates") or []
        seen_offset = result.get("next_offset_id") or seen_offset
        for update in updates:
            age = update_age_seconds(update)
            if age is not None and age <= STARTUP_RECENT_SECONDS:
                try:
                    handle_update(update)
                    handled += 1
                except Exception:
                    log.exception("Failed to process a startup update")
            else:
                skipped += 1
        if len(updates) < 20:
            break
    log.info("Startup backlog: skipped %s old update(s), handled %s recent update(s)", skipped, handled)

def poll_loop():
    global seen_offset
    if not TOKEN:
        log.warning("RUBIKA_BOT_TOKEN is missing; polling is paused.")
        return
    log.info("Rubika polling started. FAQ entries: %s", len(FAQ))
    try:
        drain_backlog()
    except Exception:
        log.exception("Startup backlog handling failed; continuing with normal polling")
    while not stop_event.is_set():
        try:
            payload = {"limit": 20}
            if seen_offset:
                payload["offset_id"] = seen_offset
            result = api("getUpdates", payload)
            updates = result.get("updates") or []
            if updates:
                log.info("Received %s Rubika update(s)", len(updates))
            for update in updates:
                try:
                    handle_update(update)
                except Exception:
                    log.exception("Failed to process an update")
            seen_offset = result.get("next_offset_id") or seen_offset
            if not updates:
                time.sleep(1.5)
        except Exception:
            log.exception("Polling error")
            time.sleep(5)


ADMIN_BODY = r'''<section class="hero"><h1>پنل مدیریت چت گوز</h1><p>همه بخش‌ها در دکمه «☰ منو» بالای صفحه هستند.</p></section>
<section class="card"><h2>گروه‌های ربات</h2><div id="list">در حال دریافت…</div></section>
<a class="card" href="/admin/chat"><h2>💬 گفتگو و ارسال پیام</h2></a>'''
ADMIN_SCRIPT = r'''
(async()=>{const box=document.getElementById('list');const r=await fetch('/admin/overview');const d=await r.json();
if(!d.ok){box.textContent=d.error;return}box.replaceChildren();
for(const g of d.groups){const p=document.createElement('p');p.textContent=g[0]+' — '+g[1]+' عضو ثبت‌شده';box.append(p)}
if(!d.groups.length)box.textContent='هنوز گروهی ثبت نشده است.'})();'''


@app.get("/admin/overview")
@permission_required("view_stats")
def admin_overview():
    counts = dict(_settings_run("SELECT chat_id, COUNT(*) FROM guard_members GROUP BY chat_id", fetch=True) or [])
    groups = [[group_label(chat), counts.get(chat, 0)] for chat in set(group_registry) | set(counts)]
    return jsonify({"ok": True, "groups": sorted(groups, key=lambda g: -g[1])})


@app.get("/admin")
@admin_required
def admin_page():
    return _panel_page("پنل مدیریت بات", "main", ADMIN_BODY, ADMIN_SCRIPT)

@app.post("/admin/send-message")
@permission_required("send_messages")
def admin_send_message():
    data = request.get_json(silent=True) or {}
    chat_id = str(data.get("chat_id") or "").strip()
    message = str(data.get("text") or "").strip()
    if not chat_id or len(chat_id) > 128:
        return jsonify({"ok": False, "error": "شناسه مقصد معتبر نیست"}), 400
    if not message or len(message) > 4096:
        return jsonify({"ok": False, "error": "متن پیام باید بین ۱ تا ۴۰۹۶ نویسه باشد"}), 400
    try:
        result = api("sendMessage", {"chat_id": chat_id, "text": message})
        bot_runtime["replies_sent"] += 1
        record_chat_activity(chat_id, "out", "bot", "ارسال از پنل", "text")
        try:
            _mlog.log_bot_reply(chat_id, "ارسال از پنل", message)
        except Exception:
            log.exception("Could not log admin-sent message.")
        log_panel_action("message_sent", "chat=" + chat_id[:24] + "; chars=" + str(len(message)))
        return jsonify({"ok": True, "result": result})
    except Exception:
        log.exception("Manual message send from admin panel failed.")
        return jsonify({"ok": False, "error": "روبیکا پیام را نپذیرفت؛ شناسه مقصد و دسترسی بات را بررسی کن"}), 502


@app.get("/admin/groups")
@permission_required("view_stats")
def admin_groups():
    groups = sorted(group_registry.values(), key=lambda item: item["last_seen"], reverse=True)
    response = jsonify({"ok": True, "count": len(groups), "groups": groups})
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response

@app.get("/admin/messages")
@permission_required("view_history")
def admin_messages():
    return jsonify({"ok": True, "count": len(message_log), "messages": message_log})

CONTROL_BODY = r'''<section class="hero">
<h1>پنل کنترل بات</h1>
<p>تنظیمات رفتار بات و دسترسی بخش‌ها. هر تغییر بلافاصله ذخیره می‌شود و بدون دیپلوی اعمال می‌شود.</p>
<div class="who" id="who"></div>
</section>
<div id="storage" class="banner warn">در حال بررسی ذخیره‌سازی...</div>
<section class="card">
<h2>۵. تنظیمات عمومی و کنترل رفتار بات</h2>
<span class="chip green">مرحله ۵ — بخشی آماده</span>
<div class="row"><div><div class="label">ارسال پاسخ‌های عادی</div><div class="hint">پاسخ‌های خودکار و خوش‌آمدگویی. وقتی خاموش باشد، بات فقط «..» می‌فرستد.</div></div><label class="switch"><input type="checkbox" data-key="replies_enabled"><span class="slider"></span></label></div>
<div class="row"><div><div class="label">پاسخ در گروه‌ها</div><div class="hint">خاموش باشد یعنی بات داخل گروه‌ها هیچ پاسخی نمی‌دهد.</div></div><label class="switch"><input type="checkbox" data-key="group_replies_enabled"><span class="slider"></span></label></div>
<div class="row"><div><div class="label">پاسخ در چت خصوصی</div><div class="hint">خاموش باشد یعنی بات در پیوی هیچ پاسخی نمی‌دهد.</div></div><label class="switch"><input type="checkbox" data-key="private_replies_enabled"><span class="slider"></span></label></div>
<div class="row"><div><div class="label">پاسخ «..» به «.»</div><div class="hint">وقتی کسی فقط یک نقطه بفرستد.</div></div><label class="switch"><input type="checkbox" data-key="dot_reply_enabled"><span class="slider"></span></label></div>
<div class="row"><div><div class="label">حداقل شباهت پاسخ خودکار</div><div class="hint">بین ۰٫۳۰ تا ۰٫۹۰. عدد بالاتر یعنی سخت‌گیرتر و پاسخ‌های دقیق‌تر.</div></div><input type="number" id="threshold" min="0.3" max="0.9" step="0.01"></div>
<div id="status" class="status-line"></div>
</section>
<section class="card">
<h2>ظاهر پنل</h2>
<div class="row"><div><div class="label">حالت لیکوید گلس</div><div class="hint">شیشه‌ای با نور زنده، لبه براق و تب‌های کشدار. اگر خاموش کنی، ظاهر تخت و تیره می‌شود. این انتخاب فقط در همین مرورگر ذخیره می‌شود.</div></div><label class="switch"><input type="checkbox" data-look-toggle><span class="slider"></span></label></div>
</section>
'''
CONTROL_SCRIPT = r'''
const $ = id => document.getElementById(id);
const BOOL_KEYS = ["replies_enabled", "group_replies_enabled", "private_replies_enabled", "dot_reply_enabled"];

function setStatus(text, bad) {
  const el = $("status");
  el.textContent = text;
  el.className = bad ? "bad" : "good";
}

async function api(url, options) {
  const response = await fetch(url, Object.assign({ credentials: "same-origin", cache: "no-store" }, options || {}));
  if (response.status === 401) {
    location.reload();
    throw new Error("نشست تمام شده؛ دوباره وارد شو");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.ok === false) throw new Error(data.error || ("خطا " + response.status));
  return data;
}

function renderStorage(storage) {
  const box = $("storage");
  if (storage.persistent) {
    box.className = "banner ok";
    box.textContent = "ذخیره‌سازی دائمی (PostgreSQL) فعال است: تنظیمات و حساب‌ها بعد از بیدار شدن و دیپلوی باقی می‌مانند.";
  } else {
    box.className = "banner warn";
    box.textContent = "ذخیره‌سازی موقت است: تنظیمات و حساب‌ها با بیدار شدن سرویس یا دیپلوی جدید پاک می‌شوند. برای دائمی شدن، متغیر DATABASE_URL را در Render تنظیم کن.";
  }
}

function renderSettings(settings) {
  for (const key of BOOL_KEYS) {
    document.querySelector('input[data-key="' + key + '"]').checked = !!settings[key];
  }
  $("threshold").value = Number(settings.answer_threshold).toFixed(2);
  $("threshold").dataset.saved = $("threshold").value;
}

async function saveChange(changes, revert) {
  setStatus("در حال ذخیره...", false);
  try {
    await api("/admin/control/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(changes)
    });
    setStatus("ذخیره شد ✅", false);
    return true;
  } catch (e) {
    revert();
    setStatus("ذخیره نشد: " + e.message, true);
    return false;
  }
}

function bindEvents() {
  for (const key of BOOL_KEYS) {
    const input = document.querySelector('input[data-key="' + key + '"]');
    input.addEventListener("change", () => {
      const wanted = input.checked;
      saveChange({ [key]: wanted }, () => { input.checked = !wanted; });
    });
  }
  const threshold = $("threshold");
  threshold.addEventListener("change", async () => {
    const value = Number(threshold.value);
    if (!(value >= 0.3 && value <= 0.9)) {
      threshold.value = threshold.dataset.saved;
      setStatus("عدد باید بین ۰٫۳۰ و ۰٫۹۰ باشد", true);
      return;
    }
    const ok = await saveChange({ answer_threshold: value }, () => { threshold.value = threshold.dataset.saved; });
    if (ok) threshold.dataset.saved = value.toFixed(2);
  });
}

async function load() {
  try {
    const data = await api("/admin/control/api/state");
    renderStorage(data.storage);
    renderSettings(data.settings);
    const canChange = data.permissions.indexOf("change_settings") !== -1;
    for (const input of document.querySelectorAll("input:not([data-look-toggle])")) input.disabled = !canChange;
    $("who").textContent = "وارد شده: " + (data.username || "-") + " | نقش: " + (data.role_label || data.role || "-");
    setStatus(canChange ? "" : "فقط خواندنی: برای تغییر تنظیمات دسترسی لازم را نداری.", !canChange);
  } catch (e) {
    setStatus("خطا در دریافت تنظیمات: " + e.message, true);
  }
}

bindEvents();
load();
'''
CONTROL_HTML = _panel_page("پنل کنترل بات", "control", CONTROL_BODY, CONTROL_SCRIPT)



@app.get("/admin/control")
@admin_page_required
def control_page():
    return CONTROL_HTML, 200, {"Cache-Control": "no-store"}


@app.get("/admin/control/api/state")
@admin_required
def control_state():
    role = current_panel_role()
    response = jsonify({"ok": True, "settings": get_settings(force=True),
                        "storage": storage_status(), "defaults": SETTING_DEFAULTS,
                        "username": session.get("panel_user") or "", "role": role,
                        "role_label": ROLE_LABELS.get(role, ""), "permissions": sorted(permissions_for(role))})
    response.headers["Cache-Control"] = "no-store"
    return response


@app.post("/admin/control/api/settings")
@permission_required("change_settings")
def control_save_settings():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return jsonify({"ok": False, "error": "درخواست نامعتبر است"}), 400
    try:
        saved = save_settings(data)
        log_panel_action("settings_changed", json.dumps(data, ensure_ascii=False)[:500])
    except KeyError as exc:
        return jsonify({"ok": False, "error": "تنظیم ناشناخته: " + str(exc.args[0])}), 400
    except (ValueError, TypeError) as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except Exception:
        log.exception("Saving control panel settings failed")
        return jsonify({"ok": False, "error": "ذخیره انجام نشد؛ دوباره تلاش کن"}), 500
    return jsonify({"ok": True, "settings": saved})

# ---------------------------------------------------------------------------
# Panel accounts: users, roles and the panel activity log. The owner account
# ("admin") always uses ADMIN_PASSWORD from the environment, so it cannot be
# locked out from inside the panel.
# ---------------------------------------------------------------------------
def _panel_init():
    _settings_run(
        "CREATE TABLE IF NOT EXISTS panel_users ("
        "username TEXT PRIMARY KEY, password_hash TEXT NOT NULL, role TEXT NOT NULL, "
        "disabled INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    _settings_run(
        "CREATE TABLE IF NOT EXISTS panel_activity ("
        "id TEXT PRIMARY KEY, created_at TEXT NOT NULL, username TEXT NOT NULL, "
        "role TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL)"
    )


try:
    _panel_init()
except Exception:
    log.exception("Could not prepare the panel account tables.")


def panel_user_get(username):
    rows = _settings_run(
        "SELECT username, password_hash, role, disabled FROM panel_users WHERE username = %s",
        (username,), fetch=True) or []
    if not rows:
        return None
    name, password_hash, role, disabled = rows[0]
    return {"username": name, "password_hash": password_hash, "role": role, "disabled": bool(disabled)}


def panel_users_all():
    rows = _settings_run(
        "SELECT username, role, disabled, created_at, updated_at FROM panel_users ORDER BY username",
        fetch=True) or []
    return [{"username": r[0], "role": r[1], "disabled": bool(r[2]), "created_at": r[3], "updated_at": r[4]}
            for r in rows]


def current_panel_role():
    if not session.get("admin_authenticated"):
        return None
    username = str(session.get("panel_user") or "")
    if username == OWNER_USERNAME and session.get("panel_role") == "owner":
        return "owner"
    if not username:
        return None
    try:
        user = panel_user_get(username)
    except Exception:
        log.exception("Could not verify a panel account; access is denied.")
        return None
    if not user or user["disabled"] or user["role"] not in ASSIGNABLE_ROLES:
        return None
    return user["role"]


def log_panel_action(action, detail="", username=None, role=None):
    try:
        who = username if username is not None else str(session.get("panel_user") or "-")
        who_role = role if role is not None else str(session.get("panel_role") or "-")
        _settings_run(
            "INSERT INTO panel_activity (id, created_at, username, role, action, detail) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (uuid.uuid4().hex, datetime.now(timezone.utc).isoformat(), who, who_role, action, str(detail)[:500]))
    except Exception:
        log.exception("Could not write the panel activity log.")


def validate_new_password(password):
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        raise ValueError("رمز عبور باید بین ۸ تا ۱۲۸ نویسه باشد")


def validate_role(role):
    if role not in ASSIGNABLE_ROLES:
        raise ValueError("نقش انتخاب‌شده معتبر نیست")


FORBIDDEN_BODY = r'''<section class="card forbidden"><h2>برای این بخش دسترسی نداری</h2><p class="muted">اگر لازم است به این بخش دسترسی داشته باشی، از مالک پنل بخواه نقشت را تغییر دهد.</p><div class="actions-row" style="justify-content:center"><a class="btn small ghost" href="/admin/control">بازگشت به پنل کنترل</a></div></section>'''
FORBIDDEN_HTML = _panel_page("دسترسی ندارید", "control", FORBIDDEN_BODY)



def page_permission_required(permission):
    def decorator(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            role = current_panel_role()
            if role is None:
                return LOGIN_HTML
            if permission not in permissions_for(role):
                return FORBIDDEN_HTML, 403
            return fn(*args, **kwargs)
        return wrapped
    return decorator


@app.route("/admin/logout", methods=["GET", "POST"])
def admin_logout():
    log_panel_action("logout")
    session.clear()
    return redirect("/admin")


USERS_BODY = r'''<section class="hero"><h1>کاربران و دسترسی</h1><p>حساب مدیران پنل، نقش‌ها و دسترسی هر بخش. تغییر نقش یا غیرفعال‌سازی همان لحظه اعمال می‌شود.</p></section>
<div id="storage" class="banner warn">در حال بررسی ذخیره‌سازی...</div>
<div id="status" class="status-line"></div>
<section class="card"><h2>حساب مالک</h2><p class="muted">کاربر <b>admin</b> مالک اصلی پنل است و رمزش از متغیر ADMIN_PASSWORD در Render خوانده می‌شود. این حساب از همین صفحه قابل تغییر یا حذف نیست.</p></section>
<section class="card"><h2>افزودن کاربر</h2>
<form id="createForm">
<label class="field">نام کاربری (انگلیسی، عدد یا _ ؛ ۳ تا ۳۲ نویسه)<input id="newUser" autocomplete="off" required></label>
<label class="field">رمز عبور (حداقل ۸ نویسه)<input id="newPass" type="password" autocomplete="new-password" required></label>
<label class="field">نقش<select id="newRole"></select></label>
<button type="submit">افزودن کاربر</button>
</form>
</section>
<section class="card"><h2>کاربران پنل</h2><div id="users" class="muted">در حال دریافت...</div></section>
<section class="card"><h2>نقش‌ها و دسترسی‌ها</h2><div id="roles"></div></section>'''
USERS_SCRIPT = r'''
const $ = id => document.getElementById(id);
let roles = [];

function setStatus(text, bad) {
  const el = $("status");
  el.textContent = text;
  el.className = bad ? "bad" : "good";
}

function make(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function api(url, body) {
  const options = { credentials: "same-origin", cache: "no-store" };
  if (body !== undefined) {
    options.method = "POST";
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  const response = await fetch(url, options);
  if (response.status === 401) {
    location.reload();
    throw new Error("نشست تمام شده؛ دوباره وارد شو");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.ok === false) throw new Error(data.error || ("خطا " + response.status));
  return data;
}

function renderStorage(storage) {
  const box = $("storage");
  if (storage.persistent) {
    box.className = "banner ok";
    box.textContent = "ذخیره‌سازی دائمی (PostgreSQL) فعال است: حساب‌ها بعد از بیدار شدن سرویس باقی می‌مانند.";
  } else {
    box.className = "banner warn";
    box.textContent = "ذخیره‌سازی موقت است: حساب‌های ساخته‌شده با بیدار شدن سرویس پاک می‌شوند. برای دائمی شدن، متغیر DATABASE_URL را در Render تنظیم کن.";
  }
}

function renderRoles(data) {
  roles = data.roles;
  const box = $("roles");
  box.replaceChildren();
  for (const role of roles) {
    const block = make("div", "", "user");
    block.appendChild(make("div", role.label, "name"));
    const list = make("ul");
    for (const permission of role.permissions) list.appendChild(make("li", permission));
    block.appendChild(list);
    box.appendChild(block);
  }
  const newRole = $("newRole");
  newRole.replaceChildren();
  for (const role of roles.filter(r => r.assignable)) {
    const option = make("option", role.label);
    option.value = role.key;
    newRole.appendChild(option);
  }
}

function roleSelect(current) {
  const select = make("select");
  for (const role of roles.filter(r => r.assignable)) {
    const option = make("option", role.label);
    option.value = role.key;
    if (role.key === current) option.selected = true;
    select.appendChild(option);
  }
  return select;
}

async function run(url, body, okText, after) {
  setStatus("در حال ذخیره...", false);
  try {
    await api(url, body);
    setStatus(okText, false);
    if (after) after();
    await load();
  } catch (e) {
    setStatus(e.message, true);
  }
}

function renderUsers(users) {
  const box = $("users");
  box.replaceChildren();
  if (!users.length) {
    box.textContent = "هنوز کاربری ساخته نشده است.";
    return;
  }
  for (const user of users) {
    const row = make("div", "", "user");
    const head = make("div");
    head.appendChild(make("span", user.username, "name"));
    const role = roles.find(r => r.key === user.role);
    head.appendChild(make("span", role ? role.label : user.role, "pill"));
    head.appendChild(make("span", user.disabled ? "غیرفعال" : "فعال", user.disabled ? "pill off" : "pill"));
    row.appendChild(head);

    const line1 = make("div", "", "inline");
    const select = roleSelect(user.role);
    const saveRole = make("button", "ذخیره نقش", "ghost");
    saveRole.onclick = () => run("/admin/users/api/update", { username: user.username, role: select.value }, "نقش ذخیره شد");
    const toggle = make("button", user.disabled ? "فعال‌سازی" : "غیرفعال‌سازی", "ghost");
    toggle.onclick = () => run("/admin/users/api/update", { username: user.username, disabled: !user.disabled },
      user.disabled ? "کاربر فعال شد" : "کاربر غیرفعال شد");
    const remove = make("button", "حذف", "danger");
    remove.onclick = () => {
      if (confirm("کاربر " + user.username + " حذف شود؟")) {
        run("/admin/users/api/delete", { username: user.username }, "کاربر حذف شد");
      }
    };
    line1.append(select, saveRole, toggle, remove);
    row.appendChild(line1);

    const line2 = make("div", "", "inline");
    const pass = make("input");
    pass.type = "password";
    pass.placeholder = "رمز جدید (حداقل ۸ نویسه)";
    pass.autocomplete = "new-password";
    const savePass = make("button", "تغییر رمز", "ghost");
    savePass.onclick = () => run("/admin/users/api/update", { username: user.username, password: pass.value },
      "رمز تغییر کرد", () => { pass.value = ""; });
    line2.append(pass, savePass);
    row.appendChild(line2);
    box.appendChild(row);
  }
}

$("createForm").addEventListener("submit", event => {
  event.preventDefault();
  run("/admin/users/api/create", {
    username: $("newUser").value.trim(),
    password: $("newPass").value,
    role: $("newRole").value
  }, "کاربر ساخته شد", () => { $("newUser").value = ""; $("newPass").value = ""; });
});

async function load() {
  try {
    const data = await api("/admin/users/api/list");
    renderStorage(data.storage);
    renderRoles(data);
    renderUsers(data.users);
  } catch (e) {
    setStatus("خطا در دریافت اطلاعات: " + e.message, true);
  }
}

load();
'''
USERS_HTML = _panel_page("کاربران و دسترسی", "users", USERS_BODY, USERS_SCRIPT)



@app.get("/admin/users")
@page_permission_required("manage_users")
def users_page():
    return USERS_HTML, 200, {"Cache-Control": "no-store"}


@app.get("/admin/users/api/list")
@permission_required("manage_users")
def users_list():
    roles = [{"key": key, "label": ROLE_LABELS[key], "assignable": key in ASSIGNABLE_ROLES,
              "permissions": [PANEL_PERMISSIONS[p] for p in sorted(ROLE_PERMISSIONS[key])]}
             for key in ROLE_LABELS]
    response = jsonify({"ok": True, "owner": OWNER_USERNAME, "users": panel_users_all(),
                        "roles": roles, "storage": storage_status()})
    response.headers["Cache-Control"] = "no-store"
    return response


@app.post("/admin/users/api/create")
@permission_required("manage_users")
def users_create():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username") or "").strip()
    password = str(data.get("password") or "")
    role = str(data.get("role") or "")
    try:
        if not USERNAME_PATTERN.match(username) or username.lower() == OWNER_USERNAME:
            raise ValueError("نام کاربری باید ۳ تا ۳۲ حرف انگلیسی، عدد یا _ باشد و نمی‌تواند «admin» باشد")
        validate_new_password(password)
        validate_role(role)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    if panel_user_get(username):
        return jsonify({"ok": False, "error": "این نام کاربری قبلاً ساخته شده است"}), 409
    now = datetime.now(timezone.utc).isoformat()
    _settings_run(
        "INSERT INTO panel_users (username, password_hash, role, disabled, created_at, updated_at) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        (username, generate_password_hash(password), role, 0, now, now))
    log_panel_action("user_created", "%s (%s)" % (username, ROLE_LABELS[role]))
    return jsonify({"ok": True})


@app.post("/admin/users/api/update")
@permission_required("manage_users")
def users_update():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username") or "").strip()
    if username == OWNER_USERNAME:
        return jsonify({"ok": False, "error": "حساب مالک از این بخش قابل تغییر نیست"}), 400
    if not panel_user_get(username):
        return jsonify({"ok": False, "error": "کاربر پیدا نشد"}), 404
    changes = {}
    try:
        if "role" in data:
            validate_role(str(data["role"]))
            changes["role"] = str(data["role"])
        if "disabled" in data:
            if not isinstance(data["disabled"], bool):
                raise ValueError("وضعیت فعال یا غیرفعال باید روشن یا خاموش باشد")
            changes["disabled"] = 1 if data["disabled"] else 0
        if data.get("password"):
            validate_new_password(str(data["password"]))
            changes["password_hash"] = generate_password_hash(str(data["password"]))
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    if not changes:
        return jsonify({"ok": False, "error": "تغییری برای ذخیره وجود ندارد"}), 400
    columns = ", ".join(column + " = %s" for column in changes)
    _settings_run(
        "UPDATE panel_users SET " + columns + ", updated_at = %s WHERE username = %s",
        tuple(changes.values()) + (datetime.now(timezone.utc).isoformat(), username))
    labels = {"role": "نقش", "disabled": "وضعیت", "password_hash": "رمز"}
    changed = [labels[name] for name in ("role", "disabled", "password_hash") if name in changes]
    log_panel_action("user_updated", "%s: %s" % (username, "، ".join(changed)))
    return jsonify({"ok": True})


@app.post("/admin/users/api/delete")
@permission_required("manage_users")
def users_delete():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username") or "").strip()
    if username == OWNER_USERNAME:
        return jsonify({"ok": False, "error": "حساب مالک قابل حذف نیست"}), 400
    if not panel_user_get(username):
        return jsonify({"ok": False, "error": "کاربر پیدا نشد"}), 404
    _settings_run("DELETE FROM panel_users WHERE username = %s", (username,))
    log_panel_action("user_deleted", username)
    return jsonify({"ok": True})

DASHBOARD_BODY = r'''<section class="hero"><h1>داشبورد و آمار کلی</h1><p>پیام‌ها، کاربران فعال، گروه‌ها و وضعیت ربات در یک نگاه.</p></section>
<div class="actions-row"><button id="refresh" class="btn primary small magnetic" type="button">بروزرسانی</button><span id="status" class="muted"></span></div>
<div id="storage" class="banner warn">در حال بررسی ذخیره‌سازی...</div>
<div class="grid">
<div class="stat"><div class="lbl">پیام‌های دریافتی امروز</div><div class="num" id="s_in_today">—</div></div>
<div class="stat"><div class="lbl">پاسخ‌های بات امروز</div><div class="num" id="s_out_today">—</div></div>
<div class="stat"><div class="lbl">پیام‌های دریافتی (۳۰ روز)</div><div class="num" id="s_in_30">—</div></div>
<div class="stat"><div class="lbl">کاربران فعال (۳۰ روز)</div><div class="num" id="s_users">—</div></div>
<div class="stat"><div class="lbl">گروه‌های شناسایی‌شده</div><div class="num" id="s_groups">—</div></div>
<div class="stat"><div class="lbl">چت‌های خصوصی (۳۰ روز)</div><div class="num" id="s_private">—</div></div>
</div>
<section class="card"><h2>فعالیت ۱۴ روز اخیر</h2><p class="muted">میله‌ها پیام‌های دریافتی هر روز را نشان می‌دهند. ترتیب اعداد: گروه · پیوی · پاسخ‌های بات</p><div id="days"></div></section>
<div class="two">
<section class="card"><h2>انواع پیام (۳۰ روز)</h2><div id="kinds"></div></section>
<section class="card"><h2>کاربران فعال (۳۰ روز)</h2><ul class="plain" id="users"></ul></section>
</div>
<section class="card"><h2>گروه‌ها (۳۰ روز)</h2><ul class="plain" id="groups"></ul></section>
<section class="card"><h2>وضعیت ربات</h2><ul class="plain" id="bot"></ul></section>
<section class="card"><h2>نکته‌ها و محدودیت‌ها</h2><ul class="notes">
<li>تعداد کل اعضای گروه و وضعیت مدیریتی اعضا از API روبیکا خوانده نمی‌شود؛ فقط کسانی دیده می‌شوند که در همین مدت پیام داده‌اند.</li>
<li>آمار از زمان فعال شدن این بخش جمع می‌شود؛ پیام‌های قبلی در نمودارها نیستند.</li>
<li>نوع پیام‌های غیرمتنی بر اساس اطلاعاتی است که روبیکا می‌فرستد. اگر نوعی دیده نشود، «سایر» نمایش داده می‌شود.</li>
</ul></section>'''
DASHBOARD_SCRIPT = r'''
const $ = id => document.getElementById(id);
const fmt = n => Number(n || 0).toLocaleString("fa-IR");
const stamp = iso => iso ? new Date(iso).toLocaleString("fa-IR", { timeZone: "Asia/Tehran" }) : "—";
const KIND_LABELS = { text: "متنی", image: "تصویر", video: "ویدیو", voice: "ویس", file: "فایل", music: "آهنگ", gif: "گیف", sticker: "استیکر", other: "سایر" };

function make(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function barRow(label, value, max, detail) {
  const row = make("div", "", "bar-row");
  row.appendChild(make("div", label));
  const bar = make("div", "", "bar");
  const fill = make("span");
  fill.style.width = max > 0 ? Math.round(value / max * 100) + "%" : "0%";
  bar.appendChild(fill);
  row.append(bar, make("div", detail, "val"));
  return row;
}

function listItem(left, right) {
  const li = make("li");
  li.append(make("span", left), make("span", right, "muted"));
  return li;
}

function renderStorage(storage) {
  const box = $("storage");
  if (storage.persistent) {
    box.className = "banner ok";
    box.textContent = "ذخیره‌سازی دائمی (PostgreSQL) فعال است.";
  } else {
    box.className = "banner warn";
    box.textContent = "ذخیره‌سازی موقت است؛ آمار با بیدار شدن سرویس پاک می‌شود. برای دائمی شدن، متغیر DATABASE_URL را در Render تنظیم کن.";
  }
}

function hours(seconds) {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  return fmt(h) + " ساعت و " + fmt(m) + " دقیقه";
}

function render(data) {
  const o = data.overview;
  $("s_in_today").textContent = fmt(o.inbound_today);
  $("s_out_today").textContent = fmt(o.outbound_today);
  $("s_in_30").textContent = fmt(o.inbound_30d);
  $("s_users").textContent = fmt(o.users_30d);
  $("s_groups").textContent = fmt(o.groups_known);
  $("s_private").textContent = fmt(o.private_chats_30d);

  const days = $("days");
  days.replaceChildren();
  const maxDay = Math.max(0, ...data.days.map(d => d.group_in + d.private_in));
  for (const d of data.days) {
    const total = d.group_in + d.private_in;
    days.appendChild(barRow(new Date(d.date + "T12:00:00+03:30").toLocaleDateString("fa-IR", { month: "short", day: "numeric" }), total, maxDay,
      fmt(d.group_in) + " · " + fmt(d.private_in) + " · " + fmt(d.bot_out)));
  }

  const kinds = $("kinds");
  kinds.replaceChildren();
  if (!data.kinds.length) kinds.appendChild(make("div", "هنوز پیامی ثبت نشده است.", "muted"));
  const maxKind = Math.max(0, ...data.kinds.map(k => k.count));
  for (const k of data.kinds) {
    kinds.appendChild(barRow(KIND_LABELS[k.kind] || k.kind, k.count, maxKind, fmt(k.count)));
  }

  const users = $("users");
  users.replaceChildren();
  if (!data.top_users.length) users.appendChild(make("li", "هنوز کسی پیام نداده است.", "muted"));
  for (const u of data.top_users) users.appendChild(listItem(u.name, fmt(u.count) + " پیام"));

  const groups = $("groups");
  groups.replaceChildren();
  if (!data.groups.length) groups.appendChild(make("li", "در ۳۰ روز اخیر گروهی فعال نبوده است.", "muted"));
  for (const g of data.groups) {
    groups.appendChild(listItem(g.title || g.chat_id, fmt(g.messages) + " پیام · آخرین: " + stamp(g.last_at)));
  }

  const bot = $("bot");
  bot.replaceChildren();
  bot.append(
    listItem("شروع به کار", stamp(data.bot.started_at)),
    listItem("مدت فعال بودن از آخرین بیداری", hours(data.bot.uptime_seconds)),
    listItem("پیام‌های دریافتی از آخرین بیداری", fmt(data.bot.updates_seen)),
    listItem("پاسخ‌های ارسالی از آخرین بیداری", fmt(data.bot.replies_sent)),
    listItem("آخرین پیام دریافتی", stamp(data.bot.last_update_at))
  );
}

async function load() {
  try {
    const response = await fetch("/admin/dashboard/api/summary", { credentials: "same-origin", cache: "no-store" });
    if (response.status === 401) {
      location.reload();
      return;
    }
    const data = await response.json();
    if (!response.ok || data.ok === false) throw new Error(data.error || ("خطا " + response.status));
    renderStorage(data.storage);
    render(data);
    $("status").textContent = "آخرین بروزرسانی: " + new Date().toLocaleTimeString("fa-IR", { timeZone: "Asia/Tehran" });
  } catch (e) {
    $("status").textContent = "خطا در دریافت آمار: " + e.message;
  }
}

$("refresh").addEventListener("click", load);
load();
'''
DASHBOARD_HTML = _panel_page("داشبورد و آمار کلی", "dashboard", DASHBOARD_BODY, DASHBOARD_SCRIPT)



@app.get("/admin/dashboard")
@page_permission_required("view_stats")
def dashboard_page():
    return DASHBOARD_HTML, 200, {"Cache-Control": "no-store"}


@app.get("/admin/dashboard/api/summary")
@permission_required("view_stats")
def dashboard_api():
    try:
        payload = dashboard_summary()
    except Exception:
        log.exception("Dashboard summary failed")
        return jsonify({"ok": False, "error": "آمار در این لحظه در دسترس نیست"}), 500
    response = jsonify(payload)
    response.headers["Cache-Control"] = "no-store"
    return response

MEMBERS_BODY = r'''<section class="card"><h2>۳. مدیریت اعضای گروه</h2>
<p class="muted">اعضایی که بعد از نصب این نسخه پیام داده‌اند.</p>
<select id="g"><option value="">همه گروه‌ها</option></select><input id="q" placeholder="جستجوی نام یا شناسه"><div id="status" class="muted"></div></section><div id="list"></div>'''
MEMBERS_SCRIPT = r'''
let data=[];const q=document.getElementById('q'),list=document.getElementById('list'),st=document.getElementById('status');
function el(t,x,c){const e=document.createElement(t);e.textContent=x;if(c)e.className=c;return e}
function draw(){list.replaceChildren();for(const m of data.filter(m=>(m.name+m.user_id).includes(q.value)&&(!document.getElementById('g').value||m.chat_id===document.getElementById('g').value))){
const c=el('section','','card');c.append(el('b',m.name+(m.owner?' (مالک)':'')+(m.banned?' — مسدود':'')+(m.exempt?' — معاف':'')),
el('p',m.group+' | پیام: '+m.messages+' | اخطار: '+m.warnings+' | آخرین پیام: '+new Date(m.last_seen).toLocaleString('fa-IR')+' | شناسه: '+m.user_id,'muted'));
const nm=el('input','');nm.placeholder='اسم دلخواه برای این عضو';const sv=el('button','ذخیره اسم','btn small');sv.onclick=async()=>{await fetch('/admin/members/api/name',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({user_id:m.user_id,name:nm.value})});load()};c.append(nm,sv);
const acts=m.owner?[['reset_owner','حذف مالکیت']]:[['warn_reset','صفر کردن اخطار و سکوت'],[m.exempt?'unexempt':'exempt',m.exempt?'لغو معافیت':'معاف کردن'],[m.banned?'unban':'ban',m.banned?'رفع مسدودی':'مسدود کردن']];
for(const [a,label] of acts){const b=el('button',label,'btn small');let sure=false;b.onclick=async()=>{
if(['ban','reset_owner'].includes(a)&&!sure){sure=true;b.textContent='برای تأیید دوباره بزن';return}
const r=await fetch('/admin/members/api/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({chat_id:m.chat_id,user_id:m.user_id,action:a})});
const d=await r.json();await load();if(!d.ok)st.textContent=d.error};c.append(b)}list.append(c)}
if(!data.length)list.append(el('p','هنوز عضوی ثبت نشده است.','muted'))}
async function load(){const r=await fetch('/admin/members/api/list');const d=await r.json();if(!d.ok){st.textContent=d.error;return}data=d.members;const gs=document.getElementById('g');for(const m of data)if(![...gs.options].some(o=>o.value===m.chat_id)){const o=document.createElement('option');o.value=m.chat_id;o.textContent=m.group;gs.append(o)}st.textContent='تعداد: '+data.length;draw()}
q.oninput=draw;document.getElementById('g').onchange=draw;load();'''

GUARD_BODY = r'''<section class="card"><h2>۴. قفل‌ها و اخطارها</h2>
<p class="muted">قفل‌ها فقط در گروهی کار می‌کنند که مالک آن با نوشتن «مالکیت» ثبت شده باشد.</p>
<div id="locks"></div><p>حد نصاب اخطار (۰ یعنی بدون مجازات)</p><input id="limit" type="number" min="0" max="20">
<p>وقتی به حد نصاب رسید</p><select id="action"><option value="mute">سکوت موقت</option>
<option value="kick">اخراج (می‌تواند برگردد)</option><option value="ban">بن (مسدود دائمی)</option></select>
<p>مدت سکوت (دقیقه)</p><input id="minutes" type="number" min="1" max="10080"><p>کلمه‌های ممنوع (هر خط یک کلمه یا عبارت)</p><textarea id="words" rows="5"></textarea>
<button class="btn primary small" type="button" id="saveWords">ذخیره کلمه‌ها</button>
<div id="status" class="muted"></div></section>'''
GUARD_SCRIPT = r'''
const names={lock_links:'قفل لینک',lock_username:'قفل آیدی (@)',lock_phone:'قفل شماره تلفن',lock_forward:'قفل فوروارد',lock_media:'قفل عکس و فایل',lock_sticker:'قفل استیکر',lock_photo:'قفل عکس',lock_video:'قفل ویدیو',lock_voice:'قفل ویس',lock_file:'قفل فایل',lock_gif:'قفل گیف',lock_music:'قفل آهنگ',lock_english:'قفل انگلیسی',lock_reply:'قفل ریپلای',lock_edit:'قفل ویرایش',lock_number:'قفل عدد',lock_hashtag:'قفل هشتگ',lock_emoji:'قفل ایموجی',lock_poll:'قفل نظرسنجی'};
const st=document.getElementById('status'),lim=document.getElementById('limit');
async function save(k,v){const r=await fetch('/admin/guard/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({[k]:v})});const d=await r.json();st.textContent=d.ok?'ذخیره شد':d.error;return d.ok}
(async()=>{const d=await (await fetch('/admin/guard/api/state')).json();if(!d.ok){st.textContent=d.error;return}
for(const k in names){const l=document.createElement('label');l.style.display='block';l.style.padding='12px 0';const c=document.createElement('input');c.type='checkbox';c.style.width='auto';c.checked=d.settings[k];
c.onchange=async()=>{if(!await save(k,c.checked))c.checked=!c.checked};l.append(c,' '+names[k]);document.getElementById('locks').append(l)}
lim.value=d.settings.warn_limit;lim.onchange=()=>save('warn_limit',Number(lim.value));const ac=document.getElementById('action'),mn=document.getElementById('minutes');ac.value=d.settings.warn_action;ac.onchange=()=>save('warn_action',ac.value);mn.value=d.settings.mute_minutes;mn.onchange=()=>save('mute_minutes',Number(mn.value));const wd=document.getElementById('words');wd.value=d.words.join('\n');document.getElementById('saveWords').onclick=async()=>{const r=await fetch('/admin/guard/api/words',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({words:wd.value})});const j=await r.json();st.textContent=j.ok?'ذخیره شد ('+j.count+' مورد)':j.error}})();'''

MEMBERS_HTML = _panel_page("اعضای گروه", "members", MEMBERS_BODY, MEMBERS_SCRIPT)
GUARD_HTML = _panel_page("قفل‌ها و اخطارها", "guard", GUARD_BODY, GUARD_SCRIPT)
GUARD_KEYS = ("lock_links", "lock_username", "lock_phone", "lock_forward", "lock_media", "lock_sticker", "warn_limit", "lock_photo", "lock_video", "lock_voice", "lock_file", "lock_gif", "lock_music", "lock_english", "lock_reply", "lock_edit", "lock_number", "lock_hashtag", "lock_emoji", "lock_poll",
              "warn_action", "mute_minutes")


try:
    load_groups()
except Exception:
    log.exception("Could not restore the saved groups.")


@app.get("/admin/members")
@page_permission_required("view_members")
def members_page():
    return MEMBERS_HTML, 200, {"Cache-Control": "no-store"}


@app.get("/admin/members/api/list")
@permission_required("view_members")
def members_list():
    owners = dict(_settings_run("SELECT chat_id, user_id FROM guard_owner", fetch=True) or [])
    keys = ("chat_id", "user_id", "name", "messages", "warnings", "banned", "exempt", "last_seen")
    nick = dict(_settings_run("SELECT user_id, name FROM guard_names", fetch=True) or [])
    rows = _settings_run("SELECT chat_id, user_id, name, messages, warnings, banned, exempt, last_seen "
                         "FROM guard_members ORDER BY last_seen DESC LIMIT 2000", fetch=True) or []
    members = [dict(zip(keys, r), owner=owners.get(r[0]) == r[1]) for r in rows]
    for m in members:
        m["name"] = shown_name(m["user_id"], m["name"], nick)
        m["group"] = group_label(m["chat_id"])
    return jsonify({"ok": True, "members": members})


@app.post("/admin/members/api/action")
@permission_required("manage_members")
def members_action():
    data = request.get_json(silent=True) or {}
    chat, user, action = (str(data.get(k) or "") for k in ("chat_id", "user_id", "action"))
    where = " WHERE chat_id = %s AND user_id = %s"
    if action == "reset_owner":
        if current_panel_role() != "owner":
            return jsonify({"ok": False, "error": "فقط مالک پنل می‌تواند مالکیت گروه را حذف کند"}), 403
        _settings_run("DELETE FROM guard_owner" + where, (chat, user))
    elif action == "warn_reset":
        _settings_run("UPDATE guard_members SET warnings = 0" + where, (chat, user))
        _settings_run("DELETE FROM guard_mutes" + where, (chat, user))
    elif action in ("exempt", "unexempt"):
        _settings_run("UPDATE guard_members SET exempt = %s" + where, (int(action == "exempt"), chat, user))
    elif action in ("ban", "unban"):
        if guard_owner_of(chat) == user:
            return jsonify({"ok": False, "error": "مالک گروه را نمی‌توان مسدود کرد"}), 400
        try:
            api("banChatMember" if action == "ban" else "unbanChatMember", {"chat_id": chat, "user_id": user})
        except Exception:
            log.exception("Ban action from the panel failed.")
            return jsonify({"ok": False, "error": "روبیکا درخواست را نپذیرفت"}), 502
        _settings_run("UPDATE guard_members SET banned = %s" + where, (int(action == "ban"), chat, user))
    else:
        return jsonify({"ok": False, "error": "دستور ناشناخته"}), 400
    log_panel_action("member_" + action, user)
    return jsonify({"ok": True})


@app.get("/admin/guard")
@page_permission_required("change_settings")
def guard_page():
    return GUARD_HTML, 200, {"Cache-Control": "no-store"}


@app.get("/admin/guard/api/state")
@permission_required("change_settings")
def guard_state():
    words = [r[0] for r in _settings_run("SELECT word FROM guard_words ORDER BY word", fetch=True) or []]
    return jsonify({"ok": True, "settings": get_settings(force=True), "words": words})


@app.post("/admin/guard/api/words")
@permission_required("change_settings")
def guard_words_save():
    data = request.get_json(silent=True) or {}
    words = sorted({normalize(line) for line in str(data.get("words") or "").split("\n")} - {""})
    if len(words) > 300 or any(len(w) > 50 for w in words):
        return jsonify({"ok": False, "error": "حداکثر ۳۰۰ مورد و هر مورد تا ۵۰ حرف"}), 400
    _settings_run("DELETE FROM guard_words")
    for word in words:
        _settings_run("INSERT INTO guard_words (word) VALUES (%s)", (word,))
    log_panel_action("guard_words", "count=%s" % len(words))
    return jsonify({"ok": True, "count": len(words)})


@app.post("/admin/guard/api/settings")
@permission_required("change_settings")
def guard_save():
    data = request.get_json(silent=True) or {}
    if not data or any(key not in GUARD_KEYS for key in data):
        return jsonify({"ok": False, "error": "تنظیم ناشناخته"}), 400
    try:
        save_settings(data)
    except (ValueError, TypeError) as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    log_panel_action("guard_settings", json.dumps(data))
    return jsonify({"ok": True})


MORE_BODY = r'''<section class="card"><h2>تنظیمات بیشتر</h2>
<p>خوشامد (در اولین پیام هر عضو؛ {name} = اسم او)</p><textarea id="welcome" rows="2"></textarea>
<p>قوانین گروه (با نوشتن «قوانین»)</p><textarea id="rules" rows="4"></textarea>
<p>پاسخ‌های دلخواه، هر خط: سلام=درود (چند خط با یک کلمه = انتخاب تصادفی؛ مثلاً حدیث=متن)</p><textarea id="replies" rows="4"></textarea>
<p>فونت نوشتن ربات</p><select id="font"><option value="">معمولی</option><option value="broken">شکسته</option><option value="stretched">شکسته و کشیده</option></select>
<p>حالت چت گوز</p><select id="mood"><option value="fun">شوخ</option><option value="polite">مودب</option><option value="fight">دعوایی</option><option value="random">یهو دعوایی شود (حدود ۱ از ۵)</option></select>
<p>توضیح دلخواه درباره شخصیت و لحن</p><textarea id="persona" rows="3"></textarea>
<p>قفل شبانه، ساعت شروع و پایان (۰ تا ۲۳، خالی = خاموش)</p><input id="night_from" type="number" min="0" max="23"><input id="night_to" type="number" min="0" max="23">
<p>ضد اسپم: حداکثر پیام در ۱۰ ثانیه (۰ = خاموش)</p><input id="flood" type="number" min="0" max="30">
<button class="btn primary" type="button" id="save">ذخیره</button><div id="status" class="muted"></div></section>
<section class="card"><h2>پیام‌های حذف‌شده توسط ربات</h2><div id="list"></div></section>'''
MORE_SCRIPT = r'''
const keys=['welcome','rules','replies','night_from','night_to','flood','mood','persona','font'],$=i=>document.getElementById(i);
(async()=>{const d=await (await fetch('/admin/more/api')).json();if(!d.ok){$('status').textContent=d.error;return}
for(const k of keys)$(k).value=d.settings[k];
for(const r of d.deleted){const p=document.createElement('p');p.textContent=new Date(r[0]*1000).toLocaleString('fa-IR')+' | '+r[1]+' | '+r[3]+' : '+r[2];$('list').append(p)}
if(!d.deleted.length)$('list').textContent='هنوز چیزی حذف نشده است.'})();
$('save').onclick=async()=>{const b={};for(const k of keys)b[k]=$(k).value;const r=await fetch('/admin/more/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});const d=await r.json();$('status').textContent=d.ok?'ذخیره شد':d.error};'''
MORE_HTML = _panel_page("بیشتر", "more", MORE_BODY, MORE_SCRIPT)


@app.get("/admin/more")
@page_permission_required("change_settings")
def more_page():
    return MORE_HTML, 200, {"Cache-Control": "no-store"}


@app.get("/admin/more/api")
@permission_required("change_settings")
def more_state():
    rows = _settings_run("SELECT ts, name, body, reason FROM guard_deleted ORDER BY ts DESC LIMIT 100", fetch=True)
    return jsonify({"ok": True, "settings": extra_get(), "deleted": [list(r) for r in rows or []]})


@app.post("/admin/more/api")
@permission_required("change_settings")
def more_save():
    data = request.get_json(silent=True) or {}
    clean = {k: str(data.get(k) or "").strip()[:30000 if k == "replies" else 2000] for k in EXTRA_DEFAULTS}
    for key, top in (("night_from", 23), ("night_to", 23), ("flood", 30)):
        if clean[key] and not (clean[key].isdecimal() and int(clean[key]) <= top):
            return jsonify({"ok": False, "error": "عدد واردشده معتبر نیست"}), 400
    clean["flood"] = int(clean["flood"] or 0)
    clean["mood"] = clean["mood"] if clean["mood"] in MOODS else "fun"
    _settings_run("INSERT INTO guard_extra (id, data) VALUES (1, %s) ON CONFLICT (id) DO UPDATE SET data = EXCLUDED.data",
                  (json.dumps(clean, ensure_ascii=False),))
    log_panel_action("more_settings", "saved")
    return jsonify({"ok": True})


SEARCH_BODY = r'''<section class="card"><h2>جستجو در پیام‌های گروه (۳۰ روز اخیر)</h2><input id="q" placeholder="کلمه یا اسم">
<button class="btn primary small" type="button" id="go">جستجو</button><div id="hits"></div></section>
<section class="card"><h2>گزارش فعالیت پنل</h2><div id="acts"></div></section>'''
SEARCH_SCRIPT = r'''
const $=i=>document.getElementById(i);
function fill(box,rows){box.replaceChildren();for(const t of rows){const p=document.createElement('p');p.textContent=t;box.append(p)}if(!rows.length)box.textContent='موردی نیست.'}
async function load(){const d=await (await fetch('/admin/search/api?q='+encodeURIComponent($('q').value))).json();if(!d.ok){$('hits').textContent=d.error;return}
fill($('hits'),d.hits.map(r=>new Date(r[0]*1000).toLocaleString('fa-IR')+' | '+r[1]+': '+r[2]));
fill($('acts'),d.activity.map(r=>new Date(r[0]).toLocaleString('fa-IR')+' | '+r[1]+' | '+r[2]+' '+r[3]))}
$('go').onclick=load;load();'''
SEARCH_HTML = _panel_page("جستجو و گزارش", "search", SEARCH_BODY, SEARCH_SCRIPT)


@app.get("/admin/search")
@page_permission_required("change_settings")
def search_page():
    return SEARCH_HTML, 200, {"Cache-Control": "no-store"}


@app.get("/admin/search/api")
@permission_required("change_settings")
def search_data():
    like = "%" + str(request.args.get("q", "")).strip()[:100] + "%"
    hits = _settings_run("SELECT ts, name, body FROM guard_history WHERE body LIKE %s OR name LIKE %s "
                         "ORDER BY ts DESC LIMIT 100", (like, like), fetch=True) or []
    activity = _settings_run("SELECT created_at, username, action, detail FROM panel_activity "
                             "ORDER BY created_at DESC LIMIT 100", fetch=True) or []
    return jsonify({"ok": True, "hits": [list(r) for r in hits], "activity": [list(r) for r in activity]})


def db_schema():
    import message_log
    if message_log._use_pg():
        rows = _settings_run("SELECT table_name, column_name FROM information_schema.columns "
                             "WHERE table_schema = current_schema() ORDER BY ordinal_position", fetch=True)
    else:
        rows = []
        for (table,) in _settings_run("SELECT name FROM sqlite_master WHERE type = 'table' "
                                      "AND name NOT LIKE 'sqlite_%%'", fetch=True):
            rows += [(table, col[1]) for col in _settings_run('PRAGMA table_info("%s")' % table, fetch=True)]
    schema = {}
    for table, column in rows:
        schema.setdefault(table, []).append(column)
    return schema


BACKUP_BODY = r'''<section class="card"><h2>پشتیبان‌گیری</h2>
<p class="muted">فایل شامل پیام‌ها و اطلاعات ورود پنل است؛ آن را برای کسی نفرستید.</p>
<a class="btn primary" href="/admin/backup/download">دانلود پشتیبان</a></section>
<section class="card"><h2>بازیابی</h2><p class="muted">اطلاعات فعلی با محتوای فایل جایگزین می‌شود.</p>
<input id="file" type="file" accept=".json"><button class="btn small" type="button" id="restore">بازیابی</button><div id="status" class="muted"></div></section>'''
BACKUP_SCRIPT = r'''
let sure=false;const b=document.getElementById('restore'),st=document.getElementById('status');
b.onclick=async()=>{const f=document.getElementById('file').files[0];if(!f){st.textContent='اول فایل را انتخاب کنید';return}
if(!sure){sure=true;b.textContent='برای تأیید دوباره بزنید';return}sure=false;b.textContent='بازیابی';st.textContent='در حال بازیابی…';
const r=await fetch('/admin/backup/restore',{method:'POST',headers:{'Content-Type':'application/json'},body:await f.text()});const d=await r.json();st.textContent=d.ok?('بازیابی شد: '+d.rows+' ردیف'):d.error};'''
BACKUP_HTML = _panel_page("پشتیبان", "backup", BACKUP_BODY, BACKUP_SCRIPT)


@app.get("/admin/backup")
@page_permission_required("change_settings")
def backup_page():
    return BACKUP_HTML, 200, {"Cache-Control": "no-store"}


@app.get("/admin/backup/download")
@permission_required("change_settings")
def backup_download():
    if current_panel_role() != "owner":
        return jsonify({"ok": False, "error": "فقط مالک پنل"}), 403
    tables = {}
    for table, columns in db_schema().items():
        quoted = ", ".join('"%s"' % c for c in columns)
        rows = _settings_run('SELECT %s FROM "%s"' % (quoted, table), fetch=True) or []
        tables[table] = {"columns": columns, "rows": [list(r) for r in rows]}
    log_panel_action("backup_download", "")
    body = json.dumps({"tables": tables}, ensure_ascii=False, default=str)
    name = "chatgooz-backup-%s.json" % datetime.now(timezone.utc).date().isoformat()
    return body, 200, {"Content-Type": "application/json; charset=utf-8",
                       "Content-Disposition": "attachment; filename=" + name, "Cache-Control": "no-store"}


@app.post("/admin/backup/restore")
@permission_required("change_settings")
def backup_restore():
    if current_panel_role() != "owner":
        return jsonify({"ok": False, "error": "فقط مالک پنل"}), 403
    schema = db_schema()
    try:
        tables = request.get_json(force=True)["tables"]
        plan = []
        for table, data in tables.items():
            columns, rows = data["columns"], data["rows"]
            if table not in schema:
                continue
            if not set(columns) <= set(schema[table]) or any(len(r) != len(columns) for r in rows):
                raise ValueError(table)
            plan.append((table, columns, rows))
        if not plan:
            raise ValueError("empty")
    except Exception:
        return jsonify({"ok": False, "error": "فایل پشتیبان معتبر نیست"}), 400
    total = 0
    try:
        import message_log
        for table, columns, rows in plan:
            _settings_run('DELETE FROM "%s"' % table)
            sql = 'INSERT INTO "%s" (%s) VALUES (%s)' % (
                table, ", ".join('"%s"' % c for c in columns), ", ".join(["%s"] * len(columns)))
            for row in rows:
                _settings_run(sql, tuple(row))
                total += 1
            if message_log._use_pg() and "id" in columns and rows:
                _settings_run("SELECT setval(pg_get_serial_sequence(%%s, 'id'), (SELECT MAX(id) FROM \"%s\")) "
                              "WHERE pg_get_serial_sequence(%%s, 'id') IS NOT NULL" % table, (table, table), fetch=True)
    except Exception:
        log.exception("Restore failed.")
        return jsonify({"ok": False, "error": "بازیابی کامل نشد؛ فایل را نگه دارید و دوباره تلاش کنید"}), 500
    log_panel_action("backup_restore", "rows=%s" % total)
    return jsonify({"ok": True, "rows": total})


CHAT_BODY = r'''<style>#box{background:#121413;border-radius:16px;padding:10px;height:60vh;overflow-y:auto}
.row{display:flex;gap:8px;margin:10px 0;align-items:flex-end;direction:ltr}.row.me{flex-direction:row-reverse}
.av{width:36px;height:36px;border-radius:50%;background:#8a6a55;color:#fff;display:flex;align-items:center;justify-content:center;flex:none}
.bub{direction:rtl;background:#242624;color:#f6dcc0;border-radius:16px;padding:8px 12px;max-width:78%;overflow-wrap:anywhere;white-space:pre-wrap}
.nm{color:#c9a08a;font-weight:bold}.q{border-right:3px solid #c9a08a;padding:2px 8px;margin:4px 0;opacity:.75;font-size:13px}.tm{font-size:11px;opacity:.6;text-align:left}</style>
<section class="card"><select id="group"></select><div id="box"></div><div id="target" class="muted"></div>
<textarea id="text" rows="2" placeholder="پیام از طرف ربات"></textarea><button class="btn primary" type="button" id="send">ارسال</button><div id="status" class="muted"></div></section>'''
CHAT_SCRIPT = r'''
const $=i=>document.getElementById(i);let reply='',last='';
function el(c,t){const e=document.createElement('div');e.className=c;if(t)e.textContent=t;return e}
async function load(){const d=await (await fetch('/admin/chat/api?chat_id='+encodeURIComponent($('group').value))).json();
if(!d.ok){$('status').textContent=d.error;return}
for(const g of d.groups)if(![...$('group').options].some(o=>o.value===g[0])){const o=document.createElement('option');o.value=g[0];o.textContent=g[1];$('group').append(o)}
const sig=JSON.stringify(d.messages);if(sig===last)return;last=sig;const box=$('box'),down=box.scrollHeight-box.scrollTop-box.clientHeight<80||!box.children.length;box.replaceChildren();
const by={};for(const m of d.messages)by[m.id]=m;
for(const m of d.messages){const row=el('row'+(m.bot?' me':'')),b=el('bub');b.append(el('nm',m.name));
if(m.reply){const q=by[m.reply];b.append(el('q',q?q.name+': '+q.body.slice(0,80):'پاسخ به یک پیام قدیمی'))}
b.append(el('',m.body),el('tm',new Date(m.ts*1000).toLocaleTimeString('fa-IR',{hour:'2-digit',minute:'2-digit'})));
b.onclick=()=>{reply=m.id;$('target').textContent='↩ پاسخ به '+m.name+' (برای لغو اینجا بزنید)'};row.append(el('av',m.name.slice(0,1)),b);box.append(row)}
if(down)box.scrollTop=box.scrollHeight}
$('target').onclick=()=>{reply='';$('target').textContent=''};
$('group').onchange=()=>{reply='';last='';$('target').textContent='';load()};
$('send').onclick=async()=>{const r=await fetch('/admin/chat/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({chat_id:$('group').value,text:$('text').value,reply_to:reply})});
const d=await r.json();$('status').textContent=d.ok?'ارسال شد':d.error;if(d.ok){$('text').value='';reply='';$('target').textContent='';load()}};
load();setInterval(load,5000);'''
CHAT_HTML = _panel_page("گفتگو", "chat", CHAT_BODY, CHAT_SCRIPT)


def shown_name(user, name, nicknames):
    return nicknames.get(user) or ("کاربر …" + user[-4:] if name == user else name)


@app.get("/admin/chat")
@page_permission_required("change_settings")
def chat_page():
    return CHAT_HTML, 200, {"Cache-Control": "no-store"}


@app.get("/admin/chat/api")
@permission_required("change_settings")
def chat_data():
    ids = [r[0] for r in _settings_run("SELECT DISTINCT chat_id FROM guard_chatlog", fetch=True) or []]
    chat = request.args.get("chat_id") or (ids[0] if ids else "")
    nick = dict(_settings_run("SELECT user_id, name FROM guard_names", fetch=True) or [])
    rows = _settings_run("SELECT ts, message_id, user_id, name, body, reply_to, from_bot FROM guard_chatlog "
                         "WHERE chat_id = %s ORDER BY ts DESC LIMIT 200", (chat,), fetch=True) or []
    messages = [{"ts": r[0], "id": r[1], "name": shown_name(r[2], r[3], nick), "body": r[4], "reply": r[5],
                 "bot": r[6]} for r in reversed(list(rows))]
    owners = {r[0] for r in _settings_run("SELECT user_id FROM guard_owner", fetch=True) or []}
    labels = []
    for i in ids:
        if is_group_chat(i):
            labels.append([i, "👥 " + group_label(i)])
            continue
        who = _settings_run("SELECT user_id, name FROM guard_chatlog WHERE chat_id = %s AND from_bot = 0 "
                            "ORDER BY ts DESC LIMIT 1", (i,), fetch=True)
        user, name = who[0] if who else (i, i)
        labels.append([i, "👤 پیوی " + shown_name(user, name, nick) + (" (مالک گروه)" if user in owners else "")])
    return jsonify({"ok": True, "groups": labels, "messages": messages})


@app.post("/admin/chat/api")
@permission_required("send_messages")
def chat_send():
    data = request.get_json(silent=True) or {}
    chat, text, reply = (str(data.get(k) or "").strip() for k in ("chat_id", "text", "reply_to"))
    if not chat or not text or len(text) > 2000:
        return jsonify({"ok": False, "error": "گروه و متن پیام را وارد کنید"}), 400
    payload = {"chat_id": chat, "text": text}
    if reply:
        payload["reply_to_message_id"] = reply
    try:
        result = api("sendMessage", payload) or {}
    except Exception:
        log.exception("Panel reply failed.")
        return jsonify({"ok": False, "error": "ارسال نشد"}), 502
    sent = result.get("data") if isinstance(result.get("data"), dict) else result
    chat_log(chat, sent.get("message_id"), "bot", "چت گوز", text, reply, 1)
    log_panel_action("panel_reply", chat[-6:])
    return jsonify({"ok": True})


@app.post("/admin/members/api/name")
@permission_required("manage_members")
def member_name():
    data = request.get_json(silent=True) or {}
    user, name = str(data.get("user_id") or ""), str(data.get("name") or "").strip()[:60]
    _settings_run("DELETE FROM guard_names WHERE user_id = %s", (user,))
    if user and name:
        _settings_run("INSERT INTO guard_names (user_id, name) VALUES (%s, %s)", (user, name))
    return jsonify({"ok": True})


STATS_BODY = r'''<section class="card"><h2>گزارش‌های تخلف</h2><div id="reports"></div></section>'''
STATS_SCRIPT = r'''
(async()=>{const box=document.getElementById('reports');const d=await (await fetch('/admin/stats/api')).json();if(!d.ok){box.textContent=d.error;return}
for(const r of d.reports){const p=document.createElement('p');p.textContent=r[1]+' از '+r[2]+' گزارش داد: '+r[3];box.append(p)}if(!d.reports.length)box.textContent='گزارشی نیست.'})();'''
STATS_HTML = _panel_page("گزارش تخلف", "stats", STATS_BODY, STATS_SCRIPT)


@app.get("/admin/stats")
@page_permission_required("change_settings")
def stats_page():
    return STATS_HTML, 200, {"Cache-Control": "no-store"}


@app.get("/admin/stats/api")
@permission_required("change_settings")
def stats_data():
    nick = dict(_settings_run("SELECT user_id, name FROM guard_names", fetch=True) or [])
    top = _settings_run("SELECT user_id, name, messages FROM guard_members ORDER BY messages DESC LIMIT 10", fetch=True)
    days = _settings_run("SELECT ts / 86400, COUNT(*) FROM guard_chatlog WHERE from_bot = 0 AND ts > %s "
                         "GROUP BY ts / 86400 ORDER BY 1", (int(time.time()) - 7 * 86400,), fetch=True)
    reports = _settings_run("SELECT ts, reporter, target, body FROM guard_reports ORDER BY ts DESC LIMIT 50", fetch=True)
    return jsonify({"ok": True, "top": [[shown_name(r[0], r[1], nick), r[2]] for r in top or []],
                    "days": [list(r) for r in days or []], "reports": [list(r) for r in reports or []]})


@app.get("/")
def home():
    return jsonify({"ok": True, "service": "rubika-ai-chatbot",
                    "rubika_token_configured": bool(TOKEN), "faq_questions": len(FAQ)})

@app.get("/health")
def health():
    return jsonify({"ok": True, "service": "rubika-ai-chatbot",
                    "polling": bool(TOKEN), "faq_questions": len(FAQ)})

def start_worker():
    threading.Thread(target=poll_loop, daemon=True).start()

if __name__ == "__main__":
    if TOKEN:
        start_worker()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "10000")))
else:
    if TOKEN:
        start_worker()
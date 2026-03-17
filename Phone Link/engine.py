# -*- coding: utf-8 -*-
"""
T101 v5.0 — Core Engine
Barcha login, ma'lumot, proxy, scheduler logikasi shu yerda.
Desktop, Web va Telegram bot bir xil engine ishlatadi.
"""
import json, time, random, datetime, threading, itertools, hashlib, shutil, zipfile
from pathlib import Path
from typing import Optional, List, Callable

import requests
from bs4 import BeautifulSoup
import openpyxl

# ─── PATHS ───────────────────────────────────────────────────────────────────
BASE_DIR      = Path.home() / "T101_Data"
BASE_DIR.mkdir(exist_ok=True)
ACCOUNTS_FILE = BASE_DIR / "accounts.json"
SETTINGS_FILE = BASE_DIR / "settings.json"
ADMIN_FILE    = BASE_DIR / "admin.json"
LOG_FILE      = BASE_DIR / "activity.log"

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
MAX_ACCOUNTS = 10


# ══════════════════════════════════════════════════════════════════════════════
#  LOG MANAGER
# ══════════════════════════════════════════════════════════════════════════════
class LogManager:
    MAX_LINES = 3000
    _listeners: List[Callable] = []

    def add_listener(self, fn): self._listeners.append(fn)
    def remove_listener(self, fn):
        try: self._listeners.remove(fn)
        except ValueError: pass

    def write(self, action: str, detail: str = ""):
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        entry = {"ts": ts, "action": action, "detail": detail}
        line = f"[{ts}]  {action:<30}  {detail}\n"
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(line)
            self._trim()
        except Exception:
            pass
        for fn in list(self._listeners):
            try: fn(entry)
            except Exception: pass

    def _trim(self):
        try:
            lines = LOG_FILE.read_text("utf-8").splitlines(keepends=True)
            if len(lines) > self.MAX_LINES:
                LOG_FILE.write_text("".join(lines[-self.MAX_LINES:]), encoding="utf-8")
        except Exception: pass

    def read_recent(self, n=200) -> List[dict]:
        result = []
        try:
            for line in LOG_FILE.read_text("utf-8").splitlines()[-n:]:
                parts = line.split("  ", 2)
                if len(parts) >= 2:
                    ts = parts[0].strip("[]")
                    action = parts[1].strip() if len(parts) > 1 else ""
                    detail = parts[2].strip() if len(parts) > 2 else ""
                    result.append({"ts": ts, "action": action, "detail": detail})
        except Exception: pass
        return list(reversed(result))

    def clear(self):
        try: LOG_FILE.write_text("", encoding="utf-8")
        except Exception: pass

log = LogManager()


# ══════════════════════════════════════════════════════════════════════════════
#  ADMIN MANAGER
# ══════════════════════════════════════════════════════════════════════════════
class AdminManager:
    def __init__(self):
        self.data = self._load()

    def _default(self):
        return {
            "pin": "1234", "pin_enabled": False,
            "url_login": "https://login.emaktab.uz/login",
            "passwords": ["12345678", "87654321"],
            "telegram_token": "8039117903:AAHvv917qqSSdeIun6J-K9CatUq3PMChNHU",
            "telegram_chat_id": "5228007437",
            "twocaptcha_key": "",
            "proxies": []
        }

    def _load(self):
        d = self._default()
        if ADMIN_FILE.exists():
            try: d.update(json.loads(ADMIN_FILE.read_text("utf-8")))
            except Exception: pass
        return d

    def save(self):
        ADMIN_FILE.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")

    def check_pin(self, pin): return pin == self.data.get("pin","1234")
    def is_pin_enabled(self): return self.data.get("pin_enabled", False)
    def set_pin(self, p): self.data["pin"]=p; self.data["pin_enabled"]=True; self.save()
    def disable_pin(self): self.data["pin_enabled"]=False; self.save()
    def get_url(self): return self.data.get("url_login","https://login.emaktab.uz/login")
    def set_url(self, u): self.data["url_login"]=u.strip(); self.save()
    def get_passwords(self): return list(self.data.get("passwords",["12345678","87654321"]))
    def set_passwords(self, lst): self.data["passwords"]=[p.strip() for p in lst if p.strip()]; self.save()
    def get_proxies(self): return list(self.data.get("proxies",[]))
    def set_proxies(self, lst): self.data["proxies"]=[p.strip() for p in lst if p.strip()]; self.save()
    def get_tg_token(self): return self.data.get("telegram_token","")
    def get_tg_chat(self): return self.data.get("telegram_chat_id","")
    def set_tg(self, token, chat): self.data["telegram_token"]=token; self.data["telegram_chat_id"]=chat; self.save()
    def get_2captcha_key(self): return self.data.get("twocaptcha_key","")
    def set_2captcha_key(self, k): self.data["twocaptcha_key"]=k; self.save()


# ══════════════════════════════════════════════════════════════════════════════
#  PROXY POOL
# ══════════════════════════════════════════════════════════════════════════════
class ProxyPool:
    def __init__(self, proxies: List[str]):
        self._proxies = proxies
        self._cycle = itertools.cycle(proxies) if proxies else None
        self._lock = threading.Lock()
        self._bad: set = set()
        self.enabled = bool(proxies)

    def get(self) -> Optional[dict]:
        if not self._cycle: return None
        with self._lock:
            for _ in range(len(self._proxies)):
                p = next(self._cycle)
                if p not in self._bad:
                    return {"http": p, "https": p}
        return None

    def mark_bad(self, proxy_dict):
        if proxy_dict:
            self._bad.add(proxy_dict.get("http",""))

    def reset(self): self._bad.clear()

    @staticmethod
    def build(admin_mgr: AdminManager) -> "ProxyPool":
        return ProxyPool(admin_mgr.get_proxies())


# ══════════════════════════════════════════════════════════════════════════════
#  CAPTCHA HELPER
# ══════════════════════════════════════════════════════════════════════════════
class CaptchaHelper:
    def __init__(self, api_key: str):
        self.api_key = api_key

    def solve_image(self, image_bytes: bytes) -> Optional[str]:
        if not self.api_key:
            return None
        try:
            import base64
            b64 = base64.b64encode(image_bytes).decode()
            r = requests.post("http://2captcha.com/in.php", data={
                "key": self.api_key, "method": "base64", "body": b64, "json": 1
            }, timeout=15)
            data = r.json()
            if data.get("status") != 1: return None
            task_id = data["request"]
            for _ in range(20):
                time.sleep(3)
                res = requests.get(f"http://2captcha.com/res.php?key={self.api_key}&action=get&id={task_id}&json=1", timeout=10).json()
                if res.get("status") == 1: return res["request"]
                if res.get("request") == "ERROR_CAPTCHA_UNSOLVABLE": return None
        except Exception:
            pass
        return None


# ══════════════════════════════════════════════════════════════════════════════
#  DATA MANAGERS
# ══════════════════════════════════════════════════════════════════════════════
class AccountManager:
    def __init__(self):
        self.accounts = self._load()
        if not self.accounts:
            self.accounts = [{"id": 0, "name": "1-Akkaunt"}]
            self._save()
        self.current_id = self.accounts[0]["id"]

    def _load(self):
        if ACCOUNTS_FILE.exists():
            try: return json.loads(ACCOUNTS_FILE.read_text("utf-8"))
            except Exception: pass
        return []

    def _save(self):
        ACCOUNTS_FILE.write_text(json.dumps(self.accounts, ensure_ascii=False, indent=2), encoding="utf-8")

    def get_dir(self, acc_id=None):
        if acc_id is None: acc_id = self.current_id
        d = BASE_DIR / f"acc_{acc_id}"; d.mkdir(exist_ok=True); return d

    def add(self, name):
        if len(self.accounts) >= MAX_ACCOUNTS: return False, "Limit!"
        new_id = max(a["id"] for a in self.accounts) + 1
        self.accounts.append({"id": new_id, "name": name}); self._save()
        return True, new_id

    def rename(self, acc_id, name):
        for a in self.accounts:
            if a["id"] == acc_id: a["name"] = name
        self._save()

    def delete(self, acc_id):
        if len(self.accounts) <= 1: return False, "Kamida 1 ta kerak!"
        self.accounts = [a for a in self.accounts if a["id"] != acc_id]; self._save()
        if self.current_id == acc_id: self.current_id = self.accounts[0]["id"]
        return True, ""

    def switch(self, acc_id): self.current_id = acc_id
    def current(self):
        for a in self.accounts:
            if a["id"] == self.current_id: return a
        return self.accounts[0]

    def all_accounts(self): return list(self.accounts)


class StatsManager:
    def __init__(self, acc_dir):
        self.file = acc_dir / "statistics.json"
        self.data = self._load()
        self._cleanup()

    def _load(self):
        if self.file.exists():
            try: return json.loads(self.file.read_text("utf-8"))
            except Exception: pass
        return {}

    def _save(self): self.file.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _cleanup(self):
        cutoff = (datetime.datetime.now() - datetime.timedelta(days=30)).strftime("%Y-%m-%d")
        self.data = {k: v for k,v in self.data.items() if k >= cutoff}; self._save()

    def record(self, status):
        today = datetime.datetime.now().strftime("%Y-%m-%d")
        if today not in self.data: self.data[today] = {"success": 0, "fail": 0}
        self.data[today][status] = self.data[today].get(status, 0) + 1; self._save()

    def get_all(self): return dict(sorted(self.data.items()))

    def totals(self):
        s = sum(v.get("success",0) for v in self.data.values())
        f = sum(v.get("fail",0) for v in self.data.values())
        return s, f


class FailedManager:
    def __init__(self, acc_dir):
        self.file = acc_dir / "failed.json"
        self.data = self._load()

    def _load(self):
        if self.file.exists():
            try: return json.loads(self.file.read_text("utf-8"))
            except Exception: pass
        return []

    def _save(self): self.file.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")

    def add(self, login, ts):
        for d in self.data:
            if d["login"]==login: d["last_try"]=ts; d["status"]="fail"; self._save(); return
        self.data.append({"login":login,"last_try":ts,"status":"fail"}); self._save()

    def mark_success(self, login, ts):
        for d in self.data:
            if d["login"]==login: d["last_try"]=ts; d["status"]="success"; self._save(); return

    def remove(self, login):
        self.data = [x for x in self.data if x["login"]!=login]; self._save()

    def clear(self): self.data=[]; self._save()
    def get_all(self): return list(self.data)


def load_students(acc_dir):
    f = acc_dir / "students.json"
    if f.exists():
        try: return json.loads(f.read_text("utf-8"))
        except Exception: pass
    return []

def save_students(acc_dir, students):
    (acc_dir/"students.json").write_text(json.dumps(students, ensure_ascii=False, indent=2), encoding="utf-8")

def load_resume(acc_dir):
    f = acc_dir / "resume.json"
    if f.exists():
        try: return json.loads(f.read_text("utf-8"))
        except Exception: pass
    return None

def save_resume(acc_dir, idx): (acc_dir/"resume.json").write_text(json.dumps({"last_index":idx}), encoding="utf-8")
def clear_resume(acc_dir):
    f = acc_dir/"resume.json"
    if f.exists(): f.unlink()


# ══════════════════════════════════════════════════════════════════════════════
#  LOGIN ENGINE (thread-safe, signal-based)
# ══════════════════════════════════════════════════════════════════════════════
class LoginEngine:
    """
    Asosiy login dvigatel. Desktop (QThread), Web (thread), Bot ham ishlata oladi.
    on_result(index, login, status, timestamp)
    on_progress(index)
    on_finished(ok, fail, total)
    """
    def __init__(self, admin_mgr: AdminManager):
        self.admin_mgr = admin_mgr
        self._thread: Optional[threading.Thread] = None
        self._stop_flag = threading.Event()
        self.running = False

        # Callbacks
        self.on_result:   Optional[Callable] = None
        self.on_progress: Optional[Callable] = None
        self.on_finished: Optional[Callable] = None
        self.on_log:      Optional[Callable] = None

        self._proxy_pool: Optional[ProxyPool] = None
        self._captcha: Optional[CaptchaHelper] = None

    def _rebuild_helpers(self):
        self._proxy_pool = ProxyPool.build(self.admin_mgr)
        self._captcha = CaptchaHelper(self.admin_mgr.get_2captcha_key())

    def start(self, students: list, start_index=0, single_index=None,
              min_delay=2, max_delay=5, max_retries=2, parallel=1):
        if self.running: return False
        self._rebuild_helpers()
        self._stop_flag.clear()
        self.running = True
        self._thread = threading.Thread(
            target=self._run,
            args=(students, start_index, single_index, min_delay, max_delay, max_retries),
            daemon=True
        )
        self._thread.start()
        return True

    def stop(self): self._stop_flag.set()

    def _try_login(self, session, login, password):
        url = self.admin_mgr.get_url()
        try:
            proxy = self._proxy_pool.get() if self._proxy_pool else None
            resp = session.get(url, timeout=20, proxies=proxy)
            soup = BeautifulSoup(resp.text, "html.parser")
            payload = {}
            for inp in soup.find_all("input"):
                if inp.get("name"): payload[inp.get("name")] = inp.get("value","")
            payload["login"] = str(login)
            payload["password"] = str(password)

            # Captcha tekshirish
            cap_img = soup.find("img", class_="captcha-image")
            if cap_img and self._captcha and self._captcha.api_key:
                src = cap_img.get("src","")
                if not src.startswith("http"): src = url.rsplit("/",1)[0] + "/" + src.lstrip("/")
                try:
                    ir = session.get(src, timeout=15, proxies=proxy)
                    code = self._captcha.solve_image(ir.content)
                    if code: payload["captchaInput"] = code
                except Exception: pass

            post = session.post(url, data=payload, timeout=20, allow_redirects=True, proxies=proxy)
            return "userfeed" in post.url or "feed" in post.url
        except Exception:
            if proxy: self._proxy_pool.mark_bad(proxy)
            return None

    def _login_one(self, student, max_retries):
        login = student.get("login","")
        passwords = [str(student["password"])] + self.admin_mgr.get_passwords() if student.get("password") else self.admin_mgr.get_passwords()
        session = requests.Session()
        session.headers.update({"User-Agent": USER_AGENT})
        for _ in range(max_retries):
            if self._stop_flag.is_set(): return False
            for pw in passwords:
                r = self._try_login(session, login, pw)
                if r is True: return True
                time.sleep(0.4)
            time.sleep(1)
        return False

    def _run(self, students, start_index, single_index, min_delay, max_delay, max_retries):
        idxs = [single_index] if single_index is not None else range(start_index, len(students))
        ok_count = 0; fail_count = 0
        for i in idxs:
            if self._stop_flag.is_set(): break
            login = students[i].get("login","")
            success = self._login_one(students[i], max_retries)
            ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            status = "success" if success else "fail"
            if success: ok_count += 1
            else: fail_count += 1
            if self.on_result:
                try: self.on_result(i, login, status, ts)
                except Exception: pass
            if self.on_progress:
                try: self.on_progress(i)
                except Exception: pass
            log.write(f"LOGIN_{status.upper()}", login)
            if single_index is None:
                time.sleep(random.uniform(min_delay, max_delay))

        self.running = False
        if self.on_finished:
            try: self.on_finished(ok_count, fail_count, len(list(idxs)))
            except Exception: pass
        log.write("SESSION_FINISHED", f"Kirdi:{ok_count} Kirmadi:{fail_count}")


# ══════════════════════════════════════════════════════════════════════════════
#  APP STATE (singleton — Web va Bot uchun umumiy holat)
# ══════════════════════════════════════════════════════════════════════════════
class AppState:
    """
    Bitta global holat. Barcha komponentlar (web, bot, desktop) shu orqali ishlaydi.
    """
    def __init__(self):
        self.admin_mgr   = AdminManager()
        self.acc_mgr     = AccountManager()
        self.engine      = LoginEngine(self.admin_mgr)
        self._load_account_data()

        self._event_listeners: List[Callable] = []
        self.engine.on_result   = self._on_result
        self.engine.on_progress = self._on_progress
        self.engine.on_finished = self._on_finished

        # Scheduler
        self._scheduler_jobs: dict = {}

    def _load_account_data(self):
        d = self.acc_mgr.get_dir()
        self.students   = load_students(d)
        self.stats_mgr  = StatsManager(d)
        self.failed_mgr = FailedManager(d)
        self._resume    = load_resume(d)

    def switch_account(self, acc_id):
        self.acc_mgr.switch(acc_id)
        self._load_account_data()
        log.write("ACCOUNT_SWITCHED", self.acc_mgr.current()["name"])
        self._emit("account_switched", {"id": acc_id, "name": self.acc_mgr.current()["name"]})

    def save_students(self):
        save_students(self.acc_mgr.get_dir(), self.students)

    # ── Events ────────────────────────────────────────────────────────────────
    def add_listener(self, fn): self._event_listeners.append(fn)
    def remove_listener(self, fn):
        try: self._event_listeners.remove(fn)
        except ValueError: pass

    def _emit(self, event: str, data: dict):
        payload = {"event": event, "data": data}
        for fn in list(self._event_listeners):
            try: fn(payload)
            except Exception: pass

    # ── Login callbacks ───────────────────────────────────────────────────────
    def _on_result(self, index, login, status, ts):
        if index < len(self.students):
            self.students[index]["status"] = status
            self.students[index]["last_time"] = ts
        self.stats_mgr.record(status)
        if status == "success":
            self.failed_mgr.remove(login)
        else:
            self.failed_mgr.add(login, ts)
        self.save_students()
        save_resume(self.acc_mgr.get_dir(), index)
        self._emit("result", {"index": index, "login": login, "status": status, "ts": ts})
        self._emit("badges", self._badges())

    def _on_progress(self, index):
        self._emit("progress", {"index": index, "total": len(self.students)})

    def _on_finished(self, ok, fail, total):
        clear_resume(self.acc_mgr.get_dir())
        self._emit("finished", {"ok": ok, "fail": fail, "total": total})
        # Telegram notification
        self._send_tg(f"✅ T101 sessiya tugadi!\nKirdi: {ok} | Kirmadi: {fail} | Jami: {total}")

    # ── Actions ───────────────────────────────────────────────────────────────
    def start_login(self, from_index=0, single_index=None):
        if self.engine.running: return False, "Allaqachon ishlayapti!"
        d = self.acc_mgr.get_dir()
        r = load_resume(d)
        resume_idx = r["last_index"] if r and single_index is None else None
        start = resume_idx + 1 if resume_idx is not None and from_index == 0 else from_index

        d_min = _settings.get("min_delay", 2)
        d_max = _settings.get("max_delay", 5)
        retries = _settings.get("max_retries", 2)
        parallel = _settings.get("parallel", 1)

        self.engine.start(self.students, start_index=start, single_index=single_index,
                          min_delay=d_min, max_delay=d_max, max_retries=retries, parallel=parallel)
        log.write("SESSION_START", f"{len(self.students)} ta, {start+1}-dan")
        self._emit("started", {"from_index": start, "total": len(self.students)})
        return True, f"{start+1}-o'quvchidan boshlandi"

    def stop_login(self):
        self.engine.stop()
        log.write("SESSION_STOP", "Foydalanuvchi to'xtatdi")

    def import_excel(self, file_path: str) -> tuple:
        try:
            wb = openpyxl.load_workbook(file_path); ws = wb.active
            headers = [str(c.value).strip().lower() if c.value else "" for c in next(ws.iter_rows())]
            if "login" not in headers: return False, "'login' ustuni topilmadi!"
            lc = headers.index("login")
            pc = headers.index("parol") if "parol" in headers else None
            students = []
            for row in ws.iter_rows(min_row=2, values_only=True):
                if row[lc]:
                    s = {"login": str(row[lc]).strip()}
                    if pc is not None and row[pc]: s["password"] = str(row[pc]).strip()
                    students.append(s)
            self.students = students; self.save_students()
            clear_resume(self.acc_mgr.get_dir())
            log.write("IMPORT_EXCEL", f"{len(students)} ta o'quvchi")
            self._emit("imported", {"count": len(students)})
            self._emit("badges", self._badges())
            return True, f"{len(students)} ta o'quvchi yuklandi"
        except Exception as e:
            return False, str(e)

    def get_status(self) -> dict:
        return {
            "running": self.engine.running,
            "account": self.acc_mgr.current(),
            "badges": self._badges(),
            "schedule": list(self._scheduler_jobs.keys()),
        }

    def _badges(self) -> dict:
        total   = len(self.students)
        success = sum(1 for s in self.students if s.get("status")=="success")
        fail    = sum(1 for s in self.students if s.get("status")=="fail")
        return {"total": total, "success": success, "fail": fail, "pending": total-success-fail}

    def get_students(self) -> list: return list(self.students)
    def get_stats(self) -> dict: return self.stats_mgr.get_all()
    def get_failed(self) -> list: return self.failed_mgr.get_all()

    def add_manual_login(self, login: str) -> tuple:
        if login in [s["login"] for s in self.students]:
            return False, f"'{login}' allaqachon bor"
        self.students.append({"login": login}); self.save_students()
        self._emit("badges", self._badges())
        return True, f"'{login}' qo'shildi"

    def clear_students(self):
        self.students = []; self.save_students(); clear_resume(self.acc_mgr.get_dir())
        self._emit("badges", self._badges())

    # ── Telegram notification ─────────────────────────────────────────────────
    def _send_tg(self, text: str):
        token = self.admin_mgr.get_tg_token()
        chat  = self.admin_mgr.get_tg_chat()
        if not token or not chat: return
        try:
            requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                         json={"chat_id": chat, "text": text, "parse_mode": "HTML"},
                         timeout=8)
        except Exception: pass

    # ── Scheduler ─────────────────────────────────────────────────────────────
    def schedule_daily(self, hour: int, minute: int, acc_id: Optional[int] = None):
        key = f"{acc_id or self.acc_mgr.current_id}_{hour:02d}{minute:02d}"
        self._scheduler_jobs[key] = {"hour": hour, "minute": minute, "acc_id": acc_id or self.acc_mgr.current_id}
        self._save_schedules()
        log.write("SCHEDULE_ADD", f"{hour:02d}:{minute:02d}")
        return key

    def remove_schedule(self, key: str):
        self._scheduler_jobs.pop(key, None)
        self._save_schedules()

    def _save_schedules(self):
        (BASE_DIR/"schedules.json").write_text(json.dumps(self._scheduler_jobs, ensure_ascii=False, indent=2), encoding="utf-8")

    def load_schedules(self):
        f = BASE_DIR/"schedules.json"
        if f.exists():
            try: self._scheduler_jobs = json.loads(f.read_text("utf-8"))
            except Exception: pass

    def backup(self, dest_path: str) -> tuple:
        try:
            with zipfile.ZipFile(dest_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for f in BASE_DIR.rglob("*"):
                    if f.is_file() and not f.name.endswith(".zip"):
                        zf.write(f, f.relative_to(BASE_DIR.parent))
            log.write("BACKUP", dest_path)
            return True, dest_path
        except Exception as e:
            return False, str(e)

    def restore(self, zip_path: str) -> tuple:
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(BASE_DIR.parent)
            log.write("RESTORE", zip_path)
            self._load_account_data()
            return True, "Tiklandi"
        except Exception as e:
            return False, str(e)


# ── Global settings ───────────────────────────────────────────────────────────
class _Settings:
    def __init__(self):
        self._d = {"min_delay":2,"max_delay":5,"max_retries":2,"parallel":1,"sound":True,"notify":True}
        if SETTINGS_FILE.exists():
            try: self._d.update(json.loads(SETTINGS_FILE.read_text("utf-8")))
            except Exception: pass
    def get(self, k, default=None): return self._d.get(k, default)
    def set(self, k, v): self._d[k]=v; SETTINGS_FILE.write_text(json.dumps(self._d, ensure_ascii=False, indent=2), encoding="utf-8")

_settings = _Settings()

# Global singleton
state = AppState()

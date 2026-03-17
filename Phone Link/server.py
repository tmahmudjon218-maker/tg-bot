# -*- coding: utf-8 -*-
"""
T101 v5.0 — FastAPI Web Server
http://localhost:8765  →  Web Dashboard
WebSocket real-time updates
"""
import asyncio, json, os, shutil, datetime, threading
from pathlib import Path
from typing import Set, Optional
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from engine import state, log, _settings, BASE_DIR

app = FastAPI(title="T101 Dashboard API", version="5.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# ── WebSocket manager ─────────────────────────────────────────────────────────
class WsManager:
    def __init__(self):
        self._clients: Set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket):
        await ws.accept()
        async with self._lock:
            self._clients.add(ws)

    async def disconnect(self, ws: WebSocket):
        async with self._lock:
            self._clients.discard(ws)

    async def broadcast(self, payload: dict):
        dead = set()
        msg = json.dumps(payload, ensure_ascii=False)
        async with self._lock:
            clients = set(self._clients)
        for ws in clients:
            try: await ws.send_text(msg)
            except Exception: dead.add(ws)
        async with self._lock:
            self._clients -= dead

ws_mgr = WsManager()
_loop: Optional[asyncio.AbstractEventLoop] = None

def _on_state_event(payload: dict):
    """Engine'dan kelgan eventlarni WebSocket orqali broadcast qilish."""
    if _loop and not _loop.is_closed():
        asyncio.run_coroutine_threadsafe(ws_mgr.broadcast(payload), _loop)

def _on_log_event(entry: dict):
    if _loop and not _loop.is_closed():
        asyncio.run_coroutine_threadsafe(
            ws_mgr.broadcast({"event": "log", "data": entry}), _loop)

state.add_listener(_on_state_event)
log.add_listener(_on_log_event)

# ── Models ────────────────────────────────────────────────────────────────────
class StartReq(BaseModel):
    from_index: int = 0
    single_index: Optional[int] = None
    restart: bool = False

class AddLoginReq(BaseModel):
    login: str

class AccountReq(BaseModel):
    name: str

class RenameReq(BaseModel):
    name: str

class SettingsReq(BaseModel):
    min_delay: Optional[int] = None
    max_delay: Optional[int] = None
    max_retries: Optional[int] = None
    parallel: Optional[int] = None

class AdminSettingsReq(BaseModel):
    pin: Optional[str] = None
    pin_enabled: Optional[bool] = None
    url_login: Optional[str] = None
    passwords: Optional[list] = None
    proxies: Optional[list] = None
    telegram_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    twocaptcha_key: Optional[str] = None

class ScheduleReq(BaseModel):
    hour: int
    minute: int
    acc_id: Optional[int] = None

# ── Dashboard HTML ─────────────────────────────────────────────────────────────
DASH_FILE = Path(__file__).parent / "dashboard.html"

@app.get("/", response_class=HTMLResponse)
async def root():
    if DASH_FILE.exists():
        return HTMLResponse(DASH_FILE.read_text("utf-8"))
    return HTMLResponse("<h1>dashboard.html topilmadi</h1>")

# ── WebSocket ─────────────────────────────────────────────────────────────────
@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws_mgr.connect(ws)
    # Ulanishi bilanoq joriy holatni yuborish
    await ws.send_text(json.dumps({"event": "init", "data": _full_state()}))
    try:
        while True:
            txt = await ws.receive_text()
            try:
                msg = json.loads(txt)
                await _handle_ws_msg(msg, ws)
            except Exception:
                pass
    except WebSocketDisconnect:
        await ws_mgr.disconnect(ws)

async def _handle_ws_msg(msg: dict, ws: WebSocket):
    cmd = msg.get("cmd")
    if cmd == "ping":
        await ws.send_text(json.dumps({"event": "pong"}))
    elif cmd == "refresh":
        await ws.send_text(json.dumps({"event": "init", "data": _full_state()}))

def _full_state() -> dict:
    ts, tf = state.stats_mgr.totals()
    return {
        "status":   state.get_status(),
        "students": state.get_students(),
        "failed":   state.get_failed(),
        "stats":    state.get_stats(),
        "badges":   state._badges(),
        "accounts": state.acc_mgr.all_accounts(),
        "current_acc": state.acc_mgr.current(),
        "stats_totals": {"success": ts, "fail": tf},
        "logs":     log.read_recent(100),
        "admin": {
            "url_login": state.admin_mgr.get_url(),
            "passwords": state.admin_mgr.get_passwords(),
            "proxies":   state.admin_mgr.get_proxies(),
            "pin_enabled": state.admin_mgr.is_pin_enabled(),
            "tg_token": "***" if state.admin_mgr.get_tg_token() else "",
            "tg_chat":  state.admin_mgr.get_tg_chat(),
        },
        "settings": {
            "min_delay":   _settings.get("min_delay"),
            "max_delay":   _settings.get("max_delay"),
            "max_retries": _settings.get("max_retries"),
            "parallel":    _settings.get("parallel"),
        },
        "schedules": state._scheduler_jobs,
    }

# ── API: STATUS ───────────────────────────────────────────────────────────────
@app.get("/api/status")
async def api_status():
    return state.get_status()

# ── API: LOGIN CONTROL ────────────────────────────────────────────────────────
@app.post("/api/start")
async def api_start(req: StartReq):
    if req.restart:
        for s in state.students: s.pop("status",None); s.pop("last_time",None)
        state.save_students()
    ok, msg = state.start_login(from_index=req.from_index, single_index=req.single_index)
    return {"ok": ok, "msg": msg}

@app.post("/api/stop")
async def api_stop():
    state.stop_login()
    return {"ok": True}

# ── API: STUDENTS ─────────────────────────────────────────────────────────────
@app.get("/api/students")
async def api_students():
    return state.get_students()

@app.post("/api/students/add")
async def api_add_login(req: AddLoginReq):
    ok, msg = state.add_manual_login(req.login.strip())
    return {"ok": ok, "msg": msg}

@app.post("/api/students/clear")
async def api_clear_students():
    state.clear_students()
    return {"ok": True}

@app.post("/api/import")
async def api_import(file: UploadFile = File(...)):
    tmp = BASE_DIR / "tmp_import.xlsx"
    try:
        content = await file.read()
        tmp.write_bytes(content)
        ok, msg = state.import_excel(str(tmp))
        return {"ok": ok, "msg": msg}
    finally:
        if tmp.exists(): tmp.unlink()

@app.get("/api/export")
async def api_export():
    from io import BytesIO
    import openpyxl
    wb = openpyxl.Workbook(); ws = wb.active
    ws.title = "Natijalar"
    ws.append(["№","Login","Status","So'nggi kirish"])
    for i, s in enumerate(state.students, 1):
        st = "✅ Kirdi" if s.get("status")=="success" else ("❌ Kirmadi" if s.get("status")=="fail" else "—")
        ws.append([i, s.get("login",""), st, s.get("last_time","—")])
    path = BASE_DIR / f"eksport_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    wb.save(path)
    log.write("EXPORT", str(path))
    return FileResponse(str(path), filename=path.name,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ── API: ACCOUNTS ─────────────────────────────────────────────────────────────
@app.get("/api/accounts")
async def api_accounts():
    return state.acc_mgr.all_accounts()

@app.post("/api/accounts")
async def api_create_account(req: AccountReq):
    ok, result = state.acc_mgr.add(req.name)
    log.write("ACCOUNT_CREATED", req.name)
    return {"ok": ok, "id": result if ok else None, "msg": str(result)}

@app.put("/api/accounts/{acc_id}")
async def api_rename_account(acc_id: int, req: RenameReq):
    state.acc_mgr.rename(acc_id, req.name)
    log.write("ACCOUNT_RENAMED", req.name)
    return {"ok": True}

@app.delete("/api/accounts/{acc_id}")
async def api_delete_account(acc_id: int):
    ok, msg = state.acc_mgr.delete(acc_id)
    if ok: log.write("ACCOUNT_DELETED", str(acc_id))
    return {"ok": ok, "msg": msg}

@app.post("/api/accounts/{acc_id}/switch")
async def api_switch_account(acc_id: int):
    state.switch_account(acc_id)
    await ws_mgr.broadcast({"event": "init", "data": _full_state()})
    return {"ok": True}

# ── API: STATS ────────────────────────────────────────────────────────────────
@app.get("/api/stats")
async def api_stats():
    ts, tf = state.stats_mgr.totals()
    return {"daily": state.get_stats(), "totals": {"success": ts, "fail": tf}}

# ── API: FAILED ───────────────────────────────────────────────────────────────
@app.get("/api/failed")
async def api_failed():
    return state.get_failed()

@app.post("/api/failed/retry-all")
async def api_retry_failed():
    items = state.failed_mgr.get_all()
    only_fail = [it for it in items if it.get("status") != "success"]
    if not only_fail: return {"ok": False, "msg": "Kirmaganlar yo'q"}
    existing = {s["login"] for s in state.students}
    for it in only_fail:
        if it["login"] not in existing:
            state.students.append({"login": it["login"]})
    state.save_students()
    ok, msg = state.start_login()
    return {"ok": ok, "msg": msg}

@app.post("/api/failed/{login}/retry")
async def api_retry_one(login: str):
    idx = next((i for i, s in enumerate(state.students) if s["login"]==login), None)
    if idx is None:
        state.students.append({"login": login}); state.save_students()
        idx = len(state.students) - 1
    ok, msg = state.start_login(single_index=idx)
    return {"ok": ok, "msg": msg}

@app.delete("/api/failed/{login}")
async def api_delete_failed(login: str):
    state.failed_mgr.remove(login)
    return {"ok": True}

@app.post("/api/failed/clear")
async def api_clear_failed():
    state.failed_mgr.clear()
    return {"ok": True}

# ── API: SETTINGS ─────────────────────────────────────────────────────────────
@app.post("/api/settings")
async def api_settings(req: SettingsReq):
    if req.min_delay is not None: _settings.set("min_delay", req.min_delay)
    if req.max_delay is not None: _settings.set("max_delay", req.max_delay)
    if req.max_retries is not None: _settings.set("max_retries", req.max_retries)
    if req.parallel is not None: _settings.set("parallel", req.parallel)
    log.write("SETTINGS_CHANGED", str(req.dict()))
    return {"ok": True}

# ── API: ADMIN ────────────────────────────────────────────────────────────────
@app.post("/api/admin/verify-pin")
async def api_verify_pin(body: dict):
    if not state.admin_mgr.is_pin_enabled(): return {"ok": True}
    return {"ok": state.admin_mgr.check_pin(body.get("pin",""))}

@app.post("/api/admin/settings")
async def api_admin_settings(req: AdminSettingsReq):
    if req.pin is not None:
        if req.pin_enabled: state.admin_mgr.set_pin(req.pin)
        else: state.admin_mgr.disable_pin()
    if req.url_login is not None: state.admin_mgr.set_url(req.url_login)
    if req.passwords is not None: state.admin_mgr.set_passwords(req.passwords)
    if req.proxies is not None: state.admin_mgr.set_proxies(req.proxies)
    if req.telegram_token is not None and req.telegram_chat_id is not None:
        state.admin_mgr.set_tg(req.telegram_token, req.telegram_chat_id)
    if req.twocaptcha_key is not None: state.admin_mgr.set_2captcha_key(req.twocaptcha_key)
    log.write("ADMIN_SETTINGS_CHANGED","")
    return {"ok": True}

# ── API: SCHEDULER ────────────────────────────────────────────────────────────
@app.post("/api/schedule")
async def api_add_schedule(req: ScheduleReq):
    key = state.schedule_daily(req.hour, req.minute, req.acc_id)
    return {"ok": True, "key": key}

@app.delete("/api/schedule/{key}")
async def api_del_schedule(key: str):
    state.remove_schedule(key); return {"ok": True}

@app.get("/api/schedule")
async def api_get_schedules():
    return state._scheduler_jobs

# ── API: LOG ─────────────────────────────────────────────────────────────────
@app.get("/api/log")
async def api_log(n: int = 200):
    return log.read_recent(n)

@app.post("/api/log/clear")
async def api_log_clear():
    log.clear(); log.write("LOG_CLEARED",""); return {"ok": True}

# ── API: BACKUP ───────────────────────────────────────────────────────────────
@app.get("/api/backup")
async def api_backup():
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = str(BASE_DIR / f"backup_{ts}.zip")
    ok, result = state.backup(path)
    if ok: return FileResponse(result, filename=f"T101_backup_{ts}.zip", media_type="application/zip")
    raise HTTPException(500, result)

# ── Startup ───────────────────────────────────────────────────────────────────
@app.on_event("startup")
async def startup():
    global _loop
    _loop = asyncio.get_event_loop()
    state.load_schedules()
    # APScheduler for timed jobs
    try:
        from apscheduler.schedulers.asyncio import AsyncIOScheduler
        scheduler = AsyncIOScheduler()
        scheduler.add_job(_check_schedules, "cron", minute="*")
        scheduler.start()
        log.write("SERVER_STARTED", "http://localhost:8765")
    except ImportError:
        log.write("SERVER_STARTED", "APScheduler yo'q — jadval ishlamaydi")

async def _check_schedules():
    now = datetime.datetime.now()
    for key, job in list(state._scheduler_jobs.items()):
        if job["hour"] == now.hour and job["minute"] == now.minute:
            if not state.engine.running:
                acc_id = job.get("acc_id")
                if acc_id and acc_id != state.acc_mgr.current_id:
                    state.switch_account(acc_id)
                state.start_login()
                log.write("SCHEDULE_TRIGGERED", f"{now.hour:02d}:{now.minute:02d}")
                await ws_mgr.broadcast({"event": "schedule_triggered", "data": {"key": key}})

def run_server(host="0.0.0.0", port=8765):
    uvicorn.run(app, host=host, port=port, log_level="warning")

if __name__ == "__main__":
    run_server()

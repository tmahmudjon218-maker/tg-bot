# -*- coding: utf-8 -*-
"""
T101 v5.0 — Telegram Bot
python-telegram-bot v20+ ishlatadi.
Token: Admin paneldan sozlang.
"""
import asyncio, datetime, threading
from typing import Optional
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

from engine import state, log, BASE_DIR

# ─── HELPERS ─────────────────────────────────────────────────────────────────
def _auth(fn):
    """Faqat ruxsat berilgan chat_id dan so'rovlarni qabul qilish."""
    async def wrapper(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        allowed = state.admin_mgr.get_tg_chat()
        if allowed and str(update.effective_chat.id) != str(allowed):
            await update.message.reply_text("❌ Ruxsat yo'q!")
            return
        return await fn(update, ctx)
    return wrapper

def _badges_text() -> str:
    b = state._badges()
    return (f"📊 Hozirgi holat:\n"
            f"👥 Jami: {b['total']}\n"
            f"✅ Kirdi: {b['success']}\n"
            f"❌ Kirmadi: {b['fail']}\n"
            f"⏳ Qolgan: {b['pending']}")

def _main_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("▶️ Boshlash", callback_data="start"),
         InlineKeyboardButton("⏹ To'xtatish", callback_data="stop")],
        [InlineKeyboardButton("📊 Status", callback_data="status"),
         InlineKeyboardButton("📋 Statistika", callback_data="stats")],
        [InlineKeyboardButton("👥 Akkauntlar", callback_data="accounts"),
         InlineKeyboardButton("❌ Kirmaganlar", callback_data="failed")],
        [InlineKeyboardButton("⚡ Kirmaganlarni kirish", callback_data="retry_failed")],
    ])


# ─── COMMANDS ─────────────────────────────────────────────────────────────────
@_auth
async def cmd_start(update: Update, ctx):
    acc = state.acc_mgr.current()
    text = (f"🤖 <b>T101 Login Robot</b>\n"
            f"Versiya: v5.0\n"
            f"Faol akkaunt: <b>{acc['name']}</b>\n\n"
            f"Buyruqlar:\n"
            f"/status — joriy holat\n"
            f"/list — o'quvchilar ro'yxati\n"
            f"/add login — qo'lda login qo'shish\n"
            f"/import — Excel fayl import yo'riqnomasi\n"
            f"📎 Excel fayl yuboring — avtomatik import\n\n"
            f"/begin — loginni boshlash\n"
            f"/restart — boshidan boshlash\n"
            f"/stop — to'xtatish\n"
            f"/stats — statistika\n"
            f"/accounts — akkauntlar\n"
            f"/failed — kirmaganlar\n"
            f"/retry — kirmaganlarni qayta kirish\n"
            f"/schedule HH:MM — kunlik jadval\n"
            f"/schedules — jadvallar ro'yxati\n"
            f"/export — natijalarni yuklab olish")
    await update.message.reply_html(text, reply_markup=_main_keyboard())

@_auth
async def cmd_status(update: Update, ctx):
    acc = state.acc_mgr.current()
    b = state._badges()
    running = "🟢 Ishlayapti" if state.engine.running else "🔴 To'xtagan"
    text = (f"{running}\n"
            f"Akkaunt: <b>{acc['name']}</b>\n\n"
            f"{_badges_text()}")
    await update.message.reply_html(text, reply_markup=_main_keyboard())

@_auth
async def cmd_begin(update: Update, ctx):
    if state.engine.running:
        await update.message.reply_text("⚠️ Allaqachon ishlayapti!")
        return
    ok, msg = state.start_login()
    await update.message.reply_html(f"{'▶️' if ok else '❌'} {msg}")

@_auth
async def cmd_restart(update: Update, ctx):
    if state.engine.running:
        await update.message.reply_text("⚠️ Avval to'xtatib oling: /stop")
        return
    for s in state.students:
        s.pop("status", None); s.pop("last_time", None)
    state.save_students()
    ok, msg = state.start_login()
    await update.message.reply_html(f"↺ Boshidan boshlandi: {msg}")

@_auth
async def cmd_stop(update: Update, ctx):
    state.stop_login()
    await update.message.reply_text("⏹ To'xtatildi.")

@_auth
async def cmd_stats(update: Update, ctx):
    data = state.get_stats()
    ts, tf = state.stats_mgr.totals()
    if not data:
        await update.message.reply_text("📊 Hali statistika yo'q.")
        return
    lines = [f"📊 <b>Statistika (30 kun)</b>\n"]
    for date, vals in sorted(data.items(), reverse=True)[:10]:
        s = vals.get("success",0); f = vals.get("fail",0)
        lines.append(f"📅 {date}: ✅{s} ❌{f} Jami:{s+f}")
    lines.append(f"\n<b>Umumiy:</b> ✅{ts} ❌{tf} Jami:{ts+tf}")
    await update.message.reply_html("\n".join(lines))

@_auth
async def cmd_accounts(update: Update, ctx):
    accounts = state.acc_mgr.all_accounts()
    cur = state.acc_mgr.current_id
    lines = ["👤 <b>Akkauntlar:</b>\n"]
    keyboard = []
    for a in accounts:
        icon = "⚡" if a["id"] == cur else "  "
        lines.append(f"{icon} {a['name']} (ID: {a['id']})")
        keyboard.append([InlineKeyboardButton(
            f"{'⚡ ' if a['id']==cur else ''}{a['name']}",
            callback_data=f"switch_{a['id']}"
        )])
    await update.message.reply_html(
        "\n".join(lines) + "\n\nAlmashtirish uchun bosing:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

@_auth
async def cmd_failed(update: Update, ctx):
    items = state.get_failed()
    if not items:
        await update.message.reply_text("✅ Kirmaganlar yo'q!"); return
    fail_list = [it for it in items if it.get("status") != "success"]
    ok_list   = [it for it in items if it.get("status") == "success"]
    text = f"❌ <b>Kirmaganlar: {len(fail_list)} ta</b>\n"
    for it in fail_list[:20]:
        text += f"• {it['login']} — {it.get('last_try','—')}\n"
    if len(fail_list) > 20: text += f"... va yana {len(fail_list)-20} ta\n"
    if ok_list: text += f"\n✅ Qayta kirishda kirdi: {len(ok_list)} ta"
    keyboard = [[InlineKeyboardButton("⚡ Barchasini qayta kirish", callback_data="retry_failed")]]
    await update.message.reply_html(text, reply_markup=InlineKeyboardMarkup(keyboard))

@_auth
async def cmd_retry(update: Update, ctx):
    items = state.failed_mgr.get_all()
    only_fail = [it for it in items if it.get("status") != "success"]
    if not only_fail:
        await update.message.reply_text("✅ Qayta kirish kerak bo'lgan o'quvchi yo'q!"); return
    if state.engine.running:
        await update.message.reply_text("⚠️ Allaqachon jarayon ishlayapti!"); return
    existing = {s["login"] for s in state.students}
    for it in only_fail:
        if it["login"] not in existing: state.students.append({"login": it["login"]})
    state.save_students()
    ok, msg = state.start_login()
    await update.message.reply_html(f"⚡ {len(only_fail)} ta kirmaganlar uchun jarayon boshlandi!")

@_auth
async def cmd_schedule(update: Update, ctx):
    args = ctx.args
    if not args or len(args) < 1:
        await update.message.reply_text("Ishlatish: /schedule HH:MM\nMasalan: /schedule 08:30"); return
    try:
        h, m = map(int, args[0].split(":"))
        assert 0 <= h < 24 and 0 <= m < 60
    except Exception:
        await update.message.reply_text("❌ Noto'g'ri vaqt! Masalan: /schedule 08:30"); return
    key = state.schedule_daily(h, m)
    await update.message.reply_text(f"⏰ Kunlik jadval qo'shildi: {h:02d}:{m:02d}\nID: {key}")

@_auth
async def cmd_schedules(update: Update, ctx):
    jobs = state._scheduler_jobs
    if not jobs:
        await update.message.reply_text("⏰ Hech qanday jadval yo'q."); return
    lines = ["⏰ <b>Jadvallar:</b>\n"]
    keyboard = []
    for key, job in jobs.items():
        acc_id = job.get("acc_id","?")
        acc_name = next((a["name"] for a in state.acc_mgr.all_accounts() if a["id"]==acc_id), str(acc_id))
        lines.append(f"• {job['hour']:02d}:{job['minute']:02d} — {acc_name}")
        keyboard.append([InlineKeyboardButton(f"🗑 {job['hour']:02d}:{job['minute']:02d} o'chirish", callback_data=f"delschedule_{key}")])
    await update.message.reply_html("\n".join(lines), reply_markup=InlineKeyboardMarkup(keyboard))

@_auth
async def cmd_export(update: Update, ctx):
    import openpyxl
    wb = openpyxl.Workbook(); ws = wb.active
    ws.title = "Natijalar"
    ws.append(["№","Login","Status","So'nggi kirish"])
    for i, s in enumerate(state.students, 1):
        st = "Kirdi" if s.get("status")=="success" else ("Kirmadi" if s.get("status")=="fail" else "—")
        ws.append([i, s.get("login",""), st, s.get("last_time","—")])
    path = BASE_DIR / f"bot_export_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    wb.save(path)
    with open(path, "rb") as f:
        await update.message.reply_document(document=f, filename=path.name,
                                            caption=f"📊 {len(state.students)} ta o'quvchi natijasi")
    path.unlink()

@_auth
async def cmd_add(update: Update, ctx):
    """Qo'lda login qo'shish: /add login1 login2 login3"""
    args = ctx.args
    if not args:
        await update.message.reply_text(
            "Ishlatish: /add login\nMasalan: /add 1234567890\n\nBir nechta: /add 1111 2222 3333"
        ); return
    added, skipped = [], []
    for login in args:
        login = login.strip()
        if not login: continue
        ok, msg = state.add_manual_login(login)
        if ok: added.append(login)
        else: skipped.append(login)
    text = ""
    if added:   text += f"✅ Qo'shildi ({len(added)} ta):\n" + "\n".join(f"• {l}" for l in added)
    if skipped: text += f"\n⚠️ Allaqachon bor ({len(skipped)} ta):\n" + "\n".join(f"• {l}" for l in skipped)
    await update.message.reply_text(text or "Hech narsa qo'shilmadi")


@_auth
async def cmd_list(update: Update, ctx):
    """O'quvchilar ro'yxatini ko'rish"""
    students = state.get_students()
    if not students:
        await update.message.reply_text("📋 Ro'yxat bo'sh.\n\nQo'shish uchun:\n/add login\nYoki Excel faylni yuboring 📎")
        return
    total   = len(students)
    success = sum(1 for s in students if s.get("status")=="success")
    fail    = sum(1 for s in students if s.get("status")=="fail")
    pending = total - success - fail
    text = (f"👥 <b>O'quvchilar ro'yxati</b>\n"
            f"Jami: {total} | ✅{success} | ❌{fail} | ⏳{pending}\n\n")
    # Oxirgi 20 ta
    for s in students[:20]:
        st = "✅" if s.get("status")=="success" else "❌" if s.get("status")=="fail" else "⏳"
        text += f"{st} {s.get('login','')}\n"
    if total > 20:
        text += f"\n... va yana {total-20} ta"
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("▶️ Boshlash", callback_data="start"),
         InlineKeyboardButton("🗑 Tozalash", callback_data="clear_students")]
    ])
    await update.message.reply_html(text, reply_markup=keyboard)


@_auth
async def cmd_import(update: Update, ctx):
    """Excel import haqida yo'riqnoma"""
    await update.message.reply_html(
        "📂 <b>Excel import qilish:</b>\n\n"
        "1. Excel faylni shu chatga yuboring (📎 fayl sifatida)\n"
        "2. Bot avtomatik import qiladi\n\n"
        "<b>Excel format:</b>\n"
        "A ustun: <code>login</code>\n"
        "B ustun: <code>parol</code> (ixtiyoriy)\n\n"
        "Hozir faylni yuboring! 👇"
    )


@_auth
async def handle_document(update: Update, ctx):
    """Excel fayl yuborilganda avtomatik import"""
    doc = update.message.document
    if not doc:
        return
    fname = doc.file_name or ""
    if not (fname.endswith(".xlsx") or fname.endswith(".xls")):
        await update.message.reply_text("❌ Faqat .xlsx yoki .xls fayl qabul qilinadi!")
        return
    msg = await update.message.reply_text("⏳ Import qilinmoqda...")
    try:
        file = await ctx.bot.get_file(doc.file_id)
        tmp_path = BASE_DIR / f"import_{doc.file_id}.xlsx"
        await file.download_to_drive(str(tmp_path))
        ok, result = state.import_excel(str(tmp_path))
        if tmp_path.exists(): tmp_path.unlink()
        if ok:
            b = state._badges()
            await msg.edit_text(
                f"✅ <b>Import muvaffaqiyatli!</b>\n\n"
                f"👥 Jami: {b['total']}\n"
                f"✅ Kirdi: {b['success']}\n"
                f"❌ Kirmadi: {b['fail']}\n"
                f"⏳ Qolgan: {b['pending']}\n\n"
                f"Boshlash uchun /begin",
                parse_mode="HTML"
            )
        else:
            await msg.edit_text(f"❌ Xato: {result}")
    except Exception as e:
        await msg.edit_text(f"❌ Fayl o'qishda xato: {e}")


# ─── CALLBACKS ────────────────────────────────────────────────────────────────
async def on_callback(update: Update, ctx):
    q = update.callback_query
    await q.answer()
    data = q.data

    if data == "start":
        ok, msg = state.start_login()
        await q.edit_message_text(f"{'▶️' if ok else '❌'} {msg}", reply_markup=_main_keyboard(), parse_mode="HTML")

    elif data == "stop":
        state.stop_login()
        await q.edit_message_text("⏹ To'xtatildi", reply_markup=_main_keyboard())

    elif data == "status":
        b = state._badges()
        running = "🟢 Ishlayapti" if state.engine.running else "🔴 To'xtagan"
        await q.edit_message_text(f"{running}\n\n{_badges_text()}", reply_markup=_main_keyboard(), parse_mode="HTML")

    elif data == "stats":
        ts, tf = state.stats_mgr.totals()
        await q.edit_message_text(f"📊 Umumiy: ✅{ts} ❌{tf} Jami:{ts+tf}", reply_markup=_main_keyboard())

    elif data == "failed":
        items = [it for it in state.get_failed() if it.get("status") != "success"]
        await q.edit_message_text(f"❌ Kirmaganlar: {len(items)} ta", reply_markup=_main_keyboard())

    elif data == "retry_failed":
        items = [it for it in state.failed_mgr.get_all() if it.get("status")!="success"]
        if not items:
            await q.edit_message_text("✅ Kirmaganlar yo'q!", reply_markup=_main_keyboard()); return
        existing = {s["login"] for s in state.students}
        for it in items:
            if it["login"] not in existing: state.students.append({"login": it["login"]})
        state.save_students(); ok, msg = state.start_login()
        await q.edit_message_text(f"⚡ {len(items)} ta kirilmoqda...", reply_markup=_main_keyboard())

    elif data.startswith("switch_"):
        acc_id = int(data.split("_",1)[1])
        state.switch_account(acc_id)
        acc = state.acc_mgr.current()
        await q.edit_message_text(f"⚡ Akkaunt: <b>{acc['name']}</b>", reply_markup=_main_keyboard(), parse_mode="HTML")

    elif data.startswith("delschedule_"):
        key = data.split("_",1)[1]
        state.remove_schedule(key)
        await q.edit_message_text("🗑 Jadval o'chirildi", reply_markup=_main_keyboard())

    elif data == "clear_students":
        state.clear_students()
        await q.edit_message_text("🗑 Ro'yxat tozalandi", reply_markup=_main_keyboard())

# ─── EVENT LISTENER (engine → bot) ───────────────────────────────────────────
_app_ref: Optional[Application] = None

def _on_engine_event(payload: dict):
    """Engine tugaganda bot orqali xabar yuborish."""
    if not _app_ref: return
    event = payload.get("event")
    if event == "finished":
        d = payload["data"]
        token = state.admin_mgr.get_tg_token()
        chat  = state.admin_mgr.get_tg_chat()
        if token and chat:
            text = (f"✅ <b>Sessiya tugadi!</b>\n"
                    f"Kirdi: {d['ok']} ✅\n"
                    f"Kirmadi: {d['fail']} ❌\n"
                    f"Jami: {d['total']}")
            asyncio.run_coroutine_threadsafe(
                _app_ref.bot.send_message(chat_id=chat, text=text, parse_mode="HTML"),
                _app_ref._update_processor.__self__._event_loop if hasattr(_app_ref,"_update_processor") else asyncio.get_event_loop()
            )


# ─── RUN ──────────────────────────────────────────────────────────────────────
def run_bot(token: str):
    global _app_ref
    application = Application.builder().token(token).build()
    _app_ref = application

    application.add_handler(CommandHandler("start",     cmd_start))
    application.add_handler(CommandHandler("status",    cmd_status))
    application.add_handler(CommandHandler("begin",     cmd_begin))
    application.add_handler(CommandHandler("restart",   cmd_restart))
    application.add_handler(CommandHandler("stop",      cmd_stop))
    application.add_handler(CommandHandler("stats",     cmd_stats))
    application.add_handler(CommandHandler("accounts",  cmd_accounts))
    application.add_handler(CommandHandler("failed",    cmd_failed))
    application.add_handler(CommandHandler("retry",     cmd_retry))
    application.add_handler(CommandHandler("schedule",  cmd_schedule))
    application.add_handler(CommandHandler("schedules", cmd_schedules))
    application.add_handler(CommandHandler("export",    cmd_export))
    application.add_handler(CommandHandler("add",       cmd_add))
    application.add_handler(CommandHandler("list",      cmd_list))
    application.add_handler(CommandHandler("import",    cmd_import))
    application.add_handler(MessageHandler(filters.Document.MimeType("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"), handle_document))
    application.add_handler(MessageHandler(filters.Document.MimeType("application/vnd.ms-excel"), handle_document))
    application.add_handler(CallbackQueryHandler(on_callback))

    state.add_listener(_on_engine_event)
    log.write("BOT_STARTED","")
    print("🤖 Telegram bot ishga tushdi...")
    application.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    token = state.admin_mgr.get_tg_token()
    if not token:
        print("❌ Telegram token kiritilmagan! Admin paneldan sozlang.")
    else:
        run_bot(token)

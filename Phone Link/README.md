# T101 v5.0 — Web + Bot + Desktop

## Yangiliklar
- 🌐 **Web Dashboard** — `http://localhost:8765`
- 📱 **Telegram Bot** — barcha buyruqlar botdan
- ☁️ **Multi-akkaunt** — har akkaunt izolyatsiya qilingan
- ⚡ **2Captcha** — avtomatik captcha hal qilish
- 🔄 **Proxy Pool** — IP rotation
- ⏰ **Scheduler** — kunlik avtomatik kirish
- 📊 **Real-time Dashboard** — WebSocket
- 🗄️ **Backup/Restore**

## Ishga tushirish
1. `START.bat` ni ikki marta bosing
2. Brauzerda `http://localhost:8765` oching
3. Admin Panel → Telegram tokenini kiriting
4. Bot: `@botfather` dan token oling

## Telegram Bot buyruqlari
- `/start` — Bosh menyu
- `/begin` — Loginni boshlash
- `/stop` — To'xtatish
- `/status` — Holat
- `/stats` — Statistika
- `/accounts` — Akkauntlar
- `/failed` — Kirmaganlar
- `/retry` — Kirmaganlarni qayta kirish
- `/schedule 08:30` — Kunlik jadval
- `/export` — Excel eksport

## Fayl strukturasi
```
T101_v5/
├── engine.py      # Asosiy dvigatel
├── server.py      # FastAPI web server
├── dashboard.html # Web interfeys
├── bot.py         # Telegram bot
├── START.bat      # Hammani ishga tushirish
└── requirements.txt
```

## Admin Panel
Default PIN: **1234** (birinchi kirishda o'zgartiring!)

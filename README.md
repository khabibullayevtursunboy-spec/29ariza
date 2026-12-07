# 29-maktab Ariza/Taklif boti (+ Groq AI)

Telegram bot: ota-onalar/o'quvchilar ariza va taklif yuboradi, admin (direktor) javob qaytaradi.
Qo'shimcha: **AI yordamchi** (Groq) ? o'qituvchilar uchun ariza/taklif/e'lon matnini tayyorlab berish, matnni rasmiylashtirish, savollarga javob.

## O'rnatish (lokal)
```bash
pip install -r requirements.txt
```

## Sozlash
`.env` faylini `.env.example` dan nusxa oling va to'ldiring:

```env
BOT_TOKEN=...
ADMIN_ID=...
SCHOOL_NAME=Maktabimiz
GROQ_API_KEY=...
GROQ_MODEL=llama-3.3-70b-versatile
```

- `BOT_TOKEN` ? @BotFather dan
- `ADMIN_ID` ? @userinfobot dan (direktor ID). Direktor botga 1 marta `/start` bosishi shart.
- `GROQ_API_KEY` ? Groq console'dan API key

> `.env` ni gitga/hostingga ochiq yuklamang. Hostingda Environment Variables orqali bering.

## Ishga tushirish
```bash
python bot.py
```

## Render'ga deploy
Bu bot **polling** rejimida ishlaydi. Web Service sifatida qo'yilganda ham ishlashi uchun kod ichida kichik health-check HTTP server qo'shilgan (`PORT` ni tinglaydi).

### Variant A: Web Service (siz so'ragandek)
1. Repo/folderni GitHub'ga yuklang (`.env` yuklanmasin).
2. Render'da **New +** ? **Web Service**.
3. Sozlamalar:
   - **Runtime:** Python
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python bot.py`
4. **Environment** bo'limiga qo'shing: `BOT_TOKEN`, `ADMIN_ID`, `SCHOOL_NAME`, `GROQ_API_KEY`, `GROQ_MODEL`.
5. Deploy qiling.

### Variant B: Background Worker (botlar uchun tabiiyroq)
Xuddi shu build/start commandlar, faqat service turi **Background Worker**.

> Eslatma: Render bepul Web Service uxlab qolishi mumkin; bot barqaror ishlashi uchun Worker yoki pullik plan qulayroq.

## Funksiyalar
- ?? Ariza qoldirish (ism, telefon, matn) ? adminga yuboriladi
- ?? Taklif qoldirish (anonim mumkin) ? adminga yuboriladi
- ?? AI yordamchi (Groq): ariza/taklif/e'lon matni, rasmiylashtirish, savol-javob
- Admin: tugma orqali yoki reply qilib javob qaytaradi

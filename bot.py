"""
Maktab uchun "Ariza va takliflar" Telegram boti (bitta fayl) + Groq AI yordamchi.

O'rnatish:
    pip install -r requirements.txt

Sozlash:
    1) .env.example ni .env ga nusxalang va qiymatlarni to'ldiring
       (BOT_TOKEN, ADMIN_ID, GROQ_API_KEY)
    2) Direktor botga bir marta /start bosishi shart

Ishga tushirish:
    python bot.py
"""

import asyncio
import html
import logging
import os
import re
from datetime import datetime

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)
from dotenv import load_dotenv
from http.server import BaseHTTPRequestHandler, HTTPServer
import threading

try:
    from groq import Groq
except Exception:
    Groq = None

load_dotenv()

# ===================== SOZLAMALAR (.env dan) =====================
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
def _parse_admin_id(value: str) -> int:
    try:
        return int((value or "0").strip())
    except (TypeError, ValueError):
        logging.warning("ADMIN_ID noto'g'ri formatda: %r", value)
        return 0

def _normalize_groq_model(name: str) -> str:
    name = (name or "").strip()
    aliases = {
        "openai/gpt-oss-120": "openai/gpt-oss-120b",
        "gpt-oss-120": "openai/gpt-oss-120b",
        "gpt-oss-120b": "openai/gpt-oss-120b",
        "openai/gpt-oss-20": "openai/gpt-oss-20b",
        "gpt-oss-20": "openai/gpt-oss-20b",
        "gpt-oss-20b": "openai/gpt-oss-20b",
        "llama-3.3-70b-versatile": "openai/gpt-oss-120b",
        "llama-3.1-8b-instant": "openai/gpt-oss-20b",
    }
    return aliases.get(name, name) or "openai/gpt-oss-120b"

ADMIN_ID = _parse_admin_id(os.getenv("ADMIN_ID", "0"))
SCHOOL_NAME = os.getenv("SCHOOL_NAME", "Maktabimiz").strip() or "Maktabimiz"
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = _normalize_groq_model(os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"))
# ================================================================

BTN_ARIZA = "?? Ariza qoldirish"
BTN_TAKLIF = "?? Taklif qoldirish"
BTN_AI = "?? AI yordamchi"
BTN_CANCEL = "? Bekor qilish"
BTN_ANON = "?? Anonim yuborish"
BTN_BACK = "?? Bosh menyu"

AI_BTN_DRAFT_ARIZA = "?? Ariza matnini tuzish"
AI_BTN_DRAFT_TAKLIF = "?? Taklif matnini tuzish"
AI_BTN_POLISH = "? Matnni rasmiylashtirish"
AI_BTN_EXPLAIN = "? Savolga javob / tushuntirish"
AI_BTN_ANNOUNCE = "?? E'lon matni tuzish"

router = Router()
groq_client = Groq(api_key=GROQ_API_KEY) if (Groq and GROQ_API_KEY) else None


class Form(StatesGroup):
    name = State()
    phone = State()
    text = State()
    confirm = State()


class AdminReply(StatesGroup):
    waiting = State()


class AIAssist(StatesGroup):
    mode = State()
    prompt = State()


# ---------- Klaviaturalar ----------
def main_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_ARIZA), KeyboardButton(text=BTN_TAKLIF)],
            [KeyboardButton(text=BTN_AI)],
        ],
        resize_keyboard=True,
    )


def ai_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=AI_BTN_DRAFT_ARIZA), KeyboardButton(text=AI_BTN_DRAFT_TAKLIF)],
            [KeyboardButton(text=AI_BTN_POLISH), KeyboardButton(text=AI_BTN_EXPLAIN)],
            [KeyboardButton(text=AI_BTN_ANNOUNCE)],
            [KeyboardButton(text=BTN_BACK)],
        ],
        resize_keyboard=True,
    )


def cancel_kb(extra: list[KeyboardButton] | None = None) -> ReplyKeyboardMarkup:
    rows = []
    if extra:
        rows.append(extra)
    rows.append([KeyboardButton(text=BTN_CANCEL)])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def phone_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="?? Raqamni yuborish", request_contact=True)],
            [KeyboardButton(text=BTN_CANCEL)],
        ],
        resize_keyboard=True,
    )


# ---------- Groq AI ----------
AI_SYSTEM = (
    "Siz O'zbekiston maktabi uchun yordamchi AI assistantsiz. "
    "O'qituvchilar va ota-onalarga vaqtini tejashga yordam berasiz. "
    "Javoblarni o'zbek tilida (lotin yozuvida), aniq, xushmuomala va qisqa bering. "
    "Kerak bo'lsa rasmiy uslubda yozing. Ortiqcha kirish so'zlarini ishlatmang."
)


async def ask_groq(user_text: str, mode: str) -> str:
    if not groq_client:
        return "AI hozir sozlanmagan. Administrator GROQ_API_KEY ni .env fayliga qo'shishi kerak."

    prompts = {
        "draft_ariza": (
            "Foydalanuvchi ariza yozmoqchi. Quyidagi qisqa ma'lumot asosida maktab direktoriga "
            "yo'llanadigan tayyor, rasmiy ariza matnini yozib ber. Faqat ariza matnini ber.\n\n"
            f"Ma'lumot: {user_text}"
        ),
        "draft_taklif": (
            "Foydalanuvchi maktab uchun taklif yozmoqchi. Quyidagi ma'lumot asosida aniq, "
            "hurmatli taklif matnini yozib ber. Faqat taklif matnini ber.\n\n"
            f"Ma'lumot: {user_text}"
        ),
        "polish": (
            "Quyidagi matnni mazmunini o'zgartirmagan holda rasmiy, tushunarli va savodli "
            "qilib qayta yozib ber. Faqat tayyor matnni ber.\n\n"
            f"Matn: {user_text}"
        ),
        "explain": (
            "Quyidagi savolga o'qituvchi yoki maktab xodimiga yordam beradigan qilib, "
            "qisqa va aniq javob ber.\n\n"
            f"Savol: {user_text}"
        ),
        "announce": (
            "Quyidagi ma'lumot asosida maktab uchun qisqa, aniq e'lon matnini yozib ber. "
            "Faqat e'lon matnini ber.\n\n"
            f"Ma'lumot: {user_text}"
        ),
        "review_ariza": (
            "Quyida o'quvchi/ota-ona yozgan ariza matni bor. Uni tekshir va maktab direktoriga yuborishga "
            "yaroqli, rasmiy, tushunarli va xushmuomala ko'rinishga keltir. Mazmunni o'zgartirma, "
            "yangi fakt qo'shma. Agar muhim ma'lumot yetishmasa (sana, sinf, sabab), matn oxirida "
            "qisqa 'Eslatma:' qatorida ayt. Faqat yakuniy matnni ber.\n\n"
            f"Ariza: {user_text}"
        ),
        "review_taklif": (
            "Quyida o'quvchi/ota-ona yozgan taklif matni bor. Uni tekshir va maktab ma'muriyatiga "
            "yuborishga yaroqli, aniq, hurmatli ko'rinishga keltir. Mazmunni o'zgartirma, yangi fakt qo'shma. "
            "Agar taklif noaniq bo'lsa, matn oxirida qisqa 'Eslatma:' qatorida ayt. Faqat yakuniy matnni ber.\n\n"
            f"Taklif: {user_text}"
        ),
    }
    prompt = prompts.get(mode, user_text)

    def _call():
        resp = groq_client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": AI_SYSTEM},
                {"role": "user", "content": prompt},
            ],
            temperature=0.3,
            max_tokens=900,
        )
        return (resp.choices[0].message.content or "").strip()

    try:
        return await asyncio.to_thread(_call)
    except Exception:
        logging.exception("Groq xatosi (model=%s)", GROQ_MODEL)
        return "AI bilan bog'lanishda xatolik yuz berdi. Birozdan so'ng urinib ko'ring."


# ---------- Admin: tugma orqali javob yozish ----------
@router.callback_query(F.data.startswith("reply:"))
async def admin_reply_button(call: CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID:
        await call.answer("Ruxsat yo'q.", show_alert=True)
        return
    try:
        user_id = int(call.data.split(":", 1)[1])
    except (ValueError, IndexError):
        await call.answer("Xato ID.", show_alert=True)
        return
    await state.set_state(AdminReply.waiting)
    await state.update_data(target_id=user_id)
    await call.message.answer(
        f"?? Javobingizni yozing (ID: {user_id}).\nBekor qilish uchun tugmani bosing.",
        reply_markup=cancel_kb(),
    )
    await call.answer()


@router.message(AdminReply.waiting, F.from_user.id == ADMIN_ID, F.text)
async def admin_send_reply(message: Message, state: FSMContext, bot: Bot):
    if message.text == BTN_CANCEL:
        await state.clear()
        await message.answer("Bekor qilindi.", reply_markup=main_menu())
        return
    data = await state.get_data()
    user_id = data.get("target_id")
    if not user_id:
        await state.clear()
        await message.answer("Xatolik: foydalanuvchi ID topilmadi.", reply_markup=main_menu())
        return
    try:
        await bot.send_message(
            user_id,
            f"?? <b>{html.escape(SCHOOL_NAME)} ma'muriyatidan javob:</b>\n\n"
            f"{html.escape(message.text)}",
        )
        await message.answer("? Javob yuborildi.", reply_markup=main_menu())
    except Exception as e:
        await message.answer(f"? Yuborib bo'lmadi: {html.escape(str(e))}", reply_markup=main_menu())
    await state.clear()


# ---------- Admin: foydalanuvchiga javob qaytarish (Reply orqali) ----------
@router.message(F.from_user.id == ADMIN_ID, F.reply_to_message, F.text)
async def admin_reply(message: Message, bot: Bot):
    source = message.reply_to_message.text or message.reply_to_message.caption or ""
    match = re.search(r"ID:\s*(\d+)", source)
    if not match:
        await message.reply("?? Bu xabarda foydalanuvchi ID si topilmadi.")
        return
    user_id = int(match.group(1))
    try:
        await bot.send_message(
            user_id,
            f"?? <b>{html.escape(SCHOOL_NAME)} ma'muriyatidan javob:</b>\n\n"
            f"{html.escape(message.text)}",
        )
        await message.reply("? Javob yuborildi.")
    except Exception as e:
        await message.reply(f"? Yuborib bo'lmadi: {html.escape(str(e))}")


# ---------- Umumiy buyruqlar ----------
@router.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        f"Assalomu alaykum, <b>{html.escape(message.from_user.full_name)}</b>!\n\n"
        f"<b>{html.escape(SCHOOL_NAME)}</b> ariza va takliflar botiga xush kelibsiz.\n"
        "Quyidagi tugmalardan birini tanlang ??",
        reply_markup=main_menu(),
    )


@router.message(Command("id"))
async def my_id(message: Message):
    await message.answer(f"Sizning ID: <code>{message.from_user.id}</code>")


@router.message(F.text == BTN_CANCEL)
async def cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Bekor qilindi.", reply_markup=main_menu())


@router.message(F.text == BTN_BACK)
async def back_to_menu(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Bosh menyu:", reply_markup=main_menu())


# ---------- AI yordamchi ----------
@router.message(F.text == BTN_AI)
async def ai_entry(message: Message, state: FSMContext):
    await state.clear()
    if not groq_client:
        await message.answer(
            "AI hozir sozlanmagan. Administrator .env faylga GROQ_API_KEY qo'yishi kerak.",
            reply_markup=main_menu(),
        )
        return
    await state.set_state(AIAssist.mode)
    await message.answer(
        "?? <b>AI yordamchi</b>\n\n"
        "O'qituvchilar uchun vaqt tejovchi yordamchi. Kerakli amalni tanlang:",
        reply_markup=ai_menu(),
    )


@router.message(AIAssist.mode, F.text.in_({AI_BTN_DRAFT_ARIZA, AI_BTN_DRAFT_TAKLIF, AI_BTN_POLISH, AI_BTN_EXPLAIN, AI_BTN_ANNOUNCE}))
async def ai_pick_mode(message: Message, state: FSMContext):
    mode_map = {
        AI_BTN_DRAFT_ARIZA: ("draft_ariza", "Ariza uchun qisqa ma'lumot bering (kim, nimaga, qachondan/qachongacha, sabab):"),
        AI_BTN_DRAFT_TAKLIF: ("draft_taklif", "Taklifingiz mazmunini qisqa yozing:"),
        AI_BTN_POLISH: ("polish", "Rasmiylashtirmoqchi bo'lgan matningizni yuboring:"),
        AI_BTN_EXPLAIN: ("explain", "Savolingizni yozing:"),
        AI_BTN_ANNOUNCE: ("announce", "E'lon uchun ma'lumot bering (nima, qachon, qayerda, kim uchun):"),
    }
    mode, prompt = mode_map[message.text]
    await state.update_data(ai_mode=mode)
    await state.set_state(AIAssist.prompt)
    await message.answer(prompt, reply_markup=cancel_kb())


@router.message(AIAssist.mode, F.text == BTN_BACK)
async def ai_mode_back(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Bosh menyu:", reply_markup=main_menu())


@router.message(AIAssist.mode)
async def ai_mode_invalid(message: Message):
    await message.answer("Iltimos, menyudan tugmani tanlang.", reply_markup=ai_menu())


@router.message(AIAssist.prompt, F.text)
async def ai_run(message: Message, state: FSMContext):
    user_text = message.text.strip()
    if len(user_text) < 3:
        await message.answer("Matn juda qisqa. Iltimos, batafsilroq yozing.")
        return
    data = await state.get_data()
    mode = data.get("ai_mode", "explain")

    wait = await message.answer("? AI javob tayyorlamoqda...")
    answer = await ask_groq(user_text, mode)
    try:
        await wait.delete()
    except Exception:
        pass
    await message.answer(answer, reply_markup=ai_menu())
    await state.set_state(AIAssist.mode)


@router.message(AIAssist.prompt)
async def ai_prompt_invalid(message: Message):
    await message.answer("Iltimos, matn ko'rinishida yuboring.")


# ---------- Ariza / Taklif boshlash ----------
@router.message(F.text == BTN_ARIZA)
async def start_ariza(message: Message, state: FSMContext):
    await state.clear()
    await state.update_data(kind="Ariza")
    await state.set_state(Form.name)
    await message.answer("?? <b>Ariza</b>\n\nIsm-familiyangizni yozing:", reply_markup=cancel_kb())


@router.message(F.text == BTN_TAKLIF)
async def start_taklif(message: Message, state: FSMContext):
    await state.clear()
    await state.update_data(kind="Taklif")
    await state.set_state(Form.name)
    await message.answer(
        "?? <b>Taklif</b>\n\nIsm-familiyangizni yozing yoki anonim yuboring:",
        reply_markup=cancel_kb([KeyboardButton(text=BTN_ANON)]),
    )


# ---------- Ism ----------
@router.message(Form.name, F.text)
async def get_name(message: Message, state: FSMContext):
    data = await state.get_data()
    kind = data["kind"]

    if message.text == BTN_ANON and kind == "Taklif":
        await state.update_data(name="Anonim", phone="-")
        await state.set_state(Form.text)
        await message.answer("Taklifingizni yozing:", reply_markup=cancel_kb())
        return

    name = message.text.strip()
    if len(name) < 3:
        await message.answer("Iltimos, ism-familiyangizni to'liq yozing.")
        return

    await state.update_data(name=name)
    await state.set_state(Form.phone)
    await message.answer(
        "Telefon raqamingizni yozing yoki tugma orqali yuboring:",
        reply_markup=phone_kb(),
    )


@router.message(Form.name)
async def name_invalid(message: Message):
    await message.answer("Iltimos, matn ko'rinishida yozing.")


# ---------- Telefon ----------
@router.message(Form.phone, F.contact)
async def get_phone_contact(message: Message, state: FSMContext):
    await state.update_data(phone=message.contact.phone_number)
    await state.set_state(Form.text)
    await message.answer("Endi xabaringiz matnini yozing:", reply_markup=cancel_kb())


@router.message(Form.phone, F.text)
async def get_phone_text(message: Message, state: FSMContext):
    phone = message.text.strip()
    if len(re.sub(r"\D", "", phone)) < 7:
        await message.answer("Telefon raqami noto'g'ri. Qaytadan yozing (masalan: +998901234567).")
        return
    await state.update_data(phone=phone)
    await state.set_state(Form.text)
    await message.answer("Endi xabaringiz matnini yozing:", reply_markup=cancel_kb())


# ---------- Matn: AI tekshiradi, keyin tasdiqlanadi ----------
def confirm_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="? Tasdiqlash va yuborish")],
            [KeyboardButton(text="?? Tahrirlash")],
            [KeyboardButton(text=BTN_CANCEL)],
        ],
        resize_keyboard=True,
    )


async def _deliver_to_admin(message: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    kind = data["kind"]
    body = (data.get("final_text") or "").strip()
    icon = "??" if kind == "Ariza" else "??"
    user = message.from_user
    username = f"@{user.username}" if user.username else "-"
    now = datetime.now().strftime("%d.%m.%Y %H:%M")

    admin_text = (
        f"{icon} <b>Yangi {kind.lower()}</b>\n"
        f"?? {now}\n\n"
        f"?? <b>Ism:</b> {html.escape(data['name'])}\n"
        f"?? <b>Telefon:</b> {html.escape(data['phone'])}\n"
        f"?? <b>Username:</b> {html.escape(username)}\n"
        f"?? ID: {user.id}\n\n"
        f"?? <b>Matn:</b>\n{html.escape(body)}"
    )
    reply_markup = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="?? Javob yozish", callback_data=f"reply:{user.id}")]
        ]
    )

    try:
        await bot.send_message(ADMIN_ID, admin_text, reply_markup=reply_markup)
    except Exception:
        logging.exception("Adminga yuborib bo'lmadi")
        await state.clear()
        await message.answer(
            "? Xabarni yuborishda xatolik yuz berdi. Keyinroq urinib ko'ring.",
            reply_markup=main_menu(),
        )
        return

    await state.clear()
    await message.answer(
        f"? {kind} qabul qilindi va direktorga yuborildi. Rahmat!",
        reply_markup=main_menu(),
    )


@router.message(Form.text, F.text)
async def get_text(message: Message, state: FSMContext, bot: Bot):
    body = message.text.strip()
    if len(body) < 5:
        await message.answer("Xabar juda qisqa. Iltimos, batafsilroq yozing.")
        return

    data = await state.get_data()
    kind = data["kind"]
    review_mode = "review_ariza" if kind == "Ariza" else "review_taklif"

    wait = await message.answer("?? AI xabaringizni tekshirmoqda...")
    reviewed = await ask_groq(body, review_mode)
    try:
        await wait.delete()
    except Exception:
        pass

    # Agar AI xato qaytarsa, foydalanuvchi matnini o'zini yuboramiz
    if not reviewed or reviewed.startswith("AI bilan bog'lanishda xatolik") or reviewed.startswith("AI hozir sozlanmagan"):
        final_text = body
        note = "?? AI tekshiruvi hozir ishlamadi, xabaringiz asl holicha yuborilishi mumkin."
    else:
        final_text = reviewed
        note = "?? AI matnni tekshirib, rasmiy ko'rinishga keltirdi."

    await state.update_data(original_text=body, final_text=final_text)
    await state.set_state(Form.confirm)
    await message.answer(
        f"{note}\n\n<b>Yakuniy matn:</b>\n{html.escape(final_text)}",
        reply_markup=confirm_kb(),
    )


@router.message(Form.confirm, F.text == "? Tasdiqlash va yuborish")
async def confirm_send(message: Message, state: FSMContext, bot: Bot):
    await _deliver_to_admin(message, state, bot)


@router.message(Form.confirm, F.text == "?? Tahrirlash")
async def confirm_edit(message: Message, state: FSMContext):
    await state.set_state(Form.text)
    await message.answer("Yangi matnni yuboring (yoki tuzatilgan matnni yozing):", reply_markup=cancel_kb())


@router.message(Form.confirm, F.text)
async def confirm_edit_by_text(message: Message, state: FSMContext, bot: Bot):
    # Foydalanuvchi tugma o'rniga yangi matn yuborsa - uni tahrir sifatida qabul qilib, qayta AI tekshiruvdan o'tkazamiz
    text = message.text.strip()
    if len(text) < 5:
        await message.answer("Matn juda qisqa. Iltimos, batafsilroq yozing.", reply_markup=confirm_kb())
        return
    await state.set_state(Form.text)
    await get_text(message, state, bot)


@router.message(Form.text)
async def text_invalid(message: Message):
    await message.answer("Iltimos, faqat matn ko'rinishida yozing.")


# ---------- Boshqa xabarlar ----------
@router.message()
async def fallback(message: Message):
    await message.answer("Iltimos, quyidagi tugmalardan birini tanlang ??", reply_markup=main_menu())


def _run_health_server():
    """Render Web Service uchun port ochib turadi."""
    port_raw = os.getenv("PORT", "10000")
    try:
        port = int(port_raw)
    except (TypeError, ValueError):
        port = 10000

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"OK"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_HEAD(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()

        def log_message(self, fmt, *args):
            return

    server = HTTPServer(("0.0.0.0", port), Handler)
    logging.info("Health server %s portda ishga tushdi", port)
    server.serve_forever()


async def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not BOT_TOKEN:
        raise SystemExit("BOT_TOKEN .env faylida yoki hosting Environment Variables da topilmadi")
    if not ADMIN_ID:
        logging.warning("ADMIN_ID 0 ga teng. Admin funksiyalari ishlamasligi mumkin.")
    if not groq_client:
        logging.warning("GROQ_API_KEY yo'q. AI yordamchi o'chirilgan.")

    # Render Web Service port tekshiruvini o'tish uchun health endpoint
    threading.Thread(target=_run_health_server, daemon=True).start()

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    await bot.delete_webhook(drop_pending_updates=True)
    logging.info("Bot ishga tushdi")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

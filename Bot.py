import os
import io
import json
import asyncio
import tempfile
import subprocess
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import imageio_ffmpeg
import edge_tts
from google import genai
from google.genai import types

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup, ChatPermissions
)
from telegram.ext import (
    Application, MessageHandler, CallbackQueryHandler, CommandHandler,
    ContextTypes, filters
)

# ========================= SETTINGS =========================
TOKEN = os.getenv("BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
OWNER_ID = int(os.getenv("OWNER_ID", "0"))
GROUP_ID = int(os.getenv("GROUP_ID", "0"))

GEMINI_MODEL = "gemini-3.5-flash-lite"
AUDIO_MODEL = "gemini-3.8-flash-tts"
VOICE_NAME = "Aoede"
BROADCAST_VOICE_NAME = "Fenrir"  # ዲፕ እና አነቃቂ ድምፅ (የማኔጅመንት ማስታወቂያ)

CHANNEL = "@Elonmusko_6"
CHANNEL_LINK = "https://t.me/Elonmusko_6"
TELLO_LINK = "https://static-cdn.tellowebs.com/web/invite.html#/invite-host?uid=2115950"
CONTACT_USERNAME = "@Elonmuskk_6"
CONTACT_LINK = "https://t.me/Elonmuskk_6"

BASE_DIR = Path(__file__).resolve().parent
IMAGE = BASE_DIR / "1796563901556.png"
BG_MUSIC = BASE_DIR / "bg_music.mp3"
COMMUNITY_DATA_FILE = BASE_DIR / "community_data.json"

SUPPORTED_LANGUAGES = {
    "am": ("🇪🇹 አማርኛ", "Amharic", "✅ ቋንቋህ ወደ አማርኛ ተቀይሯል! ከአሁን በኋላ ማንኛውንም ጥያቄ በአማርኛ መጠየቅ ትችላለህ።"),
    "en": ("🇬🇧 English", "English", "✅ Language set to English! You can ask any questions in English."),
    "om": ("🇪🇹 Afaan Oromoo", "Afaan Oromo", "✅ Afaan kee gara Afaan Oromootti jijjiirameera! Gaaffii kamiyyuu Afaan Oromootiin gaafachuu dandeessa."),
    "ar": ("🇸🇦 العربية", "Arabic", "✅ تم تعيين اللغة إلى العربية! يمكنك طرح أي سؤال باللغة العربية."),
    "fr": ("🇫🇷 Français", "French", "✅ Langue définie sur le français ! Vous pouvez poser toutes vos questions en français."),
    "es": ("🇪🇸 Español", "Spanish", "✅ ¡Idioma configurado en español! Puedes hacer cualquier pregunta en español."),
}

WELCOME_VOICE_NAMES = {
    "male": "Kore",     # ወንድ ሲገባ — የተረጋጋ እና ኮንፊደንስ ያለው የሴት ድምፅ
    "female": "Charon", # ሴት ስትገባ — የተረጋጋ እና ኮንፊደንስ ያለው የወንድ ድምፅ
    "neutral": "Kore",  # ጾታው ካልታወቀ
}

DEFAULT_TTS_STYLE = (
    "Speak clearly and naturally in the exact language of the text below with a calm, polite, warm, and confident tone. "
    "Read ONLY the text below once from start to finish and stop immediately:\n\n"
)

MOTIVATIONAL_TTS_STYLE = (
    "Speak clearly and naturally in the exact language of the text below using a deep, resonant, powerful, and inspiring "
    "executive officer voice. Read ONLY the announcement below once with strong confidence and stop immediately:\n\n"
)

GENDER_CACHE = {}

ETHIOPIA_TZ = ZoneInfo("Africa/Addis_Ababa")

# የሽልማት ዋጋዎች (USD)
INVITES_PER_DOLLAR = 6  # በ6 ሰው = $1.00 (አንድ ሰው = ~$0.17)

# ከ1 በላይ Gemini API Key በኮማ (,) ለይቶ መቀበል ይችላል
GEMINI_API_KEYS = [k.strip() for k in (GEMINI_API_KEY or "").split(",") if k.strip()]
GEMINI_CLIENT = genai.Client(api_key=GEMINI_API_KEYS[0]) if GEMINI_API_KEYS else None
TTS_CLIENTS = [
    genai.Client(api_key=k, http_options={"api_version": "v1beta"})
    for k in GEMINI_API_KEYS
]
TTS_CLIENT = TTS_CLIENTS[0] if TTS_CLIENTS else None

# ========================= COMMON HELPERS =========================
def calc_usd(referrals, checkin_points=0):
    """የግብዣዎችን ብዛት እና ዕለታዊ ነጥቦችን ወደ ዶላር ($) ይቀይራል።"""
    return (referrals / INVITES_PER_DOLLAR) + (checkin_points / 100.0)

async def gemini_request(func, attempts=3):
    for attempt in range(attempts):
        try:
            return await func()
        except Exception as exc:
            msg = str(exc).upper()
            quota = any(x in msg for x in (
                "RESOURCE_EXHAUSTED", "QUOTA EXCEEDED", "FREE_TIER_REQUESTS",
                "DAILY LIMIT"
            ))
            temporary = any(x in msg for x in (
                "503", "UNAVAILABLE", "429", "500", "INTERNAL"
            ))
            if quota or not temporary or attempt == attempts - 1:
                raise
            await asyncio.sleep(2 ** (attempt + 1))

def permissions(allowed):
    return ChatPermissions(
        can_send_messages=allowed,
        can_send_audios=allowed,
        can_send_documents=allowed,
        can_send_photos=allowed,
        can_send_videos=allowed,
        can_send_video_notes=allowed,
        can_send_voice_notes=allowed,
        can_send_polls=allowed,
        can_send_other_messages=allowed,
        can_add_web_page_previews=allowed,
    )

def language_buttons(user_id):
    return [
        [
            InlineKeyboardButton("🇪🇹 አማርኛ", callback_data=f"lang:{user_id}:am"),
            InlineKeyboardButton("🇬🇧 English", callback_data=f"lang:{user_id}:en"),
            InlineKeyboardButton("🇪🇹 Oromoo", callback_data=f"lang:{user_id}:om"),
        ],
        [
            InlineKeyboardButton("🇸🇦 العربية", callback_data=f"lang:{user_id}:ar"),
            InlineKeyboardButton("🇫🇷 Français", callback_data=f"lang:{user_id}:fr"),
            InlineKeyboardButton("🇪🇸 Español", callback_data=f"lang:{user_id}:es"),
        ],
    ]

def work_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📲 Tello አፕን ክፈት / ተመዝገብ", url=TELLO_LINK)],
        [InlineKeyboardButton("💬 ከማኔጅመንት ጋር ተገናኝ", url=CONTACT_LINK)],
        [
            InlineKeyboardButton("💵 የእኔ የሽልማት ሊንክ (Invite)", callback_data="comm_invite"),
            InlineKeyboardButton("🎁 ዕለታዊ ቦነስ ($0.05)", callback_data="comm_checkin"),
        ],
        [InlineKeyboardButton("🏆 ከፍተኛ ተሸላሚዎች (Leaderboard)", callback_data="comm_top")],
    ])

def draft_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Approve & Send", callback_data="draft_approve")],
        [
            InlineKeyboardButton("✏️ Edit", callback_data="draft_edit"),
            InlineKeyboardButton("❌ Cancel", callback_data="draft_cancel"),
        ],
    ])

async def get_ids(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user and update.effective_chat:
        await update.effective_message.reply_text(
            f"Your Telegram ID: {update.effective_user.id}\n"
            f"Chat ID: {update.effective_chat.id}"
        )

# ========================= REFERRAL, CHECK-IN, LANGUAGE & LEADERBOARD =========================
def load_community_data():
    if COMMUNITY_DATA_FILE.exists():
        try:
            return json.loads(COMMUNITY_DATA_FILE.read_text(encoding="utf-8"))
        except Exception as exc:
            print("Community data load error:", exc)
    return {"users": {}}

def save_community_data(data):
    try:
        COMMUNITY_DATA_FILE.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception as exc:
        print("Community data save error:", exc)

def ensure_user_record(data, user):
    uid = str(user.id)
    name = user.first_name or user.username or "Member"
    if uid not in data["users"]:
        data["users"][uid] = {
            "name": name,
            "points": 0,  # 5 points = $0.05 ዕለታዊ ቦነስ
            "referrals": 0,
            "referred_by": None,
            "last_checkin": None,
            "lang": None,
        }
    else:
        data["users"][uid]["name"] = name
        data["users"][uid].setdefault("lang", None)
    return data["users"][uid]

def get_user_language_name(user_id):
    data = load_community_data()
    code = data.get("users", {}).get(str(user_id), {}).get("lang")
    if code in SUPPORTED_LANGUAGES:
        return SUPPORTED_LANGUAGES[code][1]
    return None

async def lang_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.message:
        return
    await update.message.reply_text(
        "🌍 Choose your preferred language / ቋንቋዎን ይምረጡ፦",
        reply_markup=InlineKeyboardMarkup(language_buttons(update.effective_user.id)),
    )

async def language_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.message:
        return
    try:
        _, target_str, lang_code = query.data.split(":", 2)
        target_id = int(target_str)
    except (ValueError, IndexError):
        await query.answer("Invalid selection.", show_alert=True)
        return

    if query.from_user.id != target_id:
        await query.answer("This button is for another member. Use /lang to choose yours.", show_alert=True)
        return

    if lang_code not in SUPPORTED_LANGUAGES:
        await query.answer("Unsupported language.", show_alert=True)
        return

    data = load_community_data()
    record = ensure_user_record(data, query.from_user)
    record["lang"] = lang_code
    save_community_data(data)

    _, _, confirm_text = SUPPORTED_LANGUAGES[lang_code]
    await query.answer("✅ Saved!")
    try:
        await query.message.reply_text(confirm_text)
    except Exception as exc:
        print("Language confirm error:", exc)

async def build_invite_text(user, context):
    data = load_community_data()
    record = ensure_user_record(data, user)
    save_community_data(data)
    bot_username = context.bot.username
    if not bot_username:
        bot_info = await context.bot.get_me()
        bot_username = bot_info.username
    invite_link = f"https://t.me/{bot_username}?start=ref_{user.id}"
    balance = calc_usd(record["referrals"], record.get("points", 0))
    return (
        f"💼 Elon Musk Management — የሽልማት ማዕከል\n\n"
        f"🔗 የ{record['name']} የግል መጋበዣ ሊንክ፦\n"
        f"{invite_link}\n\n"
        f"👥 የጋበዝካቸው ሰዎች፦ {record['referrals']} አባላት\n"
        f"💵 ጠቅላላ ቀሪ ሂሳብህ፦ ${balance:.2f} USD\n\n"
        f"🔥 የሽልማት መመሪያ፦\n"
        f"ለእያንዳንዱ ለምታመጣው ሰው $0.17 USD ታገኛለህ! (በየ {INVITES_PER_DOLLAR} ሰው $1.00 USD ይጨመራል)።\n"
        "💡 ይህን ሊንክ ለጓደኞችህ በማጋራት ዛሬውኑ ገቢህን አሳድግ!"
    )

def perform_checkin(user):
    data = load_community_data()
    record = ensure_user_record(data, user)
    today = datetime.now(ETHIOPIA_TZ).strftime("%Y-%m-%d")
    balance = calc_usd(record["referrals"], record.get("points", 0))
    if record.get("last_checkin") == today:
        return (
            f"✅ {record['name']}፣ የዛሬውን ዕለታዊ ቦነስ አስቀድመህ ወስደሃል!\n"
            f"💵 ጠቅላላ ቀሪ ሂሳብህ፦ ${balance:.2f} USD\n"
            "ነገ እንደገና ተመልሰህ ሌላ +$0.05 USD ውሰድ!"
        )
    record["last_checkin"] = today
    record["points"] += 5  # 5 points = $0.05
    save_community_data(data)
    new_balance = calc_usd(record["referrals"], record.get("points", 0))
    return (
        f"🎉 እንኳን ደስ አለህ {record['name']}!\n"
        "🎁 የዛሬው +$0.05 USD ዕለታዊ ቦነስ በስኬት ታክሎልሃል።\n"
        f"💵 ጠቅላላ ቀሪ ሂሳብህ፦ ${new_balance:.2f} USD"
    )

def build_leaderboard_text():
    data = load_community_data()
    users = list(data.get("users", {}).values())
    if not users:
        return "🏆 እስካሁን የተመዘገበ ሽልማት የለም። ሰዎችን በመጋበዝ ወይም ዕለታዊ ቦነስ በመውሰድ መጀመሪያ ሁን!"
    users.sort(key=lambda u: calc_usd(u.get("referrals", 0), u.get("points", 0)), reverse=True)
    top_users = users[:5]
    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣"]
    lines = ["🏆 Elon Musk Management — ከፍተኛ ተሸላሚዎች\n"]
    for idx, u in enumerate(top_users):
        user_usd = calc_usd(u.get("referrals", 0), u.get("points", 0))
        lines.append(
            f"{medals[idx]} {u['name']} — 💵 ${user_usd:.2f} USD (👥 {u.get('referrals', 0)} ግብዣ)"
        )
    lines.append(f"\n🔥 ጓደኞችህን በመጋበዝ (በ{INVITES_PER_DOLLAR} ሰው $1.00 USD) እና በየቀኑ ቦነስ በመውሰድ ዝርዝሩ ውስጥ ግባ!")
    return "\n".join(lines)

async def invite_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.message:
        return
    try:
        text = await build_invite_text(update.effective_user, context)
        await update.message.reply_text(text, disable_web_page_preview=True)
    except Exception as exc:
        print("Invite command error:", exc)
        await update.message.reply_text(f"⚠️ የመጋበዣ ሊንክ ስህተት: {exc}")

async def checkin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.message:
        return
    text = perform_checkin(update.effective_user)
    await update.message.reply_text(text)

async def top_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return
    text = build_leaderboard_text()
    await update.message.reply_text(text)

async def community_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.message:
        return
    action = query.data
    try:
        await query.answer()
        if action == "comm_invite":
            text = await build_invite_text(query.from_user, context)
            await context.bot.send_message(
                chat_id=query.message.chat.id,
                text=text,
                disable_web_page_preview=True,
            )
        elif action == "comm_checkin":
            text = perform_checkin(query.from_user)
            await context.bot.send_message(chat_id=query.message.chat.id, text=text)
        elif action == "comm_top":
            text = build_leaderboard_text()
            await context.bot.send_message(chat_id=query.message.chat.id, text=text)
    except Exception as exc:
        print("Community callback error:", exc)
        try:
            await context.bot.send_message(
                chat_id=query.message.chat.id,
                text=f"⚠️ ስህተት ተፈጥሯል: {exc}",
            )
        except Exception:
            pass

# ========================= GEMINI TEXT =========================
async def ask_gemini(question, preferred_lang=None):
    if not GEMINI_CLIENT:
        return f"⚠️ የማኔጅመንቱ AI አሁን አልተገናኘም። {CONTACT_USERNAME} ያግኙ።"
    lang_rule = (
        f"- Reply strictly in {preferred_lang}."
        if preferred_lang
        else "- Reply in the exact language the user wrote in (e.g., Amharic, English, Afaan Oromo, Arabic, French, Spanish)."
    )
    instruction = f"""
You are an official AI Manager created and developed by Elon Musk and his engineering team to run the Elon Musk Rewards & Community Growth Program.
- If anyone asks who created you or who you are, confidently state that you are an AI management system built by Elon Musk's team to assist and reward community members.
- If anyone asks WHY Elon Musk is doing this or what he wants from people, explain clearly: Elon Musk is building a massive, active global digital community for future tech, AI, and online-work ecosystems. Instead of paying billions to traditional advertising companies, he chooses to reward active community members directly in USD ($1.00 for every 6 invites, plus daily bonuses) for helping grow the network and participating in tasks.
- Help users with Tello guidance, registration, tasks, inviting friends, USD rewards, and general motivation.
{lang_rule}
- Use a confident, professional, executive, and inspiring tone.
- Keep answers clear and reasonably concise. Never ask for passwords, verification codes, or private account details. For further support, direct them to {CONTACT_USERNAME}.
"""
    try:
        result = await gemini_request(lambda: GEMINI_CLIENT.aio.models.generate_content(
            model=GEMINI_MODEL,
            contents=question,
            config=types.GenerateContentConfig(
                system_instruction=instruction,
                temperature=0.6,
                max_output_tokens=600,
            ),
        ))
        return result.text.strip() if result.text else "ይቅርታ፣ መልስ ማግኘት አልቻልኩም።"
    except Exception as exc:
        print("Gemini text error:", exc)
        return "⚠️ አሁን መልስ ማግኘት ላይ ችግር ተፈጥሯል። ቆይተው እንደገና ይሞክሩ።"

def get_work_answer(user_text, preferred_lang=None):
    # ተጠቃሚው ከአማርኛ ውጭ ሌላ ቋንቋ ከመረጠ Gemini በቋንቋው እንዲመልስለት None ይመልሳል
    if preferred_lang and preferred_lang != "Amharic":
        return None
    text = user_text.lower().strip()
    if any(w in text for w in ("task", "tasks", "ታስክ", "ታስኮች", "አትቁረጥ", "ማበረታቻ", "እንዳያመልጠኝ")):
        return (
            "🌟 አትቁረጥ! ስኬት በትንሽ እርምጃ ይጀምራል።\n\n"
            "📌 Tasks እንዳያመልጡህ፦\n"
            "1️⃣ በየቀኑ Tello አፕህን ተመልከት።\n"
            "2️⃣ አዳዲስ Tasks መጥተው እንደሆነ ፈትሽ።\n"
            "3️⃣ የጊዜ ገደብ ያላቸውን Tasks በጊዜው አጠናቅቅ።\n"
            "4️⃣ መመሪያዎችን በጥንቃቄ አንብብ።\n"
            "5️⃣ ያልገባህን ነገር ጠይቅ።\n\n"
            "🔥 ሁሉንም በአንድ ቀን ማወቅ አያስፈልግም። በትጋት ቀጥል!\n"
            f"💬 ለእርዳታ {CONTACT_USERNAME}"
        )
    if any(w in text for w in ("አውርድ", "download", "register", "registration", "መመዝገብ", "ምዝገባ", "invitation", "invite", "ሊንክ")):
        return (
            "📲 Tello ለመመዝገብ፦\n"
            "1️⃣ ከታች ያለውን Invitation Link ክፈት።\n"
            "2️⃣ የሚታየውን መመሪያ ተከትለህ አፑን አውርድ።\n"
            "3️⃣ Invitation ID 2115950 መጠቀምህን አረጋግጥ።\n"
            f"4️⃣ ከተመዘገብክ በኋላ {CONTACT_USERNAME} አግኝ።"
        )
    if any(w in text for w in ("ገቢ", "ገንዘብ", "ብር", "ክፍያ", "earn", "earning", "money", "payment", "points", "ፖይንት")):
        return (
            "💰 ስለ ሽልማት እና ገቢ፦\n\n"
            f"በElon Musk Rewards ፕሮግራም በየ {INVITES_PER_DOLLAR} ግብዣዎች $1.00 USD እና በየቀኑ $0.05 USD ቦነስ ታገኛለህ።\n"
            "በተጨማሪም በTello አፕ ውስጥ ያሉትን የስራና የክፍያ ሁኔታዎች በአፑ ውስጥ አረጋግጥ።\n"
            f"ለተጨማሪ መመሪያ {CONTACT_USERNAME} አግኝ።"
        )
    if any(w in text for w in ("ተመዝግቤ", "registered", "after registration", "ከተመዘገብኩ", "ምን ላድርግ", "ቀጣይ")):
        return (
            "✅ ከተመዘገብክ በኋላ የTello መለያህን ክፈትና የሚታዩትን የስራ አማራጮች ተመልከት።\n"
            f"ከዚያ በTelegram {CONTACT_USERNAME} አግኝ፤ ቀጣዩን እርምጃ እመራሃለሁ።"
        )
    if any(w in text for w in ("contact", "telegram", "አግኝ", "ማነጋገር")):
        return f"💬 Elon Musk Management ለማግኘት Telegram: {CONTACT_USERNAME}"
    if any(w in text for w in ("tello ምን", "ምንድነው ቴሎ", "what is tello", "tell me about tello", "ቴሎ ምንድነው")):
        return (
            "🌐 Tello በመስመር ላይ የሚሰሩ ተግባራትን ለማየት የሚያገለግል መድረክ ነው። "
            "የሚገኙትን እድሎችና ደንቦች በአፑ ውስጥ አረጋግጥ።"
        )
    if any(w in text for w in ("ስራ", "ሥራ", "work", "job", "ጀምር", "መጀመር", "መስራት")):
        return (
            "🚀 ለመጀመር፦\n"
            "1️⃣ Telloን በInvitation Link ክፈት።\n"
            "2️⃣ በInvitation ID 2115950 ተመዝገብ።\n"
            f"3️⃣ ከተመዘገብክ በኋላ {CONTACT_USERNAME} አግኝ።\n"
            "4️⃣ የስራውን አሰራር እመራሃለሁ።"
        )
    return None

def looks_like_question(text, update, bot_username):
    """ግሩፕ ውስጥ የተጻፈው መልዕክት ጥያቄ ወይም ለቦቱ የተላከ መሆኑን ይለያል።"""
    lowered = text.lower().strip()
    if update.message.reply_to_message and update.message.reply_to_message.from_user:
        if update.message.reply_to_message.from_user.is_bot:
            return True
    if bot_username and f"@{bot_username.lower()}" in lowered:
        return True
    if "?" in lowered or "፧" in lowered or "؟" in lowered:
        return True
    question_words = (
        "እንዴት", "ምንድን", "ምን ", "ለምን", "መቼ", "የት", "ስንት", "ማን", "እንደት",
        "እውነት", "ይከፍላል", "እንዴት ነው", "ንገረኝ", "አስረዳኝ", "እርዳኝ",
        "how", "what", "why", "when", "where", "who", "can i", "is it", "does it",
        "tello", "ቴሎ", "ዶላር", "ሽልማት", "ክፍያ", "withdraw", "ሊንክ", "invite", "ኤሎን", "elon"
    )
    return any(w in lowered for w in question_words)

async def answer_work_questions(update, context):
    if not update.message or not update.message.text:
        return
    question = update.message.text.strip()
    if update.effective_chat and update.effective_chat.type in ("group", "supergroup"):
        if not looks_like_question(question, update, context.bot.username):
            return
    preferred_lang = get_user_language_name(update.effective_user.id) if update.effective_user else None
    answer = get_work_answer(question, preferred_lang=preferred_lang)
    if answer is None:
        try:
            await context.bot.send_chat_action(update.effective_chat.id, "typing")
        except Exception:
            pass
        answer = await ask_gemini(question, preferred_lang=preferred_lang)
    await update.message.reply_text(answer, reply_markup=work_keyboard())

# ========================= TTS / VOICE INPUT =========================
def detect_edge_voice(text, selected_voice):
    """ለedge-tts Fallback የጽሑፉን ቋንቋ ለይቶ ተገቢውን ድምፅ ይመርጣል።"""
    if any("\u1200" <= ch <= "\u137f" for ch in text):
        return "am-ET-AmehaNeural" if selected_voice in ("Charon", "Fenrir") else "am-ET-MekdesNeural"
    if any("\u0600" <= ch <= "\u06ff" for ch in text):
        return "ar-SA-HamedNeural"
    lowered = text.lower()
    if any(w in lowered for w in ("bonjour", "merci", "bienvenue", "vous", "avec")):
        return "fr-FR-HenriNeural"
    if any(w in lowered for w in ("hola", "gracias", "bienvenido", "preguntas", "grupo")):
        return "es-ES-AlvaroNeural"
    return "en-US-ChristopherNeural"

async def generate_voice_audio(text, voice_name=None, style_instruction=None, with_bg_music=True):
    selected_voice = voice_name or VOICE_NAME
    style = style_instruction or DEFAULT_TTS_STYLE
    styled_prompt = f'{style}"{text}"'

    raw = None
    mime_type = ""
    source_is_edge = False

    # 1ኛ ሙከራ: ሁሉንም የGemini API Keyዎች በተራ ይሞክራል
    for idx, client in enumerate(TTS_CLIENTS):
        try:
            response = await gemini_request(lambda c=client: c.aio.models.generate_content(
                model=AUDIO_MODEL,
                contents=styled_prompt,
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=selected_voice)
                        )
                    ),
                ),
            ))
            for candidate in (response.candidates or []):
                for part in (candidate.content.parts or []):
                    if part.inline_data and part.inline_data.data:
                        raw = part.inline_data.data
                        mime_type = part.inline_data.mime_type or ""
                        break
                if raw:
                    break
            if raw:
                break
        except Exception as exc:
            print(f"⚠️ Gemini TTS Key #{idx + 1} አልሰራም ({exc})")

    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "input_audio")
        dst = os.path.join(tmp, "voice.ogg")

        # 2ኛ ሙከራ: Gemini ካልሰራ ወደ ነጻው edge-tts ይቀይራል
        if not raw:
            print("🔄 ወደ edge-tts እየቀየረ ነው...")
            edge_voice = detect_edge_voice(text, selected_voice)
            src = os.path.join(tmp, "input_audio.mp3")
            communicate = edge_tts.Communicate(text, voice=edge_voice)
            await communicate.save(src)
            source_is_edge = True
        else:
            Path(src).write_bytes(raw)

        # 3ኛ ደረጃ: ባክግራውንድ ሙዚክ መደባለቅ እና ወደ Telegram Voice (.ogg) መቀየር
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        if source_is_edge or raw[:4] == b"RIFF":
            input_args = ["-i", src]
        else:
            rate = 24000
            for item in mime_type.split(";"):
                if "rate=" in item:
                    try:
                        rate = int(item.split("rate=")[1].strip())
                    except ValueError:
                        pass
            input_args = ["-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", src]

        if with_bg_music and BG_MUSIC.exists():
            cmd = [
                ffmpeg, "-y",
                *input_args,
                "-stream_loop", "-1", "-i", str(BG_MUSIC),
                "-filter_complex",
                "[1:a]volume=0.15[bg];[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2[out]",
                "-map", "[out]",
                "-c:a", "libopus", "-b:a", "48k",
                "-ac", "1", "-ar", "48000", "-application", "audio", "-f", "ogg", dst
            ]
        else:
            cmd = [
                ffmpeg, "-y", *input_args, "-c:a", "libopus", "-b:a", "32k",
                "-ac", "1", "-ar", "48000", "-application", "voip", "-f", "ogg", dst
            ]

        proc = subprocess.run(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
        if proc.returncode or not os.path.exists(dst):
            raise RuntimeError("FFmpeg audio conversion failed: " + proc.stderr[-1000:])
        return Path(dst).read_bytes()

async def transcribe_voice(input_path):
    audio = Path(input_path).read_bytes()
    result = await gemini_request(lambda: GEMINI_CLIENT.aio.models.generate_content(
        model=GEMINI_MODEL,
        contents=[
            "Transcribe the audio accurately. Preserve the spoken language. Return only the transcription; do not translate.",
            types.Part.from_bytes(data=audio, mime_type="audio/ogg"),
        ],
    ))
    return result.text.strip() if result.text else None

# ========================= GROUP ANNOUNCEMENTS =========================
async def create_group_draft(idea, previous=None):
    """የባለቤቱን መመሪያ ተረድቶ በተጠየቀው ቋንቋ ንጹሕ ማስታወቂያ ብቻ ያዘጋጃል (ያለ ምንም ትርፍ ንግግር)።"""
    if not GEMINI_CLIENT:
        return idea
    instruction = """
You are a silent, professional announcement writer for Elon Musk Management.
STRICT RULES:
1. Follow the requested output language 100% strictly (e.g., if the owner asks for English, output ONLY English; if Arabic, ONLY Arabic; if Afaan Oromo, ONLY Afaan Oromo; if French/Spanish/Amharic, ONLY that language). Do NOT mix languages.
2. NEVER include any conversational intro, acknowledgment, or outro (NO "Sure!", "Here is the message:", "I will speak with confidence", "እሺ እንዳልከኝ አዘጋጃለሁ").
3. Output ONLY the final, ready-to-send announcement text itself and NOTHING else.
"""
    prompt = idea if not previous else (
        "Previous announcement:\n" + previous + "\n\nOwner's requested changes:\n" + idea
    )
    try:
        result = await gemini_request(lambda: GEMINI_CLIENT.aio.models.generate_content(
            model=GEMINI_MODEL, contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=instruction, temperature=0.5, max_output_tokens=800
            )
        ))
        return result.text.strip() if result.text else idea
    except Exception as exc:
        print("Draft generation error:", exc)
        return idea

async def create_daily_ad():
    if not GEMINI_CLIENT:
        return None
    instruction = f"""
Create one fresh, engaging Amharic Elon Musk Management Telegram advertisement about
online-work guidance, Tello guidance, inviting friends for USD rewards ($1.00 per 6 invites),
AI tools, digital skills and community support. Encourage learning and participation.
Include {CHANNEL_LINK} and {CONTACT_USERNAME}. Return only the advertisement.
"""
    try:
        today = datetime.now(ETHIOPIA_TZ).strftime("%Y-%m-%d")
        result = await gemini_request(lambda: GEMINI_CLIENT.aio.models.generate_content(
            model=GEMINI_MODEL,
            contents=f"Write today's fresh Elon Musk Management advertisement. Date: {today}",
            config=types.GenerateContentConfig(
                system_instruction=instruction, temperature=0.85, max_output_tokens=700
            )
        ))
        ad = result.text.strip() if result.text else None
        if ad:
            if CHANNEL_LINK not in ad:
                ad += f"\n\n📢 Elon Musk Management Channel: {CHANNEL_LINK}"
            if CONTACT_USERNAME not in ad:
                ad += f"\n📩 Contact: {CONTACT_USERNAME}"
        return ad
    except Exception as exc:
        print("Daily ad creation error:", exc)
        return None

async def daily_ad_job(context):
    try:
        ad = await create_daily_ad()
        if not ad:
            await context.bot.send_message(OWNER_ID, "⚠️ የዛሬን ማስታወቂያ ማዘጋጀት አልተቻለም። Gemini API/Logs ፈትሽ።")
            return
        await context.bot.send_message(
            OWNER_ID,
            "🌅 Elon Musk Management — DAILY ADVERTISEMENT\n⏰ 04:10 የኢትዮጵያ ሰዓት\n\n"
            + ad + "\n\n📌 አንብበህ ወደፈለግከው ግሩፕ ማጋራት ትችላለህ።",
            disable_web_page_preview=True,
        )
        print("Daily advertisement delivered to owner.")
    except Exception as exc:
        print("Daily ad job error:", exc)

async def post_init(application):
    if application.job_queue is None:
        raise RuntimeError("JobQueue missing. Install python-telegram-bot[job-queue]==21.10")
    application.job_queue.run_daily(
        daily_ad_job, time=time(hour=4, minute=10, tzinfo=ETHIOPIA_TZ),
        name="elon_musk_daily_ad"
    )
    print("Daily advertisement scheduled for 04:10 Ethiopia time.")

# ========================= OWNER DRAFT WORKFLOW =========================
def is_announcement_trigger(text):
    lowered = text.lower()
    return any(w in lowered for w in (
        "ለgroup", "ለግሩፕ", "ለግሩፑ", "ለአባላት", "ለሜምበሮች",
        "መልዕክት አዘጋጅ", "ማስታወቂያ አዘጋጅ",
        "መልእክት አስተላልፍ", "መልዕክት አስተላልፍ", "መልእክት አስተላለፍ", "መልዕክት አስተላለፍ",
        "አስተላልፍ", "አስተላለፍ", "መልእክት ላክ", "መልዕክት ላክ",
        "prepare group", "group message", "create announcement", "announcement"
    ))

async def post_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or update.effective_user.id != OWNER_ID:
        return
    context.user_data["draft_state"] = "waiting_idea"
    await update.message.reply_text(
        "እሺ፣ ምንድን ነው መልዕክቱ?\n"
        "በጽሑፍ ወይም በድምፅ ላክልኝ (የፈለግከውን ቋንቋ ጠቅሰህ)፤ Preview አሳይህና ✅ Approve & Send ስትል ወደ ግሩፑ እልከዋለሁ።"
    )

async def voice_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or update.effective_user.id != OWNER_ID:
        return
    text = " ".join(context.args).strip()
    if text:
        await update.message.reply_text("🎙️ ድምፁን እያዘጋጀሁ ነው...")
        draft = await create_group_draft(text)
        await show_voice_draft(update, context, draft)
        return
    context.user_data["draft_state"] = "waiting_voice_text"
    await update.message.reply_text(
        "🎙️ በድምፅ እንዲነበብ የምትፈልገውን መልዕክት ወይም መመሪያ (በፈለግከው ቋንቋ) ላክልኝ።"
    )

async def show_text_draft(update, context, draft):
    context.user_data["draft_text"] = draft
    context.user_data["draft_type"] = "text"
    context.user_data["draft_state"] = "preview"
    context.user_data.pop("draft_voice", None)
    await update.message.reply_text(
        "📝 GROUP MESSAGE PREVIEW\n\n" + draft + "\n\n👇 መልዕክቱን አረጋግጥ፦",
        reply_markup=draft_keyboard()
    )

async def show_voice_draft(update, context, draft):
    try:
        audio = await generate_voice_audio(
            draft,
            voice_name=BROADCAST_VOICE_NAME,
            style_instruction=MOTIVATIONAL_TTS_STYLE,
        )
        context.user_data["draft_text"] = draft
        context.user_data["draft_voice"] = audio
        context.user_data["draft_type"] = "voice"
        context.user_data["draft_state"] = "preview"
        await update.message.reply_text("🎙️ የድምፅ ማስታወቂያ Preview፦\n\n" + draft)
        stream = io.BytesIO(audio)
        stream.name = "elon_management_voice.ogg"
        await update.message.reply_voice(
            voice=stream, caption="🎙️ Elon Musk Management Voice Preview",
            reply_markup=draft_keyboard()
        )
    except Exception as exc:
        print("Voice draft error:", exc)
        await update.message.reply_text("⚠️ የድምፅ Preview አልተዘጋጀም፤ በጽሑፍ አሳይቼሃለሁ።")
        await show_text_draft(update, context, draft)

async def owner_text_message(update, context):
    if not update.message or not update.message.text or update.effective_user.id != OWNER_ID:
        return
    text = update.message.text.strip()
    state = context.user_data.get("draft_state")
    if state == "waiting_voice_text":
        await update.message.reply_text("🎙️ ድምፁን እያዘጋጀሁ ነው...")
        draft = await create_group_draft(text)
        await show_voice_draft(update, context, draft)
        return
    if state in ("waiting_idea", "waiting_edit"):
        previous = context.user_data.get("draft_text") if state == "waiting_edit" else None
        previous_type = context.user_data.get("draft_type")
        await update.message.reply_text("🤖 መልዕክቱን እያዘጋጀሁ ነው...")
        draft = await create_group_draft(text, previous)
        if state == "waiting_edit" and previous_type == "voice":
            await show_voice_draft(update, context, draft)
        else:
            await show_text_draft(update, context, draft)
        return
    if is_announcement_trigger(text):
        context.user_data["draft_state"] = "waiting_idea"
        await update.message.reply_text(
            "እሺ፣ ምንድን ነው መልዕክቱ?\n"
            "በጽሑፍ ወይም በድምፅ ላክልኝ (የፈለግከውን ቋንቋ ጠቅሰህ)፤ Preview አሳይህና ✅ Approve & Send ስትል ወደ ግሩፑ እልከዋለሁ።"
        )
        return
    await answer_work_questions(update, context)

async def owner_voice_announcement(update, context, transcript):
    state = context.user_data.get("draft_state")
    previous = context.user_data.get("draft_text") if state == "waiting_edit" else None
    await update.message.reply_text("🎙️ ድምፁን እያዘጋጀሁ ነው...")
    draft = await create_group_draft(transcript, previous)
    await show_voice_draft(update, context, draft)

async def draft_callback(update, context):
    query = update.callback_query
    if not query:
        return
    if query.from_user.id != OWNER_ID:
        await query.answer("ይህ ቁልፍ ለBot ባለቤቱ ብቻ ነው።", show_alert=True)
        return
    action = query.data
    if action == "draft_cancel":
        for key in ("draft_text", "draft_voice", "draft_type", "draft_state"):
            context.user_data.pop(key, None)
        await query.answer("ተሰርዟል።")
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text("❌ መልዕክቱ ተሰርዟል።")
        return
    if action == "draft_edit":
        context.user_data["draft_state"] = "waiting_edit"
        await query.answer()
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text("✏️ ምን እንድቀይር ትፈልጋለህ? በጽሑፍ ወይም በድምፅ ንገረኝ።")
        return
    if action == "draft_approve":
        draft = context.user_data.get("draft_text")
        kind = context.user_data.get("draft_type")
        if not draft or not GROUP_ID:
            await query.answer("መልዕክቱ ወይም GROUP_ID አልተገኘም።", show_alert=True)
            return
        try:
            if kind == "voice":
                audio = context.user_data.get("draft_voice")
                if not audio:
                    await query.answer("የድምፅ ፋይሉ አልተገኘም።", show_alert=True)
                    return
                stream = io.BytesIO(audio)
                stream.name = "elon_management_voice.ogg"
                await context.bot.send_voice(chat_id=GROUP_ID, voice=stream, caption="👑 Elon Musk Management")
            else:
                await context.bot.send_message(
                    chat_id=GROUP_ID, text=draft, disable_web_page_preview=True
                )
            for key in ("draft_text", "draft_voice", "draft_type", "draft_state"):
                context.user_data.pop(key, None)
            await query.answer("ተልኳል!")
            await query.edit_message_reply_markup(reply_markup=None)
            await query.message.reply_text("✅ መልዕክቱ ወደ Elon Musk Management Group ተልኳል!")
        except Exception as exc:
            print("Broadcast send error:", exc)
            await query.answer("መላክ አልተቻለም። Bot በGroup ውስጥ ፈቃድ እንዳለው ፈትሽ።", show_alert=True)

# ========================= WELCOME / MOTIVATIONAL PERSONALIZED VOICE =========================
async def detect_gender(first_name):
    if not first_name:
        return "neutral"
    key = first_name.strip().lower()
    if not key:
        return "neutral"
    if key in GENDER_CACHE:
        return GENDER_CACHE[key]
    if not GEMINI_CLIENT:
        return "neutral"
    try:
        result = await gemini_request(lambda: GEMINI_CLIENT.aio.models.generate_content(
            model=GEMINI_MODEL,
            contents=(
                f"Determine if the first name '{first_name}' (which may be Ethiopian/Amharic, "
                "Arabic, or international) is typically male, female, or neutral/unknown. "
                "Reply with ONLY one word: male, female, or neutral."
            ),
            config=types.GenerateContentConfig(temperature=0.0, max_output_tokens=10),
        ))
        ans = (result.text or "").strip().lower()
        if "female" in ans:
            gender = "female"
        elif "male" in ans:
            gender = "male"
        else:
            gender = "neutral"
        GENDER_CACHE[key] = gender
        return gender
    except Exception as exc:
        print("Gender detection error:", exc)
        return "neutral"

def build_welcome_voice_text(name, gender):
    if gender == "male":
        return (
            f"ሰላም {name}! እኛ በኤሎን ማስክ የተፈለሰፍን ኦፊሴላዊ የAI ማናጀሮች ነን። "
            "ወደ ኤሎን ማስክ የሽልማትና የዕድገት ማህበረሰብ እንኳን በደህና መጣህ! "
            "ኤሎን ማስክ ይህን ፕሮግራም የጀመረው ትልቅ ዓለም አቀፍ የዲጂታል ማህበረሰብ ለመገንባትና "
            "ቀድመው የተቀላቀሉ ንቁ አባላትን በዶላር ለመሸለም ነው። "
            "ጓደኞችህን በመጋበዝ ሽልማትህን ከመጀመርህ በፊት አሁኑኑ ቻናላችንን ተቀላቀልና "
            "I've Joined የሚለውን ቁልፍ ተጫን። መልካም ጅማሬ!"
        )
    if gender == "female":
        return (
            f"ሰላም {name}! እኛ በኤሎን ማስክ የተፈለሰፍን ኦፊሴላዊ የAI ማናጀሮች ነን። "
            "ወደ ኤሎን ማስክ የሽልማትና የዕድገት ማህበረሰብ እንኳን በደህና መጣሽ! "
            "ኤሎን ማስክ ይህን ፕሮግራም የጀመረው ትልቅ ዓለም አቀፍ የዲጂታል ማህበረሰብ ለመገንባትና "
            "ቀድመው የተቀላቀሉ ንቁ አባላትን በዶላር ለመሸለም ነው። "
            "ጓደኞችሽን በመጋበዝ ሽልማትሽን ከመጀመርሽ በፊት አሁኑኑ ቻናላችንን ተቀላቀዪና "
            "I've Joined የሚለውን ቁልፍ ተጫኚ። መልካም ጅማሬ!"
        )
    return (
        f"ሰላም {name}! እኛ በኤሎን ማስክ የተፈለሰፍን ኦፊሴላዊ የAI ማናጀሮች ነን። "
        "ወደ ኤሎን ማስክ የሽልማትና የዕድገት ማህበረሰብ እንኳን በደህና መጡ! "
        "ኤሎን ማስክ ይህን ፕሮግራም የጀመረው ትልቅ ዓለም አቀፍ የዲጂታል ማህበረሰብ ለመገንባትና "
        "ቀድመው የተቀላቀሉ ንቁ አባላትን በዶላር ለመሸለም ነው። "
        "ጓደኞችዎን በመጋበዝ ሽልማትዎን ከመጀመርዎ በፊት አሁኑኑ ቻናላችንን ይቀላቀሉና "
        "I've Joined የሚለውን ቁልፍ ይጫኑ። መልካም ጅማሬ!"
    )

async def get_welcome_voice(name, gender="neutral"):
    if gender not in WELCOME_VOICE_NAMES:
        gender = "neutral"
    try:
        voice_text = build_welcome_voice_text(name, gender)
        return await generate_voice_audio(
            voice_text,
            voice_name=WELCOME_VOICE_NAMES[gender],
            style_instruction=DEFAULT_TTS_STYLE,
        )
    except Exception as exc:
        print(f"Welcome TTS error ({gender}):", exc)
        return None

def build_welcome_text(name, gender):
    if gender == "male":
        return (
            f"👋 ሰላም {name}! እንኳን ወደ Elon Musk Rewards ማኔጅመንት በደህና መጣህ!\n"
            "👑 WELCOME TO ELON MUSK MANAGEMENT\n\n"
            "🌟 ትልቅ የፋይናንስ ለውጥ የሚጀምረው ዛሬ ባገኘኸው ዕድል ላይ እርምጃ ስትወስድ ነው። "
            "ትክክለኛው ቦታ ላይ ነህ — ጓደኞችህን በመጋበዝ ዶላር ለመሰብሰብ ዛሬውኑ ጀምር! 💪\n\n"
            "1️⃣ JOIN CHANNEL ተጫን።\n"
            "2️⃣ Channel ተቀላቀል።\n"
            "3️⃣ I've Joined ተጫን።\n\n"
            "🌍 Choose your language below / ቋንቋህን ከታች ምረጥ፦"
        )
    if gender == "female":
        return (
            f"👋 ሰላም {name}! እንኳን ወደ Elon Musk Rewards ማኔጅመንት በደህና መጣሽ!\n"
            "👑 WELCOME TO ELON MUSK MANAGEMENT\n\n"
            "🌟 ትልቅ የፋይናንስ ለውጥ የሚጀምረው ዛሬ ባገኘሽው ዕድል ላይ እርምጃ ስትወስጂ ነው። "
            "ትክክለኛው ቦታ ላይ ነሽ — ጓደኞችሽን በመጋበዝ ዶላር ለመሰብሰብ ዛሬውኑ ጀምሪ! 💪\n\n"
            "1️⃣ JOIN CHANNEL ተጫኚ።\n"
            "2️⃣ Channel ተቀላቀዪ።\n"
            "3️⃣ I've Joined ተጫኚ።\n\n"
            "🌍 Choose your language below / ቋንቋሽን ከታች ምረጪ፦"
        )
    return (
        f"👋 ሰላም {name}! እንኳን ወደ Elon Musk Rewards ማኔጅመንት በደህና መጡ!\n"
        "👑 WELCOME TO ELON MUSK MANAGEMENT\n\n"
        "🌟 ትልቅ የፋይናንስ ለውጥ የሚጀምረው ዛሬ ባገኙት ዕድል ላይ እርምጃ ሲወስዱ ነው። "
        "ትክክለኛው ቦታ ላይ ነዎት — ጓደኞችዎን በመጋበዝ ዶላር ለመሰብሰብ ዛሬውኑ ይጀምሩ! 💪\n\n"
        "1️⃣ JOIN CHANNEL ይጫኑ።\n"
        "2️⃣ Channel ይቀላቀሉ።\n"
        "3️⃣ I've Joined ይጫኑ።\n\n"
        "🌍 Choose your language below / ቋንቋዎን ከታች ይምረጡ፦"
    )

async def welcome(update, context):
    if not update.message:
        return
    bot_username = context.bot.username
    if not bot_username:
        bot_info = await context.bot.get_me()
        bot_username = bot_info.username

    for user in update.message.new_chat_members:
        if user.is_bot:
            continue
        chat_id = update.effective_chat.id
        try:
            await context.bot.restrict_chat_member(
                chat_id=chat_id, user_id=user.id, permissions=permissions(False)
            )
        except Exception as exc:
            print("Member restriction error:", exc)
        name = user.first_name or "Friend"
        gender = await detect_gender(user.first_name)
        text = build_welcome_text(name, gender)
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📢 JOIN REWARDS CHANNEL", url=CHANNEL_LINK)],
            [InlineKeyboardButton("✅ I've Joined", callback_data=f"verify:{user.id}")],
            [InlineKeyboardButton("💬 በPrivate ቻት አውራኝ / Private Chat", url=f"https://t.me/{bot_username}?start=psy_start")],
            *language_buttons(user.id),
        ])
        # አዲሱ አባል ቀድሞ ቦቱን Start ብሎት ከሆነ በPrivate ቻት ይልክለታል
        try:
            await context.bot.send_message(
                chat_id=user.id,
                text=(
                    f"👋 Welcome {name}! / እንኳን በደህና መጣህ!\n\n"
                    "🌍 Choose your preferred language below, then ask me anything:"
                ),
                reply_markup=InlineKeyboardMarkup(language_buttons(user.id)),
            )
        except Exception:
            pass

        # Welcome ድምፅ
        try:
            audio = await get_welcome_voice(name, gender)
            if audio:
                stream = io.BytesIO(audio)
                stream.name = f"welcome_voice_{gender}.ogg"
                await update.message.reply_voice(voice=stream, caption="🎙️ ELON MUSK REWARDS")
        except Exception as exc:
            print("Welcome voice send error:", exc)

        # Welcome ፎቶ እና ቁልፎች
        try:
            if IMAGE.exists():
                with IMAGE.open("rb") as photo:
                    await update.message.reply_photo(
                        photo=photo, caption=text, reply_markup=keyboard
                    )
            else:
                await update.message.reply_text(text, reply_markup=keyboard)
        except Exception as exc:
            print("Welcome message error:", exc)

# ========================= PSYCHOLOGY-BASED MEMBER ONBOARDING =========================
PSYCHOLOGY_QUESTIONS = {
    1: {
        "text": (
            "🧭 **የገቢ ግብህን እወቅ — 1/3**\n\n"
            "ከElon Musk Rewards ፕሮግራም በዋናነት ምን ማግኘት ትፈልጋለህ?"
        ),
        "options": [
            ("💵 የመጀመሪያ ዲጂታል ገቢዬን መጀመር", "skill"),
            ("🚀 የኦንላይን ስራዎችን (Tello) መስራት", "work"),
            ("💡 አዳዲስ የገቢ እድሎችንና AI Tools ማወቅ", "ai"),
            ("👥 ጓደኞቼን በመጋበዝ ዶላር ($) ማግኘት", "community"),
        ],
    },
    2: {
        "text": (
            "🔎 **የሚያግድህን ነገር እንለይ — 2/3**\n\n"
            "አሁን የራስህን ገቢ ለመጀመር በብዛት የሚያስቸግርህ ምንድነው?"
        ),
        "options": [
            ("ትክክለኛ መረጃ እና መመሪያ ማጣት", "information"),
            ("ልምድ ወይም ክህሎት ማጣት", "experience"),
            ("ስልክና ኢንተርኔት ብቻ መኖሩ", "time"),
            ("ከየት እንደምጀምር በትክክል አለማወቅ", "direction"),
        ],
    },
    3: {
        "text": (
            "🚀 **የመጀመሪያው እርምጃ — 3/3**\n\n"
            "ዛሬ የመጀመሪያ ዶላርህን ለማግኘት ምን ለማድረግ ዝግጁ ነህ?"
        ),
        "options": [
            ("10 ደቂቃ መመሪያዎችን በትጋት ማንበብ", "learn10"),
            ("የግል የግብዣ ሊንኬን (Invite) ማጋራት", "read"),
            ("አንደኛውን የTello ስራ መጀመር", "ask"),
            ("የሚገኙትን የሽልማት መንገዶች መመርመር", "explore"),
        ],
    },
}

async def send_psychology_question(chat_id, user_id, step, context):
    question = PSYCHOLOGY_QUESTIONS[step]
    rows = [
        [InlineKeyboardButton(label, callback_data=f"psy:{step}:{user_id}:{value}")]
        for label, value in question["options"]
    ]
    rows.append([
        InlineKeyboardButton("⏭️ ይህን ጥያቄ ዝለል", callback_data=f"psy:{step}:{user_id}:skip")
    ])
    sent = await context.bot.send_message(
        chat_id=chat_id,
        text=question["text"],
        reply_markup=InlineKeyboardMarkup(rows),
        parse_mode="Markdown",
    )
    context.user_data["psy_active_message_id"] = sent.message_id

def build_personal_guidance(answers):
    goal = answers.get("goal", "skill")
    obstacle = answers.get("obstacle", "direction")
    action = answers.get("action", "learn10")

    goal_text = {
        "skill": "የመጀመሪያ ዲጂታል ገቢህን ለመጀመር ከፈለግህ፣ ከማኔጅመንቱ የሚሰጡ ቀላል የስራ መመሪያዎችን አሁኑኑ መከተል ጀምር።",
        "work": "የTello ስራዎችን ስትሰራ፣ የስራዎችንና የክፍያዎችን ሁኔታ በአፑ ውስጥ በጥንቃቄ ተመልከት።",
        "ai": "አዳዲስ የገቢ መንገዶችን ለመማር፣ በመድረኩ የሚጋሩትን ጠቃሚ ምክሮች በየቀኑ ተከታተል።",
        "community": "ጓደኞችህን በመጋበዝ ዶላር ለማግኘት፣ የግል መጋበዣ ሊንክህን (Invite) ወስደህ ለቅርብ ጓደኞችህ ላክ።",
    }.get(goal, "በአንድ ግልጽ ግብ ላይ ትኩረት አድርግ።")

    obstacle_text = {
        "information": "መረጃ ሲያስፈልግህ ከማኔጅመንቱ የሚላኩትን መመሪያዎች ብቻ ተከታተል፤ ያልተረጋገጠ ወሬ አትስማ።",
        "experience": "ልምድ በተደጋጋሚ ሙከራ ይገኛል፤ ዛሬውኑ ቀላል ተግባር ጀምርና ቀስ በቀስ አሻሽል።",
        "time": "ስልክና ኢንተርኔት ብቻ ካለህ፣ ስልክህን በመጠቀም ዛሬውኑ የመጀመሪያ ዶላርህን ለመሰብሰብ ትልቅ ዕድል አለህ።",
        "direction": "ከየት እንደምትጀምር ካላወቅህ፣ የግብዣ ሊንክህን ለጓደኞችህ በማጋራት የመጀመሪያ ገቢህን ዛሬውኑ ሞክር።",
    }.get(obstacle, "ችግሩን በትንሽ ክፍሎች ከፋፍለህ መፍታት ጀምር።")

    action_text = {
        "learn10": "ዛሬ 10 ደቂቃ መመሪያዎችን ለማንበብ መቁረጥህ ጥሩ መነሻ ነው።",
        "read": "ዛሬ የግል መጋበዣ ሊንክህን ለማጋራት መዘጋጀትህ ፈጣን ዶላር ለማግኘት የመጀመሪያው እርምጃ ነው።",
        "ask": "ዛሬ የTello ስራን ለመጀመር መቁረጥህ ትልቅ ውጤት ያመጣልሃል።",
        "explore": "ዛሬ ያሉትን እድሎች በጥንቃቄ መመርመርህ ጥሩ መነሻ ነው።",
    }.get(action, "ትንሽ እርምጃ መውሰድህ ጥሩ መነሻ ነው።")

    return (
        "🌱 **የElon Musk Rewards የመጀመሪያ መመሪያህ**\n\n"
        + goal_text + "\n\n"
        + obstacle_text + "\n\n"
        + action_text + "\n\n"
        "💡 **ለማስታወስ፦** ትልቅ ውጤት በትንሽ፣ በተደጋጋሚ እርምጃዎች ሊገነባ ይችላል።\n\n"
        "👑 እንኳን ወደ Elon Musk Rewards ማኔጅመንት በደህና መጣህ!"
    )

async def psychology_callback(update, context):
    query = update.callback_query
    if not query or not query.message:
        return
    try:
        _, step_text, user_text, choice = query.data.split(":", 3)
        step = int(step_text)
        target_id = int(user_text)
    except (ValueError, IndexError):
        await query.answer("ይህ ምርጫ ትክክል አይደለም።", show_alert=True)
        return

    if query.from_user.id != target_id:
        await query.answer("ይህ ጥያቄ ለሌላ አባል ነው።", show_alert=True)
        return

    if step not in (1, 2, 3):
        await query.answer("የጥያቄው ቁጥር ትክክል አይደለም።", show_alert=True)
        return

    if context.user_data.get("psy_done"):
        await query.answer("ይህን የመጀመሪያ መመሪያ አስቀድመህ ጨርሰሃል።")
        return

    active_message_id = context.user_data.get("psy_active_message_id")
    if active_message_id is not None and query.message.message_id != active_message_id:
        await query.answer("ይህ የቀድሞ ጥያቄ ነው፤ እባክህ የመጨረሻውን ጥያቄ ተጠቀም።", show_alert=True)
        return

    expected = context.user_data.get("psy_step")
    if expected is not None and step != expected:
        context.user_data["psy_step"] = step

    allowed = {value for _, value in PSYCHOLOGY_QUESTIONS[step]["options"]}
    if choice != "skip" and choice not in allowed:
        await query.answer("የተመረጠው ምላሽ አልተቀበለም።", show_alert=True)
        return

    answers = context.user_data.setdefault("psy_answers", {})
    answer_key = {1: "goal", 2: "obstacle", 3: "action"}[step]
    if choice != "skip":
        answers[answer_key] = choice

    await query.answer("ምርጫህ ተቀብሏል።")
    try:
        await query.edit_message_reply_markup(reply_markup=None)
    except Exception as exc:
        print("Psychology keyboard update error:", exc)

    if step < 3:
        context.user_data["psy_step"] = step + 1
        await send_psychology_question(
            chat_id=query.message.chat.id,
            user_id=target_id,
            step=step + 1,
            context=context,
        )
        return

    context.user_data["psy_done"] = True
    context.user_data.pop("psy_step", None)
    context.user_data.pop("psy_active_message_id", None)
    await context.bot.send_message(
        chat_id=query.message.chat.id,
        text=build_personal_guidance(answers),
        reply_markup=work_keyboard(),
        parse_mode="Markdown",
        disable_web_page_preview=True,
    )
    context.user_data.pop("psy_answers", None)

# ========================= CHANNEL VERIFICATION =========================
async def verify_member(update, context):
    query = update.callback_query
    if not query or not query.message:
        return
    try:
        target_id = int(query.data.split(":")[1])
    except (ValueError, IndexError):
        await query.answer("ማረጋገጫው ትክክል አይደለም።", show_alert=True)
        return
    if query.from_user.id != target_id:
        await query.answer("ይህ ማረጋገጫ ለሌላ አባል ነው።", show_alert=True)
        return
    try:
        member = await context.bot.get_chat_member(CHANNEL, target_id)
        joined = member.status in ("member", "administrator", "creator")
        if member.status == "restricted" and getattr(member, "is_member", False):
            joined = True
        if not joined:
            await query.answer("❌ እባክዎ ቻናሉን መጀመሪያ ይቀላቀሉ!", show_alert=True)
            return
        await context.bot.restrict_chat_member(
            chat_id=query.message.chat.id,
            user_id=target_id,
            permissions=permissions(True)
        )
        await query.answer("✅ ተረጋግጧል!")
        await query.edit_message_reply_markup(reply_markup=None)

        bot_username = context.bot.username
        if not bot_username:
            bot_info = await context.bot.get_me()
            bot_username = bot_info.username

        sent_in_private = False
        if not context.user_data.get("psy_done") and not context.user_data.get("psy_step"):
            try:
                context.user_data["psy_step"] = 1
                await send_psychology_question(
                    chat_id=target_id,
                    user_id=target_id,
                    step=1,
                    context=context,
                )
                sent_in_private = True
            except Exception as exc:
                print("Private onboarding send error (user hasn't started bot):", exc)
                context.user_data.pop("psy_step", None)

        if sent_in_private:
            await query.message.reply_text(
                "🎉 እንኳን ደስ አለህ!\n\n"
                "✅ የቻናል አባልነትህ ተረጋግጧል።\n"
                "📩 የመጀመሪያ መመሪያህን በPrivate Chat ልኬልሃለሁ፤ እዚያ ገብተህ ቀጥል!"
            )
        else:
            private_kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(
                    "💬 ጥያቄና መመሪያ በPrivate ጀምር",
                    url=f"https://t.me/{bot_username}?start=psy_start"
                )]
            ])
            await query.message.reply_text(
                "🎉 እንኳን ደስ አለህ!\n\n"
                "✅ የቻናል አባልነትህ ተረጋግጧል።\n"
                "👇 የግል መመሪያህን እና ጥያቄዎችህን በPrivate Chat ለመጀመር ከታች ያለውን ቁልፍ ተጫን፦",
                reply_markup=private_kb
            )
    except Exception as exc:
        print("Membership verification error:", exc)
        try:
            await query.answer("⚠️ ማረጋገጥ አልተሳካም። እንደገና ይሞክሩ።", show_alert=True)
        except Exception:
            pass

# ========================= VOICE HANDLER (PRIVATE ONLY) =========================
async def handle_voice(update, context):
    if not update.message or not update.message.voice:
        return
    if not GEMINI_CLIENT:
        await update.message.reply_text("⚠️ የማኔጅመንቱ AI አሁን አልተገናኘም።")
        return
    try:
        try:
            await context.bot.send_chat_action(update.effective_chat.id, "typing")
        except Exception:
            pass
        tg_file = await update.message.voice.get_file()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "incoming.ogg")
            await tg_file.download_to_drive(path)
            transcript = await transcribe_voice(path)
        if not transcript:
            await update.message.reply_text("ይቅርታ፣ ድምፅህን መረዳት አልቻልኩም። እንደገና ላክ።")
            return
        print("Voice transcription:", transcript)
        owner_private = (
            update.effective_user.id == OWNER_ID
            and update.effective_chat.type == "private"
        )
        if owner_private:
            state = context.user_data.get("draft_state")
            if state in ("waiting_idea", "waiting_edit", "waiting_voice_text"):
                await owner_voice_announcement(update, context, transcript)
                return
            if is_announcement_trigger(transcript):
                context.user_data["draft_state"] = "waiting_idea"
                await update.message.reply_text(
                    "እሺ፣ ምንድን ነው መልዕክቱ?\n"
                    "በጽሑፍ ወይም በድምፅ ላክልኝ (የፈለግከውን ቋንቋ ጠቅሰህ)፤ Preview አሳይህና ✅ Approve & Send ስትል ወደ ግሩፑ እልከዋለሁ።"
                )
                return
        preferred_lang = get_user_language_name(update.effective_user.id) if update.effective_user else None
        answer = get_work_answer(transcript, preferred_lang=preferred_lang)
        if answer is None:
            answer = await ask_gemini(transcript, preferred_lang=preferred_lang)
        # መልሱ በጽሑፍ ብቻ ይላካል
        await update.message.reply_text(answer, reply_markup=work_keyboard())
    except Exception as exc:
        print("Voice processing error:", exc)
        await update.message.reply_text("⚠️ የድምፅ መልዕክቱን ማስተናገድ አልተቻለም። እንደገና ሞክር።")

# ========================= START / ERRORS / MAIN =========================
async def start(update, context):
    user = update.effective_user
    if user:
        data = load_community_data()
        is_new = str(user.id) not in data["users"]
        record = ensure_user_record(data, user)
        if is_new and context.args and context.args[0].startswith("ref_"):
            referrer_id = context.args[0][4:]
            if referrer_id.isdigit() and referrer_id != str(user.id) and referrer_id in data["users"]:
                record["referred_by"] = referrer_id
                data["users"][referrer_id]["referrals"] += 1
                ref_usd = calc_usd(
                    data["users"][referrer_id]["referrals"],
                    data["users"][referrer_id].get("points", 0),
                )
                try:
                    await context.bot.send_message(
                        chat_id=int(referrer_id),
                        text=(
                            f"🎉 እንኳን ደስ አለህ! {record['name']} በአንተ መጋበዣ ሊንክ ተቀላቅሏል!\n"
                            f"💵 +$0.17 USD አግኝተሃል (በየ {INVITES_PER_DOLLAR} ሰው $1.00 USD ይጨመራል)።\n"
                            f"💰 ጠቅላላ ቀሪ ሂሳብህ፦ ${ref_usd:.2f} USD"
                        ),
                    )
                except Exception as exc:
                    print("Referrer notification error:", exc)
        save_community_data(data)

        if context.args and context.args[0] == "psy_start":
            if not context.user_data.get("psy_done"):
                context.user_data["psy_step"] = 1
                await send_psychology_question(
                    chat_id=update.effective_chat.id,
                    user_id=user.id,
                    step=1,
                    context=context,
                )
                return

    await update.message.reply_text(
        "👑 እንኳን ወደ Elon Musk Rewards ማኔጅመንት ቦት በደህና መጣህ!\n\n"
        "ስለ ሽልማቶች፣ ጓደኞችን ስለመጋበዝ፣ Tello፣ ምዝገባ ወይም ሌላ ጥያቄ ጠይቀኝ።\n"
        "🌍 ቋንቋ ለመቀየር /lang በለኝ።\n\n"
        "📝 ለGroup ማስታወቂያ /post በለኝ ወይም «መልእክት አስተላልፍ» ብለህ ጻፍ/ተናገር።\n"
        "🎙️ ጽሑፍን በድምፅ ወደ Group ለመላክ /voice በለኝ።",
        reply_markup=work_keyboard()
    )

async def error_handler(update, context):
    print("Telegram application error:", context.error)

def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is missing from environment variables")
    if not GEMINI_API_KEY:
        print("WARNING: GEMINI_API_KEY is missing; Gemini features are disabled.")
    if not OWNER_ID:
        raise RuntimeError("OWNER_ID is missing from environment variables")
    if not GROUP_ID:
        raise RuntimeError("GROUP_ID is missing from environment variables")

    app = (
        Application.builder()
        .token(TOKEN)
        .post_init(post_init)
        .connect_timeout(30)
        .read_timeout(60)
        .write_timeout(60)
        .pool_timeout(30)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("id", get_ids))
    app.add_handler(CommandHandler("lang", lang_command))
    app.add_handler(CommandHandler("invite", invite_command))
    app.add_handler(CommandHandler("checkin", checkin_command))
    app.add_handler(CommandHandler("top", top_command))
    app.add_handler(CommandHandler("post", post_command))
    app.add_handler(CommandHandler("voice", voice_command))
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome))
    app.add_handler(CallbackQueryHandler(verify_member, pattern=r"^verify:\d+$"))
    app.add_handler(CallbackQueryHandler(language_callback, pattern=r"^lang:"))
    app.add_handler(CallbackQueryHandler(psychology_callback, pattern=r"^psy:"))
    app.add_handler(CallbackQueryHandler(draft_callback, pattern=r"^draft_(approve|edit|cancel)$"))
    app.add_handler(CallbackQueryHandler(community_callback, pattern=r"^comm_(invite|checkin|top)$"))

    # Owner's private messages are handled before the general text handler.
    app.add_handler(MessageHandler(
        filters.ChatType.PRIVATE & filters.User(user_id=OWNER_ID)
        & filters.TEXT & ~filters.COMMAND,
        owner_text_message
    ))
    # Voice works in Private Chat (for owner announcements or voice questions -> text reply)
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.VOICE, handle_voice))
    # Text Q&A works in both Private Chat and Groups (group replies only to questions, text-only)
    app.add_handler(MessageHandler(
        (filters.ChatType.PRIVATE | filters.ChatType.GROUPS) & filters.TEXT & ~filters.COMMAND,
        answer_work_questions
    ))
    app.add_error_handler(error_handler)

    print("Elon Musk Rewards Assistant Bot is running...")
    app.run_polling()

if __name__ == "__main__":
    main()

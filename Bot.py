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

# የፋውንዴሽኑ ስምና አድራሻዎች
BRAND_NAME_AM = "ጆን ዳንኤል ፋውንዴሽን"
BRAND_NAME_EN = "John Daniel Foundation"

BOT_USERNAME = "Hussvibewelcombot"
BOT_LINK = f"https://t.me/{BOT_USERNAME}"

GROUP_LINK = "https://t.me/johndanielfoundetion"
CHANNEL = "@Johndanielfoundation"
CHANNEL_LINK = "https://t.me/Johndanielfoundation"
TELLO_LINK = "https://static-cdn.tellowebs.com/web/invite.html#/invite-host?uid=2115950"
CONTACT_USERNAME = "@johndanield"
CONTACT_LINK = "https://t.me/johndanield"

BASE_DIR = Path(__file__).resolve().parent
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

USER_PROFILE_CACHE = {}

ETHIOPIA_TZ = ZoneInfo("Africa/Addis_Ababa")

# የሽልማት ዋጋዎች (ETB / ብር)
TARGET_INVITES = 100          # ግቡ 100 ሰው እንዲሆን
TARGET_REWARD_BIRR = 10000    # ጠቅላላ ሽልማት (10,000 ብር)
BIRR_PER_INVITE = 100         # በ1 ሰው = 100 ብር (100 * 100 = 10,000 ብር)
DAILY_BONUS_BIRR = 50         # ዕለታዊ ቦነስ = 50 ብር

# በየስንት ሰዓቱ የእውነተኛ አባላት የግብዣ ሁኔታ ግሩፑ ላይ ይላክ?
PROGRESS_INTERVAL_HOURS = 6

# ከ1 በላይ Gemini API Key በኮማ (,) ለይቶ መቀበል ይችላል
GEMINI_API_KEYS = [k.strip() for k in (GEMINI_API_KEY or "").split(",") if k.strip()]
GEMINI_CLIENT = genai.Client(api_key=GEMINI_API_KEYS[0]) if GEMINI_API_KEYS else None
TTS_CLIENTS = [
    genai.Client(api_key=k, http_options={"api_version": "v1beta"})
    for k in GEMINI_API_KEYS
]
TTS_CLIENT = TTS_CLIENTS[0] if TTS_CLIENTS else None

# ========================= COMMON HELPERS =========================
def calc_birr(referrals, bonus_birr=0):
    """የግብዣዎችን ብዛት እና ዕለታዊ ቦነስ ወደ ብር (ETB) ይቀይራል።"""
    return (int(referrals) * BIRR_PER_INVITE) + int(bonus_birr)

def has_geez_script(text):
    return any("\u1200" <= ch <= "\u139f" or "\u2d80" <= ch <= "\u2ddf" for ch in (text or ""))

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

def work_keyboard(lang="am"):
    labels = {
        "am": (
            "📲 Tello አፕን ክፈት / ተመዝገብ",
            "💬 ከማኔጅመንት ጋር ተገናኝ",
            f"🎁 የእኔ መጋበዣ ሊንክ ({TARGET_REWARD_BIRR:,} ብር)",
            f"💵 ዕለታዊ ቦነስ ({DAILY_BONUS_BIRR} ብር)",
            "🏆 ከፍተኛ ተሸላሚዎች (Leaderboard)",
        ),
        "en": (
            "📲 Open / Register on Tello",
            "💬 Contact Management",
            f"🎁 My Referral Link ({TARGET_REWARD_BIRR:,} ETB)",
            f"💵 Daily Bonus ({DAILY_BONUS_BIRR} ETB)",
            "🏆 Top Earners (Leaderboard)",
        ),
        "om": (
            "📲 Appii Tello Bani / Galmaa'i",
            "💬 Maaneejimantii Quunnami",
            f"🎁 Liinkii Affeerraa Koo ({TARGET_REWARD_BIRR:,} ETB)",
            f"💵 Badhaasa Guyyaa ({DAILY_BONUS_BIRR} ETB)",
            "🏆 Badhaafamtoota Olaanoo (Leaderboard)",
        ),
        "ar": (
            "📲 افتح / سجّل في تطبيق Tello",
            "💬 تواصل مع الإدارة",
            f"🎁 رابط الدعوة الخاص بي ({TARGET_REWARD_BIRR:,} بر)",
            f"💵 المكافأة اليومية ({DAILY_BONUS_BIRR} بر)",
            "🏆 قائمة المتصدرين (Leaderboard)",
        ),
        "fr": (
            "📲 Ouvrir / S'inscrire sur Tello",
            "💬 Contacter la Direction",
            f"🎁 Mon Lien de Parrainage ({TARGET_REWARD_BIRR:,} ETB)",
            f"💵 Bonus Quotidien ({DAILY_BONUS_BIRR} ETB)",
            "🏆 Meilleurs Gagnants (Leaderboard)",
        ),
        "es": (
            "📲 Abrir / Registrarse en Tello",
            "💬 Contactar con Administración",
            f"🎁 Mi Enlace de Invitación ({TARGET_REWARD_BIRR:,} ETB)",
            f"💵 Bono Diario ({DAILY_BONUS_BIRR} ETB)",
            "🏆 Mejores Ganadores (Leaderboard)",
        ),
    }
    b_tello, b_contact, b_invite, b_checkin, b_top = labels.get(lang, labels["am"])
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(b_tello, url=TELLO_LINK)],
        [InlineKeyboardButton(b_contact, url=CONTACT_LINK)],
        [
            InlineKeyboardButton(b_invite, callback_data="comm_invite"),
            InlineKeyboardButton(b_checkin, callback_data="comm_checkin"),
        ],
        [InlineKeyboardButton(b_top, callback_data="comm_top")],
    ])

def draft_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Approve & Send", callback_data="draft_approve")],
        [InlineKeyboardButton("📌 Approve, Send & Pin", callback_data="draft_approve_pin")],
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

# ========================= REAL REFERRAL PROGRESS UPDATES =========================
def build_real_progress_message():
    data = load_community_data()
    active_users = [
        u for u in data.get("users", {}).values()
        if int(u.get("referrals", 0)) > 0
    ]
    if not active_users:
        return None

    active_users.sort(key=lambda u: int(u.get("referrals", 0)), reverse=True)
    lines = [f"📊 የአባላት የግብዣ ሁኔታ (ግብ፦ {TARGET_INVITES} ሰው)\n"]
    for u in active_users[:5]:
        refs = int(u.get("referrals", 0))
        rem = max(0, TARGET_INVITES - refs)
        status = "✅ ግቡ ተሞልቷል!" if rem == 0 else f"{rem} ሰው ይቀራል"
        lines.append(f"👤 {u['name']} — {refs}/{TARGET_INVITES} ግብዣ ({status})")
    lines.append(f"\n🔗 የግል መጋበዣ ሊንክ ለመውሰድ @{BOT_USERNAME} ን ከፍተው /invite ይበሉ።")
    return "\n".join(lines)

async def real_progress_job(context: ContextTypes.DEFAULT_TYPE):
    if not GROUP_ID:
        return
    msg = build_real_progress_message()
    if not msg:
        return
    try:
        await context.bot.send_message(
            chat_id=GROUP_ID,
            text=msg,
            disable_web_page_preview=True,
        )
        print("Real progress update sent to group.")
    except Exception as exc:
        print("Real progress job error:", exc)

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
            "points": 0,  # ዕለታዊ ቦነስ በብር
            "referrals": 0,
            "referred_by": None,
            "last_checkin": None,
            "lang": None,
            "lang_source": None,
        }
    else:
        data["users"][uid]["name"] = name
        data["users"][uid].setdefault("lang", None)
        data["users"][uid].setdefault("lang_source", None)
        data["users"][uid].setdefault("points", 0)
        data["users"][uid].setdefault("referrals", 0)
    return data["users"][uid]

def get_user_lang_code(user_id, fallback="am"):
    data = load_community_data()
    code = data.get("users", {}).get(str(user_id), {}).get("lang")
    return code if code in SUPPORTED_LANGUAGES else fallback

def get_user_lang_info(user_id):
    data = load_community_data()
    u = data.get("users", {}).get(str(user_id), {})
    code = u.get("lang")
    source = u.get("lang_source") or "auto"
    if code in SUPPORTED_LANGUAGES:
        return code, SUPPORTED_LANGUAGES[code][1], source
    return None, None, None

def build_start_menu_text(lang="am", is_owner=False):
    if is_owner:
        return (
            f"🏛 እንኳን ወደ {BRAND_NAME_AM} ማኔጅመንት ቦት በደህና መጣህ!\n\n"
            f"ስለ {TARGET_REWARD_BIRR:,} ብር ድጋፍ (ግብ፦ {TARGET_INVITES} ሰው)፣ ጓደኞችን ስለመጋበዝ፣ Tello ወይም ሌላ ጥያቄ ጠይቀኝ።\n"
            "🌍 ቋንቋ ለመቀየር /lang በለኝ።\n\n"
            "📝 ለGroup ማስታወቂያ /post በለኝ ወይም «ለግሩፑ ... ብለህ ላክ» ብለህ በጽሑፍ/በድምፅ እዘዘኝ።\n"
            "🎙️ ጽሑፍን በድምፅ ወደ Group ለመላክ /voice በለኝ (ወይም ትእዛዝህ ላይ «በድምፅ» በል)።\n"
            "📌 መጨረሻ የተላከን መልእክት ፒን ለማድረግ «ፒን አድርገው» ወይም «ስቀለው» በለኝ።"
        )
    menus = {
        "am": (
            f"🏛 እንኳን ወደ {BRAND_NAME_AM} ይፋዊ የእርዳታና ሽልማት ቦት በደህና መጣህ!\n\n"
            f"🎁 {TARGET_INVITES} ሰዎችን ወደ ማህበረሰባችን በመጋበዝ {TARGET_REWARD_BIRR:,} ብር ቀጥተኛ የገንዘብ ድጋፍ ያግኙ!\n"
            "ስለ ሽልማቶች፣ ጓደኞችን ስለመጋበዝ፣ Tello፣ ምዝገባ ወይም ክፍያ ማንኛውንም ጥያቄ ጠይቀኝ።\n"
            "🌍 ቋንቋ ለመቀየር /lang በለኝ።"
        ),
        "en": (
            f"🏛 Welcome to the Official {BRAND_NAME_EN} Support & Rewards Bot!\n\n"
            f"🎁 Invite {TARGET_INVITES} friends to our community and qualify for {TARGET_REWARD_BIRR:,} ETB in direct financial support!\n"
            "Ask me anything about rewards, inviting friends, Tello tasks, registration, or payouts.\n"
            "🌍 Use /lang anytime to switch your preferred language."
        ),
        "om": (
            f"🏛 Baga gara Bootii Deeggarsaa fi Badhaasaa {BRAND_NAME_EN} nagaan dhuftan!\n\n"
            f"🎁 Hiriyoota {TARGET_INVITES} affeeruun deeggarsa maallaqaa {TARGET_REWARD_BIRR:,} ETB argachuuf gaafadhaa!\n"
            "Waa'ee badhaasaa, hiriyoota affeeruu, hojii Tello, galmee ykn kaffaltii na gaafadhaa.\n"
            "🌍 Yeroo barbaaddanitti afaan jijjiiruuf /lang jedhaa."
        ),
        "ar": (
            f"🏛 مرحباً بك في بوت الدعم والمكافآت الرسمي لـ {BRAND_NAME_EN}!\n\n"
            f"🎁 ادعُ {TARGET_INVITES} صديقاً إلى مجتمعنا للتأهل لدعم مالي بقيمة {TARGET_REWARD_BIRR:,} بر!\n"
            "اسألني أي شيء عن المكافآت، دعوة الأصدقاء، مهام Tello، التسجيل، أو السحب.\n"
            "🌍 استخدم /lang في أي وقت لتغيير لغتك المفضلة."
        ),
        "fr": (
            f"🏛 Bienvenue sur le Bot Officiel de {BRAND_NAME_EN} !\n\n"
            f"🎁 Invitez {TARGET_INVITES} amis pour être éligible à {TARGET_REWARD_BIRR:,} ETB de soutien financier !\n"
            "Posez-moi toutes vos questions sur les récompenses, le parrainage, Tello ou les paiements.\n"
            "🌍 Utilisez /lang à tout moment pour changer votre langue."
        ),
        "es": (
            f"🏛 ¡Bienvenido al Bot Oficial de {BRAND_NAME_EN}!\n\n"
            f"🎁 ¡Invita a {TARGET_INVITES} amigos para optar a {TARGET_REWARD_BIRR:,} ETB en apoyo financiero!\n"
            "Pregúntame cualquier cosa sobre recompensas, invitar amigos, Tello o pagos.\n"
            "🌍 Usa /lang en cualquier momento para cambiar tu idioma."
        ),
    }
    return menus.get(lang, menus["am"])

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
    record["lang_source"] = "explicit"
    save_community_data(data)

    _, _, confirm_text = SUPPORTED_LANGUAGES[lang_code]
    await query.answer("✅ Saved!")
    try:
        if query.message.chat.type == "private":
            await query.message.reply_text(
                confirm_text + "\n\n" + build_start_menu_text(lang=lang_code, is_owner=(target_id == OWNER_ID)),
                reply_markup=work_keyboard(lang=lang_code),
            )
        else:
            await query.message.reply_text(confirm_text)
    except Exception as exc:
        print("Language confirm error:", exc)

async def build_invite_text(user, context):
    data = load_community_data()
    record = ensure_user_record(data, user)
    lang = record.get("lang") or "am"
    save_community_data(data)
    invite_link = f"https://t.me/{BOT_USERNAME}?start=ref_{user.id}"
    refs = int(record.get("referrals", 0))
    remaining = max(0, TARGET_INVITES - refs)
    balance = calc_birr(refs, record.get("points", 0))
    name = record["name"]

    templates = {
        "am": (
            f"🏛 {BRAND_NAME_AM} — የእርዳታና ሽልማት ማዕከል\n\n"
            f"🔗 የ{name} የግል መጋበዣ ሊንክ፦\n"
            f"{invite_link}\n\n"
            f"👥 እስካሁን ያስገባሃቸው ሰዎች፦ {refs} / {TARGET_INVITES} ሰው\n"
            f"⏳ {TARGET_REWARD_BIRR:,} ብር ግብ ላይ ለመድረስ የቀረህ፦ {remaining} ሰው\n"
            f"💵 ጠቅላላ ቀሪ ሂሳብህ፦ {balance:,} ብር\n\n"
            f"🔥 የሽልማት መመሪያ፦\n"
            f"ለእያንዳንዱ ለምታመጣው ሰው {BIRR_PER_INVITE} ብር ይመዘገብልሃል! ({TARGET_INVITES} ሰው ሲሞላ {CONTACT_USERNAME} አግኝ)።\n"
            f"📢 ግሩፓችን፦ {GROUP_LINK}\n"
            "💡 ይህን ሊንክ ለጓደኞችህ በማጋራት ግብህን አሟላ!"
        ),
        "en": (
            f"🏛 {BRAND_NAME_EN} — Support & Rewards Hub\n\n"
            f"🔗 {name}'s Personal Referral Link:\n"
            f"{invite_link}\n\n"
            f"👥 Invited Members: {refs} / {TARGET_INVITES}\n"
            f"⏳ Remaining to reach {TARGET_INVITES} invites ({TARGET_REWARD_BIRR:,} ETB): {remaining}\n"
            f"💵 Your Current Balance: {balance:,} ETB\n\n"
            f"🔥 Rewards Guide:\n"
            f"Earn {BIRR_PER_INVITE} ETB credit for each friend you invite! Contact {CONTACT_USERNAME} when you reach {TARGET_INVITES} invites.\n"
            f"📢 Our Group: {GROUP_LINK}\n"
            "💡 Share your personal link with friends today!"
        ),
        "om": (
            f"🏛 {BRAND_NAME_EN} — Giddugala Deeggarsaa fi Badhaasaa\n\n"
            f"🔗 Liinkii Affeerraa Dhuunfaa {name}:\n"
            f"{invite_link}\n\n"
            f"👥 Namoota Affeeraman: {refs} / {TARGET_INVITES}\n"
            f"⏳ {TARGET_REWARD_BIRR:,} ETB ga'uuf kan hafe: nama {remaining}\n"
            f"💵 Baalaansii Waliigalaa Kee: {balance:,} ETB\n\n"
            f"🔥 Qajeelfama Badhaasaa:\n"
            f"Nama fiddan tokkoon tokkoon isaaniif {BIRR_PER_INVITE} ETB galmaa'a! ({TARGET_INVITES} yoo guutamu {CONTACT_USERNAME} quunnamaa).\n"
            f"📢 Garee Keenya: {GROUP_LINK}\n"
            "💡 Liinkii kana hiriyoota keessaniif qoodaa!"
        ),
        "ar": (
            f"🏛 {BRAND_NAME_EN} — مركز الدعم والمكافآت\n\n"
            f"🔗 رابط الدعوة الخاص بـ {name}:\n"
            f"{invite_link}\n\n"
            f"👥 الأعضاء المدعوون: {refs} / {TARGET_INVITES}\n"
            f"⏳ المتبقي للوصول إلى {TARGET_INVITES} دعوة ({TARGET_REWARD_BIRR:,} بر): {remaining}\n"
            f"💵 رصيدك الحالي: {balance:,} بر\n\n"
            f"🔥 دليل المكافآت:\n"
            f"يُسجل لك {BIRR_PER_INVITE} بر لكل صديق تدعوه! عند الوصول إلى {TARGET_INVITES} دعوة تواصل مع {CONTACT_USERNAME}.\n"
            f"📢 مجموعتنا: {GROUP_LINK}"
        ),
        "fr": (
            f"🏛 {BRAND_NAME_EN} — Centre de Soutien et Récompenses\n\n"
            f"🔗 Lien de parrainage de {name} :\n"
            f"{invite_link}\n\n"
            f"👥 Membres invités : {refs} / {TARGET_INVITES}\n"
            f"⏳ Restant pour atteindre {TARGET_INVITES} invités ({TARGET_REWARD_BIRR:,} ETB) : {remaining}\n"
            f"💵 Solde actuel : {balance:,} ETB\n\n"
            f"🔥 Guide :\n"
            f"{BIRR_PER_INVITE} ETB crédités par ami invité ! Contactez {CONTACT_USERNAME} une fois {TARGET_INVITES} invités atteints.\n"
            f"📢 Groupe : {GROUP_LINK}"
        ),
        "es": (
            f"🏛 {BRAND_NAME_EN} — Centro de Apoyo y Recompensas\n\n"
            f"🔗 Enlace de invitación de {name}:\n"
            f"{invite_link}\n\n"
            f"👥 Miembros invitados: {refs} / {TARGET_INVITES}\n"
            f"⏳ Faltan para llegar a {TARGET_INVITES} invitados ({TARGET_REWARD_BIRR:,} ETB): {remaining}\n"
            f"💵 Saldo actual: {balance:,} ETB\n\n"
            f"🔥 Guía:\n"
            f"¡{BIRR_PER_INVITE} ETB por cada amigo que invites! Contacta a {CONTACT_USERNAME} al completar {TARGET_INVITES} invitados.\n"
            f"📢 Grupo: {GROUP_LINK}"
        ),
    }
    return templates.get(lang, templates["am"])

def perform_checkin(user):
    data = load_community_data()
    record = ensure_user_record(data, user)
    lang = record.get("lang") or "am"
    name = record["name"]
    today = datetime.now(ETHIOPIA_TZ).strftime("%Y-%m-%d")
    balance = calc_birr(record["referrals"], record.get("points", 0))

    if record.get("last_checkin") == today:
        already_msgs = {
            "am": (
                f"✅ {name}፣ የዛሬውን ዕለታዊ ቦነስ አስቀድመህ ወስደሃል!\n"
                f"💵 ጠቅላላ ቀሪ ሂሳብህ፦ {balance:,} ብር\n"
                f"ነገ እንደገና ተመልሰህ ሌላ +{DAILY_BONUS_BIRR} ብር ውሰድ!"
            ),
            "en": (
                f"✅ {name}, you have already claimed today's daily bonus!\n"
                f"💵 Current Balance: {balance:,} ETB\n"
                f"Come back tomorrow to claim another +{DAILY_BONUS_BIRR} ETB!"
            ),
            "om": (
                f"✅ {name}, badhaasa guyyaa har'aa duraan fudhatteetta!\n"
                f"💵 Baalaansii Waliigalaa: {balance:,} ETB\n"
                f"Boru deebi'iitii +{DAILY_BONUS_BIRR} ETB biraa fudhadhu!"
            ),
            "ar": (
                f"✅ {name}، لقد حصلت بالفعل على مكافأة اليوم!\n"
                f"💵 رصيدك الحالي: {balance:,} بر\n"
                f"عد غداً للحصول على +{DAILY_BONUS_BIRR} بر إضافية!"
            ),
            "fr": (
                f"✅ {name}, vous avez déjà réclamé votre bonus quotidien aujourd'hui !\n"
                f"💵 Solde actuel : {balance:,} ETB\n"
                f"Revenez demain pour +{DAILY_BONUS_BIRR} ETB !"
            ),
            "es": (
                f"✅ {name}, ¡ya reclamaste tu bono diario de hoy!\n"
                f"💵 Saldo actual: {balance:,} ETB\n"
                f"¡Vuelve mañana para +{DAILY_BONUS_BIRR} ETB!"
            ),
        }
        return already_msgs.get(lang, already_msgs["am"])

    record["last_checkin"] = today
    record["points"] = int(record.get("points", 0)) + DAILY_BONUS_BIRR
    save_community_data(data)
    new_balance = calc_birr(record["referrals"], record.get("points", 0))

    success_msgs = {
        "am": (
            f"🎉 እንኳን ደስ አለህ {name}!\n"
            f"🎁 የዛሬው +{DAILY_BONUS_BIRR} ብር ዕለታዊ ቦነስ በስኬት ታክሎልሃል።\n"
            f"💵 ጠቅላላ ቀሪ ሂሳብህ፦ {new_balance:,} ብር"
        ),
        "en": (
            f"🎉 Congratulations {name}!\n"
            f"🎁 Today's +{DAILY_BONUS_BIRR} ETB daily check-in bonus has been added to your account.\n"
            f"💵 New Balance: {new_balance:,} ETB"
        ),
        "om": (
            f"🎉 Baga gammadde {name}!\n"
            f"🎁 Badhaasni guyyaa har'aa +{DAILY_BONUS_BIRR} ETB milkaa'inaan siif dabalameera.\n"
            f"💵 Baalaansii Haaraa: {new_balance:,} ETB"
        ),
        "ar": (
            f"🎉 تهانينا {name}!\n"
            f"🎁 تمت إضافة المكافأة اليومية (+{DAILY_BONUS_BIRR} بر) إلى حسابك.\n"
            f"💵 رصيدك الجديد: {new_balance:,} بر"
        ),
        "fr": (
            f"🎉 Félicitations {name} !\n"
            f"🎁 Votre bonus quotidien de +{DAILY_BONUS_BIRR} ETB a été ajouté.\n"
            f"💵 Nouveau solde : {new_balance:,} ETB"
        ),
        "es": (
            f"🎉 ¡Felicidades {name}!\n"
            f"🎁 Se ha añadido el bono diario de +{DAILY_BONUS_BIRR} ETB.\n"
            f"💵 Nuevo saldo: {new_balance:,} ETB"
        ),
    }
    return success_msgs.get(lang, success_msgs["am"])

def build_leaderboard_text(lang="am"):
    data = load_community_data()
    users = list(data.get("users", {}).values())
    empty_msgs = {
        "am": "🏆 እስካሁን የተመዘገበ ግብዣ የለም። ሰዎችን በመጋበዝ ወይም ዕለታዊ ቦነስ በመውሰድ መጀመሪያ ሁን!",
        "en": "🏆 No invites recorded yet. Be the first to invite friends or claim your daily bonus!",
        "om": "🏆 Hanga ammaatti badhaasni galmaa'e hin jiru. Hiriyoota affeeruun jalqabaa ta'i!",
        "ar": "🏆 لا توجد دعوات مسجلة بعد. كن أول من يدعو الأصدقاء!",
        "fr": "🏆 Aucune invitation enregistrée pour le moment. Soyez le premier !",
        "es": "🏆 Aún no hay invitaciones registradas. ¡Sé el primero!",
    }
    if not users:
        return empty_msgs.get(lang, empty_msgs["am"])

    users.sort(key=lambda u: calc_birr(u.get("referrals", 0), u.get("points", 0)), reverse=True)
    top_users = users[:5]
    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣"]

    headers = {
        "am": (f"🏆 {BRAND_NAME_AM} — ከፍተኛ ተሳታፊዎች\n", "ግብዣ", "ብር", f"\n🔥 ጓደኞችህን በመጋበዝ ({TARGET_INVITES} ሰው = {TARGET_REWARD_BIRR:,} ብር) ዝርዝሩ ውስጥ ግባ!"),
        "en": (f"🏆 {BRAND_NAME_EN} — Top Earners\n", "invites", "ETB", f"\n🔥 Invite friends ({TARGET_INVITES} invites = {TARGET_REWARD_BIRR:,} ETB) to climb the leaderboard!"),
        "om": (f"🏆 {BRAND_NAME_EN} — Badhaafamtoota Olaanoo\n", "affeerraa", "ETB", f"\n🔥 Hiriyoota affeeruun (namoota {TARGET_INVITES} = {TARGET_REWARD_BIRR:,} ETB) tarree kana keessa galaa!"),
        "ar": (f"🏆 {BRAND_NAME_EN} — قائمة المتصدرين\n", "دعوات", "بر", f"\n🔥 ادعُ أصدقاءك ({TARGET_INVITES} دعوة = {TARGET_REWARD_BIRR:,} بر) لتتصدر القائمة!"),
        "fr": (f"🏆 {BRAND_NAME_EN} — Meilleurs Gagnants\n", "invités", "ETB", f"\n🔥 Invitez des amis ({TARGET_INVITES} invités = {TARGET_REWARD_BIRR:,} ETB) !"),
        "es": (f"🏆 {BRAND_NAME_EN} — Mejores Ganadores\n", "invitados", "ETB", f"\n🔥 ¡Invita amigos ({TARGET_INVITES} invitados = {TARGET_REWARD_BIRR:,} ETB)!"),
    }
    title, ref_word, curr, footer = headers.get(lang, headers["am"])
    lines = [title]
    for idx, u in enumerate(top_users):
        refs = int(u.get("referrals", 0))
        user_birr = calc_birr(refs, u.get("points", 0))
        lines.append(
            f"{medals[idx]} {u['name']} — 💵 {user_birr:,} {curr} (👥 {refs}/{TARGET_INVITES} {ref_word})"
        )
    lines.append(footer)
    return "\n".join(lines)

async def invite_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.message:
        return
    try:
        text = await build_invite_text(update.effective_user, context)
        await update.message.reply_text(text, disable_web_page_preview=True)
    except Exception as exc:
        print("Invite command error:", exc)
        await update.message.reply_text(f"⚠️ Error: {exc}")

async def checkin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.message:
        return
    text = perform_checkin(update.effective_user)
    await update.message.reply_text(text)

async def top_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return
    lang = get_user_lang_code(update.effective_user.id, fallback="am") if update.effective_user else "am"
    text = build_leaderboard_text(lang=lang)
    await update.message.reply_text(text)

async def community_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.message:
        return
    action = query.data
    lang = get_user_lang_code(query.from_user.id, fallback="am")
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
            text = build_leaderboard_text(lang=lang)
            await context.bot.send_message(chat_id=query.message.chat.id, text=text)
    except Exception as exc:
        print("Community callback error:", exc)

# ========================= GEMINI TEXT =========================
async def ask_gemini(question, saved_lang_name=None, lang_source="auto"):
    if not GEMINI_CLIENT:
        return f"⚠️ AI Management is temporarily offline. Please contact {CONTACT_USERNAME}."

    if lang_source == "explicit" and saved_lang_name:
        lang_rule = (
            f"- The user explicitly selected {saved_lang_name} as their preferred language. "
            f"However, if their current message is clearly written in another specific language, "
            f"reply in the EXACT language of their message; otherwise reply strictly in {saved_lang_name}."
        )
    else:
        fallback_note = f" If the message is too short/ambiguous, reply in {saved_lang_name}." if saved_lang_name else ""
        lang_rule = (
            "- Always detect the exact language of the user's message (e.g., Amharic, Afaan Oromo, English, Tigrinya, Arabic) "
            f"and reply 100% in that SAME language.{fallback_note}"
        )

    instruction = f"""
You are an official AI Manager for the {BRAND_NAME_EN} ({BRAND_NAME_AM}), a support and rewards community program in Ethiopia.
- If anyone asks who you are, state that you are the official assistant for the {BRAND_NAME_EN}.
- Explain clearly: the referral goal is {TARGET_INVITES} invited friends for {TARGET_REWARD_BIRR:,} ETB ({BIRR_PER_INVITE} ETB per invite), plus a daily bonus of {DAILY_BONUS_BIRR} ETB.
- Members should contact {CONTACT_USERNAME} for payout questions once they reach {TARGET_INVITES} verified invites.
- Official Group: {GROUP_LINK}
- Official Channel: {CHANNEL_LINK}
- Help users with inviting friends, claiming daily bonuses, Tello guidance, registration, and general motivation.
{lang_rule}
- Use a warm, trustworthy, professional, and inspiring tone.
- Keep answers clear and reasonably concise. Never ask for passwords or verification codes. Never invent fake winner names or fake payouts. For further support, direct them to {CONTACT_USERNAME}.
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
        return result.text.strip() if result.text else "Sorry, I couldn't generate a response right now."
    except Exception as exc:
        print("Gemini text error:", exc)
        return "⚠️ ጊዜያዊ የኮኔክሽን ችግር አጋጥሟል። እባክዎ ትንሽ ቆይተው ይሞክሩ።"

def get_work_answer(user_text):
    if not has_geez_script(user_text):
        return None

    text = user_text.lower().strip()
    if any(w in text for w in ("ገቢ", "ገንዘብ", "ብር", "ክፍያ", "ሽልማት", "እርዳታ", "10000", "10,000", "100", "መቶ")):
        return (
            f"🏛 ስለ {BRAND_NAME_AM} እርዳታ እና ሽልማት፦\n\n"
            f"👥 ግቡ {TARGET_INVITES} ሰዎችን ወደ ግሩፓችን መጋበዝ ነው ({TARGET_REWARD_BIRR:,} ብር — በ1 ሰው {BIRR_PER_INVITE} ብር)።\n"
            f"🎁 በተጨማሪም በየቀኑ {DAILY_BONUS_BIRR} ብር ዕለታዊ ቦነስ አለ።\n"
            f"💬 {TARGET_INVITES} ሰው ሲሞላ ወይም ተጨማሪ መረጃ ሲያስፈልግ {CONTACT_USERNAME} ያግኙ።"
        )
    if any(w in text for w in ("አውርድ", "መመዝገብ", "ምዝገባ", "ሊንክ")):
        return (
            "📲 Tello ለመመዝገብ፦\n"
            "1️⃣ ከታች ያለውን Invitation Link ክፈት።\n"
            "2️⃣ የሚታየውን መመሪያ ተከትለህ አፑን አውርድ።\n"
            "3️⃣ Invitation ID 2115950 መጠቀምህን አረጋግጥ።\n"
            f"4️⃣ ከተመዘገብክ በኋላ {CONTACT_USERNAME} አግኝ።"
        )
    if any(w in text for w in ("አግኝ", "ማነጋገር", "አድሚን")):
        return f"💬 የ{BRAND_NAME_AM} ማኔጅመንትን ለማግኘት፦ {CONTACT_USERNAME}"
    if any(w in text for w in ("እንዴት", "ጀምር", "መጀመር", "መስራት")):
        return (
            f"🚀 {TARGET_REWARD_BIRR:,} ብር ግብ ላይ ለመድረስ አጀማመር፦\n"
            "1️⃣ ከታች «የእኔ መጋበዣ ሊንክ» የሚለውን ቁልፍ ተጫን (ወይም /invite በል)።\n"
            "2️⃣ ሊንክህን ኮፒ አድርገህ ለጓደኞችህ ላክ።\n"
            f"3️⃣ {TARGET_INVITES} ሰው ሲሞላህ {CONTACT_USERNAME} አግኝ!"
        )
    return None

def looks_like_question(text, update, bot_username):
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
        "akkam", "akkamitti", "maali", "maal", "maaliif", "yoom", "eessa", "meeqa",
        "how", "what", "why", "when", "where", "who", "can i", "is it", "does it",
        "tell me", "explain", "help", "withdraw", "invite", "reward", "payout",
        "tello", "ቴሎ", "ብር", "ሽልማት", "ክፍያ", "ሊንክ", "እርዳታ", "ጆን", "ዳንኤል", "john", "daniel"
    )
    return any(w in lowered for w in question_words)

async def answer_work_questions(update, context):
    if not update.message or not update.message.text:
        return
    question = update.message.text.strip()
    if update.effective_chat and update.effective_chat.type in ("group", "supergroup"):
        if not looks_like_question(question, update, context.bot.username):
            return

    user_id = update.effective_user.id if update.effective_user else None
    saved_code, saved_lang_name, lang_source = get_user_lang_info(user_id) if user_id else (None, None, None)

    if lang_source == "explicit" and saved_code:
        btn_lang = saved_code
    elif has_geez_script(question):
        btn_lang = "am"
    else:
        btn_lang = saved_code or "am"

    answer = get_work_answer(question)
    if answer is None:
        try:
            await context.bot.send_chat_action(update.effective_chat.id, "typing")
        except Exception:
            pass
        answer = await ask_gemini(question, saved_lang_name=saved_lang_name, lang_source=lang_source)

    await update.message.reply_text(answer, reply_markup=work_keyboard(lang=btn_lang))

# ========================= TTS / VOICE INPUT =========================
def detect_edge_voice(text, selected_voice):
    if has_geez_script(text):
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
    raw = None
    mime_type = ""
    source_is_edge = False

    for idx, client in enumerate(TTS_CLIENTS):
        try:
            response = await gemini_request(lambda c=client: c.aio.models.generate_content(
                model=AUDIO_MODEL,
                contents=text,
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

        if not raw:
            print("🔄 ወደ edge-tts እየቀየረ ነው...")
            edge_voice = detect_edge_voice(text, selected_voice)
            src = os.path.join(tmp, "input_audio.mp3")
            communicate = edge_tts.Communicate(text, voice=edge_voice)
            await communicate.save(src)
            source_is_edge = True
        else:
            Path(src).write_bytes(raw)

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
    if not GEMINI_CLIENT:
        return idea
    instruction = f"""
You are a silent, professional announcement writer for {BRAND_NAME_EN} ({BRAND_NAME_AM}).
STRICT RULES:
1. Follow the requested output language 100% strictly. Do NOT mix languages.
2. NEVER include any conversational intro, acknowledgment, explanation, or outro (NO "Sure!", "Here is the message:", "ይህንን መልእክት አዘጋጅቼልሃለሁ", "እሺ እንዳልከኝ አዘጋጃለሁ", "ይኸውልህ").
3. Output ONLY the final, exact, ready-to-send announcement text itself and NOTHING else.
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
Create one fresh, engaging Amharic {BRAND_NAME_AM} Telegram advertisement about
direct community support, inviting {TARGET_INVITES} friends for the {TARGET_REWARD_BIRR:,} ETB goal,
and community participation. Include {GROUP_LINK}, {CHANNEL_LINK}, and {CONTACT_USERNAME}. Return only the advertisement.
"""
    try:
        today = datetime.now(ETHIOPIA_TZ).strftime("%Y-%m-%d")
        result = await gemini_request(lambda: GEMINI_CLIENT.aio.models.generate_content(
            model=GEMINI_MODEL,
            contents=f"Write today's fresh {BRAND_NAME_EN} advertisement. Date: {today}",
            config=types.GenerateContentConfig(
                system_instruction=instruction, temperature=0.85, max_output_tokens=700
            )
        ))
        ad = result.text.strip() if result.text else None
        if ad:
            if GROUP_LINK not in ad:
                ad += f"\n\n👥 ግሩፓችን: {GROUP_LINK}"
            if CHANNEL_LINK not in ad:
                ad += f"\n📢 ቻናላችን: {CHANNEL_LINK}"
            if CONTACT_USERNAME not in ad:
                ad += f"\n📩 ማኔጅመንት: {CONTACT_USERNAME}"
        return ad
    except Exception as exc:
        print("Daily ad creation error:", exc)
        return None

async def daily_ad_job(context):
    try:
        ad = await create_daily_ad()
        if not ad:
            await context.bot.send_message(OWNER_ID, "⚠️ የዛሬን ማስታወቂያ ማዘጋጀት አልተቻለም።")
            return
        await context.bot.send_message(
            OWNER_ID,
            f"🌅 {BRAND_NAME_AM} — DAILY ADVERTISEMENT\n⏰ 04:10 የኢትዮጵያ ሰዓት\n\n"
            + ad + "\n\n📌 አንብበህ ወደፈለግከው ግሩፕ ማጋራት ትችላለህ።",
            disable_web_page_preview=True,
        )
    except Exception as exc:
        print("Daily ad job error:", exc)

async def post_init(application):
    if application.job_queue is None:
        raise RuntimeError("JobQueue missing. Install python-telegram-bot[job-queue]==21.10")
    application.job_queue.run_daily(
        daily_ad_job, time=time(hour=4, minute=10, tzinfo=ETHIOPIA_TZ),
        name="daily_ad"
    )
    application.job_queue.run_repeating(
        real_progress_job,
        interval=PROGRESS_INTERVAL_HOURS * 3600,
        first=300,
        name="real_progress_updates"
    )
    print(f"Scheduled daily ad and real progress updates (every {PROGRESS_INTERVAL_HOURS} hours).")

# ========================= OWNER DRAFT WORKFLOW =========================
def is_announcement_trigger(text):
    lowered = text.lower()
    return any(w in lowered for w in (
        "ለgroup", "ለግሩፕ", "ለግሩፑ", "ለአባላት", "ለሜምበሮች",
        "መልእክት አዘጋጅ", "መልዕክት አዘጋጅ", "ማስታወቂያ አዘጋጅ", "ማስታወቂያ",
        "መልእክት አስተላልፍ", "መልዕክት አስተላልፍ", "መልእክት አስተላለፍ", "መልዕክት አስተላለፍ",
        "አስተላልፍ", "አስተላለፍ", "መልእክት ላክ", "መልዕክት ላክ", "ላክላቸው",
        "ፖስት አድርግ", "ፖስት", "ጻፍልኝ", "ንገራቸው", "ለጥፍ", "አዘጋጅልኝ",
        "prepare group", "group message", "create announcement", "announcement", "post"
    ))

def is_voice_request(text):
    lowered = text.lower()
    return any(w in lowered for w in ("በድምፅ", "በድምጽ", "በቮይስ", "ድምፅ", "voice"))

def is_pin_trigger(text):
    lowered = text.lower().strip()
    return any(w in lowered for w in (
        "ፒን", "ስቀለው", "ላይ ስቀል", "pin it", "pin message", "pin"
    ))

async def pin_last_group_message(update, context):
    msg_id = context.bot_data.get("last_group_msg_id")
    if not GROUP_ID or not msg_id:
        await update.message.reply_text("⚠️ ፒን የሚደረግ የተላከ መልእክት አልተገኘም።")
        return
    try:
        await context.bot.pin_chat_message(chat_id=GROUP_ID, message_id=msg_id)
        await update.message.reply_text("📌 መልእክቱ ግሩፑ ላይ ፒን (Pin) ተደርጓል!")
    except Exception as exc:
        print("Pin message error:", exc)
        await update.message.reply_text("⚠️ ፒን ማድረግ አልተቻለም። ቦቱ ግሩፑ ውስጥ Pin Messages ፈቃድ ያለው Admin መሆኑን አረጋግጥ።")

async def post_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or update.effective_user.id != OWNER_ID:
        return
    context.user_data["draft_state"] = "waiting_idea"
    await update.message.reply_text(
        "እሺ፣ ምንድን ነው መልዕክቱ?\n"
        "በጽሑፍ ወይም በድምፅ ላክልኝ፤ Approve ስትል ወደ ግሩፑ እልከዋለሁ።"
    )

async def voice_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or update.effective_user.id != OWNER_ID:
        return
    text = " ".join(context.args).strip()
    if text:
        draft = await create_group_draft(text)
        await show_voice_draft(update, context, draft)
        return
    context.user_data["draft_state"] = "waiting_voice_text"
    await update.message.reply_text("🎙️ በድምፅ እንዲነበብ የምትፈልገውን መልዕክት ላክልኝ።")

async def show_text_draft(update, context, draft):
    context.user_data["draft_text"] = draft
    context.user_data["draft_type"] = "text"
    context.user_data["draft_state"] = "preview"
    context.user_data.pop("draft_voice", None)
    await update.message.reply_text(
        draft,
        reply_markup=draft_keyboard(),
        disable_web_page_preview=True,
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
        await update.message.reply_text(draft, disable_web_page_preview=True)
        stream = io.BytesIO(audio)
        stream.name = "foundation_voice.ogg"
        await update.message.reply_voice(
            voice=stream,
            reply_markup=draft_keyboard(),
        )
    except Exception as exc:
        print("Voice draft error:", exc)
        await show_text_draft(update, context, draft)

async def owner_text_message(update, context):
    if not update.message or not update.message.text or update.effective_user.id != OWNER_ID:
        return
    text = update.message.text.strip()
    state = context.user_data.get("draft_state")
    if state == "waiting_voice_text":
        draft = await create_group_draft(text)
        await show_voice_draft(update, context, draft)
        return
    if state in ("waiting_idea", "waiting_edit"):
        previous = context.user_data.get("draft_text") if state == "waiting_edit" else None
        previous_type = context.user_data.get("draft_type")
        draft = await create_group_draft(text, previous)
        if (state == "waiting_edit" and previous_type == "voice") or is_voice_request(text):
            await show_voice_draft(update, context, draft)
        else:
            await show_text_draft(update, context, draft)
        return

    # መጀመሪያ «መልእክት/ማስታወቂያ» የሚል ካለው ፈትሽ (ፒን የሚል ቢኖረውም)
    if is_announcement_trigger(text):
        if len(text.split()) >= 4:
            draft = await create_group_draft(text)
            if is_voice_request(text):
                await show_voice_draft(update, context, draft)
            else:
                await show_text_draft(update, context, draft)
        else:
            context.user_data["draft_state"] = "waiting_idea"
            await update.message.reply_text("እሺ፣ ምንድን ነው መልዕክቱ? በጽሑፍ ወይም በድምፅ ላክልኝ።")
        return

    # ፒን ብቻውን ከተባለ
    if is_pin_trigger(text):
        await pin_last_group_message(update, context)
        return

    await answer_work_questions(update, context)

async def owner_voice_announcement(update, context, transcript):
    state = context.user_data.get("draft_state")
    previous = context.user_data.get("draft_text") if state == "waiting_edit" else None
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
    if action in ("draft_approve", "draft_approve_pin"):
        should_pin = (action == "draft_approve_pin")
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
                stream.name = "foundation_voice.ogg"
                sent = await context.bot.send_voice(chat_id=GROUP_ID, voice=stream, caption=f"🏛 {BRAND_NAME_AM}")
            else:
                sent = await context.bot.send_message(
                    chat_id=GROUP_ID, text=draft, disable_web_page_preview=True
                )
            context.bot_data["last_group_msg_id"] = sent.message_id

            pin_note = ""
            if should_pin:
                try:
                    await context.bot.pin_chat_message(chat_id=GROUP_ID, message_id=sent.message_id)
                    pin_note = " እና ፒን (Pin) ተደርጓል! 📌"
                except Exception as exc:
                    print("Auto-pin error:", exc)
                    pin_note = "\n⚠️ (ግን ፒን ማድረግ አልተቻለም—ቦቱ Pin ፈቃድ እንዳለው አረጋግጥ)"

            for key in ("draft_text", "draft_voice", "draft_type", "draft_state"):
                context.user_data.pop(key, None)
            await query.answer("ተልኳል!")
            await query.edit_message_reply_markup(reply_markup=None)
            await query.message.reply_text(f"✅ መልዕክቱ ወደ {BRAND_NAME_AM} ግሩፕ ተልኳል{pin_note}")
        except Exception as exc:
            print("Broadcast send error:", exc)
            await query.answer("መላክ አልተቻለም።", show_alert=True)

# ========================= WELCOME / PERSONALIZED GENDER & LANGUAGE DETECTION =========================
async def detect_gender_and_lang(user):
    first_name = (user.first_name or "").strip()
    last_name = (user.last_name or "").strip()
    tg_lang = (user.language_code or "").strip().lower()

    if has_geez_script(first_name) or has_geez_script(last_name) or tg_lang in ("am", "ti", "om"):
        default_lang = "am"
    else:
        default_lang = "en"

    cache_key = (first_name.lower(), last_name.lower(), tg_lang)
    if cache_key in USER_PROFILE_CACHE:
        return USER_PROFILE_CACHE[cache_key]

    if not GEMINI_CLIENT or not first_name:
        return ("neutral", default_lang)

    try:
        result = await gemini_request(lambda: GEMINI_CLIENT.aio.models.generate_content(
            model=GEMINI_MODEL,
            contents=(
                f"Analyze this Telegram user: first_name='{first_name}', last_name='{last_name}', telegram_language_code='{tg_lang}'.\n"
                "1) Gender from the first name: reply 'male', 'female', or 'neutral'.\n"
                "2) Origin: reply 'am' if likely Ethiopian or Eritrean, else 'en'.\n"
                "Reply with ONLY two comma-separated words, e.g.: male, am"
            ),
            config=types.GenerateContentConfig(temperature=0.0, max_output_tokens=15),
        ))
        ans = (result.text or "").strip().lower()
        parts = [p.strip() for p in ans.split(",")]
        gender = "female" if (parts and "female" in parts[0]) else ("male" if (parts and "male" in parts[0]) else "neutral")
        lang = "am" if (len(parts) > 1 and parts[1] == "am") else ("en" if (len(parts) > 1 and parts[1] == "en") else default_lang)
        USER_PROFILE_CACHE[cache_key] = (gender, lang)
        return (gender, lang)
    except Exception:
        return ("neutral", default_lang)

def build_welcome_voice_text(name, gender, lang="am"):
    if lang != "am":
        return (
            f"Hello {name}! Welcome to the {BRAND_NAME_EN}. "
            f"Invite {TARGET_INVITES} friends to qualify for {TARGET_REWARD_BIRR} birr in direct support. "
            "Please join our official channel now and tap the I've Joined button."
        )
    if gender == "male":
        return (
            f"ሰላም {name}! ወደ {BRAND_NAME_AM} የእርዳታና ሽልማት ማህበረሰብ እንኳን በደህና መጣህ! "
            f"{TARGET_INVITES} ጓደኞችህን በመጋበዝ የ{TARGET_REWARD_BIRR} ብር ድጋፍ ተጠቃሚ መሆን ትችላለህ። "
            "ከመጀመርህ በፊት አሁኑኑ ቻናላችንን ተቀላቀልና I've Joined የሚለውን ቁልፍ ተጫን።"
        )
    if gender == "female":
        return (
            f"ሰላም {name}! ወደ {BRAND_NAME_AM} የእርዳታና ሽልማት ማህበረሰብ እንኳን በደህና መጣሽ! "
            f"{TARGET_INVITES} ጓደኞችሽን በመጋበዝ የ{TARGET_REWARD_BIRR} ብር ድጋፍ ተጠቃሚ መሆን ትችያለሽ። "
            "ከመጀመርሽ በፊት አሁኑኑ ቻናላችንን ተቀላቀዪና I've Joined የሚለውን ቁልፍ ተጫኚ።"
        )
    return (
        f"ሰላም {name}! ወደ {BRAND_NAME_AM} የእርዳታና ሽልማት ማህበረሰብ እንኳን በደህና መጡ! "
        f"{TARGET_INVITES} ጓደኞችዎን በመጋበዝ የ{TARGET_REWARD_BIRR} ብር ድጋፍ ተጠቃሚ መሆን ይችላሉ። "
        "ከመጀመርዎ በፊት አሁኑኑ ቻናላችንን ይቀላቀሉና I've Joined የሚለውን ቁልፍ ይጫኑ።"
    )

async def get_welcome_voice(name, gender="neutral", lang="am"):
    if gender not in WELCOME_VOICE_NAMES:
        gender = "neutral"
    try:
        voice_text = build_welcome_voice_text(name, gender, lang=lang)
        return await generate_voice_audio(
            voice_text,
            voice_name=WELCOME_VOICE_NAMES[gender],
            style_instruction=DEFAULT_TTS_STYLE,
        )
    except Exception as exc:
        print("Welcome TTS error:", exc)
        return None

def build_welcome_text(name, gender, lang="am"):
    if lang != "am":
        return (
            f"👋 Hello {name}! Welcome to {BRAND_NAME_EN}!\n"
            f"🏛 {BRAND_NAME_EN.upper()} | ETHIOPIA\n\n"
            f"🎁 Invite {TARGET_INVITES} friends to our group to qualify for {TARGET_REWARD_BIRR:,} ETB in direct financial support!\n\n"
            "1️⃣ Tap JOIN OFFICIAL CHANNEL.\n"
            "2️⃣ Join the Channel.\n"
            "3️⃣ Tap ✅ I've Joined."
        )
    if gender == "male":
        return (
            f"👋 ሰላም {name}! እንኳን ወደ {BRAND_NAME_AM} በደህና መጣህ!\n"
            f"🏛 {BRAND_NAME_AM} | ኢትዮጵያ\n\n"
            f"🎁 {TARGET_INVITES} ጓደኞችህን ወደ ግሩፓችን በመጋበዝ የ{TARGET_REWARD_BIRR:,} ብር ቀጥተኛ የገንዘብ ድጋፍ ተጠቃሚ ሁን!\n\n"
            "1️⃣ JOIN OFFICIAL CHANNEL ተጫን።\n"
            "2️⃣ Channel ተቀላቀል።\n"
            "3️⃣ ✅ I've Joined ተጫን።"
        )
    if gender == "female":
        return (
            f"👋 ሰላም {name}! እንኳን ወደ {BRAND_NAME_AM} በደህና መጣሽ!\n"
            f"🏛 {BRAND_NAME_AM} | ኢትዮጵያ\n\n"
            f"🎁 {TARGET_INVITES} ጓደኞችሽን ወደ ግሩፓችን በመጋበዝ የ{TARGET_REWARD_BIRR:,} ብር ቀጥተኛ የገንዘብ ድጋፍ ተጠቃሚ ሁኚ!\n\n"
            "1️⃣ JOIN OFFICIAL CHANNEL ተጫኚ።\n"
            "2️⃣ Channel ተቀላቀዪ።\n"
            "3️⃣ ✅ I've Joined ተጫኚ።"
        )
    return (
        f"👋 ሰላም {name}! እንኳን ወደ {BRAND_NAME_AM} በደህና መጡ!\n"
        f"🏛 {BRAND_NAME_AM} | ኢትዮጵያ\n\n"
        f"🎁 {TARGET_INVITES} ጓደኞችዎን ወደ ግሩፓችን በመጋበዝ የ{TARGET_REWARD_BIRR:,} ብር ቀጥተኛ የገንዘብ ድጋፍ ተጠቃሚ ይሁኑ!\n\n"
        "1️⃣ JOIN OFFICIAL CHANNEL ይጫኑ።\n"
        "2️⃣ Channel ይቀላቀሉ።\n"
        "3️⃣ ✅ I've Joined ይጫኑ።"
    )

async def welcome(update, context):
    if not update.message:
        return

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
        gender, detected_lang = await detect_gender_and_lang(user)

        data = load_community_data()
        record = ensure_user_record(data, user)
        if not record.get("lang"):
            record["lang"] = detected_lang
            record["lang_source"] = "auto"
        save_community_data(data)

        text = build_welcome_text(name, gender, lang=detected_lang)
        private_btn_label = "💬 በPrivate ቻት አውራኝ" if detected_lang == "am" else "💬 Enter Private Chat"
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📢 JOIN OFFICIAL CHANNEL", url=CHANNEL_LINK)],
            [InlineKeyboardButton("✅ I've Joined", callback_data=f"verify:{user.id}")],
            [InlineKeyboardButton(private_btn_label, url=f"{BOT_LINK}?start=welcome")],
            *language_buttons(user.id),
        ])

        try:
            audio = await get_welcome_voice(name, gender, lang=detected_lang)
            if audio:
                stream = io.BytesIO(audio)
                stream.name = f"welcome_voice_{detected_lang}_{gender}.ogg"
                await update.message.reply_voice(voice=stream, caption=f"🎙️ {BRAND_NAME_EN.upper()}")
        except Exception as exc:
            print("Welcome voice send error:", exc)

        try:
            await update.message.reply_text(
                text, reply_markup=keyboard, disable_web_page_preview=True
            )
        except Exception as exc:
            print("Welcome message error:", exc)

# ========================= CHANNEL VERIFICATION =========================
async def verify_member(update, context):
    query = update.callback_query
    if not query or not query.message:
        return
    try:
        target_id = int(query.data.split(":")[1])
    except (ValueError, IndexError):
        await query.answer("Invalid verification.", show_alert=True)
        return

    lang = get_user_lang_code(target_id, fallback="am")
    if query.from_user.id != target_id:
        await query.answer("ይህ ማረጋገጫ ለሌላ አባል ነው።" if lang == "am" else "For another member.", show_alert=True)
        return
    try:
        member = await context.bot.get_chat_member(CHANNEL, target_id)
        joined = member.status in ("member", "administrator", "creator") or (
            member.status == "restricted" and getattr(member, "is_member", False)
        )
        if not joined:
            await query.answer("❌ እባክዎ ቻናሉን መጀመሪያ ይቀላቀሉ!" if lang == "am" else "❌ Please join the channel first!", show_alert=True)
            return

        await context.bot.restrict_chat_member(
            chat_id=query.message.chat.id, user_id=target_id, permissions=permissions(True)
        )
        await query.answer("✅ ተረጋግጧል!" if lang == "am" else "✅ Verified!")
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text(
            f"🎉 እንኳን ደስ አለህ! አባልነትህ ተረጋግጧል።\n"
            f"🎁 የግል መጋበዣ ሊንክህን ለመውሰድና የ{TARGET_INVITES} ሰው ({TARGET_REWARD_BIRR:,} ብር) ግብ ለመጀመር @{BOT_USERNAME} ን ንካና /invite በል።"
            if lang == "am"
            else f"🎉 Verified! Message @{BOT_USERNAME} with /invite to get your link and work toward {TARGET_INVITES} invites ({TARGET_REWARD_BIRR:,} ETB)."
        )
    except Exception as exc:
        print("Membership verification error:", exc)
        await query.answer("⚠️ ማረጋገጥ አልተሳካም። እንደገና ይሞክሩ።", show_alert=True)

# ========================= VOICE HANDLER =========================
async def handle_voice(update, context):
    if not update.message or not update.message.voice or not GEMINI_CLIENT:
        return
    try:
        await context.bot.send_chat_action(update.effective_chat.id, "typing")
        tg_file = await update.message.voice.get_file()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "incoming.ogg")
            await tg_file.download_to_drive(path)
            transcript = await transcribe_voice(path)
        if not transcript:
            return
        if update.effective_user.id == OWNER_ID and update.effective_chat.type == "private":
            state = context.user_data.get("draft_state")
            if state in ("waiting_idea", "waiting_edit", "waiting_voice_text"):
                await owner_voice_announcement(update, context, transcript)
                return
            if is_announcement_trigger(transcript):
                if len(transcript.split()) >= 4:
                    await owner_voice_announcement(update, context, transcript)
                else:
                    context.user_data["draft_state"] = "waiting_idea"
                    await update.message.reply_text("እሺ፣ ምንድን ነው መልዕክቱ? በጽሑፍ ወይም በድምፅ ላክልኝ።")
                return
            if is_pin_trigger(transcript):
                await pin_last_group_message(update, context)
                return

        saved_code, saved_lang_name, lang_source = get_user_lang_info(update.effective_user.id)
        btn_lang = saved_code or ("am" if has_geez_script(transcript) else "en")
        answer = get_work_answer(transcript) or await ask_gemini(transcript, saved_lang_name, lang_source)
        await update.message.reply_text(answer, reply_markup=work_keyboard(lang=btn_lang))
    except Exception as exc:
        print("Voice processing error:", exc)

# ========================= START / ERRORS / MAIN =========================
async def start(update, context):
    user = update.effective_user
    lang_code = "am"
    if user:
        data = load_community_data()
        is_new = str(user.id) not in data["users"]
        record = ensure_user_record(data, user)

        if not record.get("lang"):
            _, detected_lang = await detect_gender_and_lang(user)
            record["lang"] = detected_lang
            record["lang_source"] = "auto"
        lang_code = record.get("lang") or "am"

        if is_new and context.args and context.args[0].startswith("ref_"):
            referrer_id = context.args[0][4:]
            if referrer_id.isdigit() and referrer_id != str(user.id) and referrer_id in data["users"]:
                record["referred_by"] = referrer_id
                data["users"][referrer_id]["referrals"] = int(data["users"][referrer_id].get("referrals", 0)) + 1
                ref_refs = int(data["users"][referrer_id]["referrals"])
                ref_rem = max(0, TARGET_INVITES - ref_refs)
                ref_name = data["users"][referrer_id]["name"]

                ref_status = (
                    f"✅ የ{TARGET_INVITES} ሰው ግብህን ሞልተሃል!"
                    if ref_rem == 0
                    else f"የቀረህ፦ {ref_rem} ሰው"
                )
                ref_msg = (
                    f"🎉 አዲስ አባል ({record['name']}) በአንተ መጋበዣ ሊንክ ተቀላቅሏል!\n"
                    f"👥 ጠቅላላ ያስገባኸው፦ {ref_refs} / {TARGET_INVITES} ሰው ({ref_status})"
                )
                try:
                    await context.bot.send_message(chat_id=int(referrer_id), text=ref_msg)
                except Exception:
                    pass

                group_status = (
                    f"✅ ግቡ ({TARGET_INVITES} ሰው) ተሞልቷል!"
                    if ref_rem == 0
                    else f"ግቡ ላይ ለመድረስ {ref_rem} ሰው ይቀራል።"
                )
                group_msg = (
                    f"📊 አዲስ ግብዣ ተመዝግቧል!\n"
                    f"👤 {ref_name} — {ref_refs} / {TARGET_INVITES} ሰው ጋብዘዋል።\n"
                    f"⏳ {group_status}"
                )
                try:
                    if GROUP_ID:
                        await context.bot.send_message(
                            chat_id=GROUP_ID,
                            text=group_msg,
                            disable_web_page_preview=True,
                        )
                except Exception as exc:
                    print("Group progress message error:", exc)
        save_community_data(data)

    is_owner = bool(user and user.id == OWNER_ID)
    await update.message.reply_text(
        build_start_menu_text(lang=lang_code, is_owner=is_owner),
        reply_markup=work_keyboard(lang=lang_code),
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
    app.add_handler(CallbackQueryHandler(draft_callback, pattern=r"^draft_(approve|approve_pin|edit|cancel)$"))
    app.add_handler(CallbackQueryHandler(community_callback, pattern=r"^comm_(invite|checkin|top)$"))

    app.add_handler(MessageHandler(
        filters.ChatType.PRIVATE & filters.User(user_id=OWNER_ID) & filters.TEXT & ~filters.COMMAND,
        owner_text_message
    ))
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.VOICE, handle_voice))
    app.add_handler(MessageHandler(
        (filters.ChatType.PRIVATE | filters.ChatType.GROUPS) & filters.TEXT & ~filters.COMMAND,
        answer_work_questions
    ))
    app.add_error_handler(error_handler)

    print(f"{BRAND_NAME_EN} Bot is running...")
    app.run_polling()

if __name__ == "__main__":
    main()

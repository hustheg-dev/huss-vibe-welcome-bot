import os
import io
import json
import asyncio
import tempfile
import subprocess
from datetime import datetime, time, timedelta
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

USER_PROFILE_CACHE = {}

ETHIOPIA_TZ = ZoneInfo("Africa/Addis_Ababa")

# የሽልማት ዋጋዎች (USD)
INVITES_PER_DOLLAR = 6  # በ6 ሰው = $1.00 (አንድ ሰው = ~$0.17)

# ከ1 በላይ Gemini API Key በኮማ (,) ለይቶ መቀበል ይችላል
GEMINI_API_KEYS = [k.strip() for k in (GEMINI_API_KEY or "").split(",") if k.strip()]
GEMINI_CLIENTS = [genai.Client(api_key=k) for k in GEMINI_API_KEYS]
GEMINI_CLIENT = GEMINI_CLIENTS[0] if GEMINI_CLIENTS else None
TTS_CLIENTS = [
    genai.Client(api_key=k, http_options={"api_version": "v1beta"})
    for k in GEMINI_API_KEYS
]
TTS_CLIENT = TTS_CLIENTS[0] if TTS_CLIENTS else None

# ========================= COMMON HELPERS =========================
def calc_usd(referrals, checkin_points=0):
    """የግብዣዎችን ብዛት እና ዕለታዊ ነጥቦችን ወደ ዶላር ($) ይቀይራል።"""
    return (referrals / INVITES_PER_DOLLAR) + (checkin_points / 100.0)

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

async def gemini_generate_with_clients(model, contents, config=None):
    """ሁሉንም የተመዘገቡ Gemini API Keyዎች በተራ ይሞክራል።"""
    if not GEMINI_CLIENTS:
        raise RuntimeError("No Gemini API keys configured.")
    last_exc = None
    for idx, client in enumerate(GEMINI_CLIENTS):
        try:
            return await gemini_request(lambda c=client: c.aio.models.generate_content(
                model=model,
                contents=contents,
                config=config,
            ))
        except Exception as exc:
            last_exc = exc
            if len(GEMINI_CLIENTS) > 1:
                print(f"⚠️ Gemini Key #{idx + 1} አልሰራም ({exc})")
    raise last_exc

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

def work_keyboard(lang="en"):
    labels = {
        "am": (
            "📲 Tello አፕን ክፈት / ተመዝገብ",
            "💬 ከማኔጅመንት ጋር ተገናኝ",
            "💵 የእኔ የሽልማት ሊንክ (Invite)",
            "🎁 ዕለታዊ ቦነስ ($0.05)",
            "🏆 ከፍተኛ ተሸላሚዎች (Leaderboard)",
        ),
        "en": (
            "📲 Open / Register on Tello",
            "💬 Contact Management",
            "💵 My Referral Link (Invite)",
            "🎁 Daily Bonus ($0.05)",
            "🏆 Top Earners (Leaderboard)",
        ),
        "om": (
            "📲 Appii Tello Bani / Galmaa'i",
            "💬 Maaneejimantii Quunnami",
            "💵 Liinkii Affeerraa Koo (Invite)",
            "🎁 Badhaasa Guyyaa ($0.05)",
            "🏆 Badhaafamtoota Olaanoo (Leaderboard)",
        ),
        "ar": (
            "📲 افتح / سجّل في تطبيق Tello",
            "💬 تواصل مع الإدارة",
            "💵 رابط الدعوة الخاص بي (Invite)",
            "🎁 المكافأة اليومية ($0.05)",
            "🏆 قائمة المتصدرين (Leaderboard)",
        ),
        "fr": (
            "📲 Ouvrir / S'inscrire sur Tello",
            "💬 Contacter la Direction",
            "💵 Mon Lien de Parrainage (Invite)",
            "🎁 Bonus Quotidien ($0.05)",
            "🏆 Meilleurs Gagnants (Leaderboard)",
        ),
        "es": (
            "📲 Abrir / Registrarse en Tello",
            "💬 Contactar con Administración",
            "💵 Mi Enlace de Invitación (Invite)",
            "🎁 Bono Diario ($0.05)",
            "🏆 Mejores Ganadores (Leaderboard)",
        ),
    }
    b_tello, b_contact, b_invite, b_checkin, b_top = labels.get(lang, labels["en"])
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
            data = json.loads(COMMUNITY_DATA_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("users", {})
                return data
        except Exception as exc:
            print("Community data load error:", exc)
    return {"users": {}}

def save_community_data(data):
    try:
        tmp_file = COMMUNITY_DATA_FILE.with_suffix(".tmp")
        tmp_file.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(tmp_file, COMMUNITY_DATA_FILE)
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
            "lang_source": None,
        }
    else:
        data["users"][uid]["name"] = name
        data["users"][uid].setdefault("points", 0)
        data["users"][uid].setdefault("referrals", 0)
        data["users"][uid].setdefault("referred_by", None)
        data["users"][uid].setdefault("last_checkin", None)
        data["users"][uid].setdefault("lang", None)
        data["users"][uid].setdefault("lang_source", None)
    return data["users"][uid]

def get_user_lang_code(user_id, fallback="en"):
    data = load_community_data()
    code = data.get("users", {}).get(str(user_id), {}).get("lang")
    return code if code in SUPPORTED_LANGUAGES else fallback

def get_user_lang_info(user_id):
    """የተጠቃሚውን የተመዘገበ ቋንቋ እና በራሱ መርጦት እንደሆነ ('explicit' ወይም 'auto') ይመልሳል።"""
    data = load_community_data()
    u = data.get("users", {}).get(str(user_id), {})
    code = u.get("lang")
    source = u.get("lang_source") or "auto"
    if code in SUPPORTED_LANGUAGES:
        return code, SUPPORTED_LANGUAGES[code][1], source
    return None, None, None

def build_start_menu_text(lang="en", is_owner=False):
    if is_owner:
        return (
            "👑 እንኳን ወደ Elon Musk Rewards ማኔጅመንት ቦት በደህና መጣህ!\n\n"
            "ስለ ሽልማቶች፣ ጓደኞችን ስለመጋበዝ፣ Tello፣ ምዝገባ ወይም ሌላ ጥያቄ ጠይቀኝ።\n"
            "🌍 ቋንቋ ለመቀየር /lang በለኝ።\n\n"
            "📝 ለGroup ማስታወቂያ /post በለኝ ወይም «መልእክት አስተላልፍ» ብለህ ጻፍ/ተናገር።\n"
            "🎙️ ጽሑፍን በድምፅ ወደ Group ለመላክ /voice በለኝ።"
        )
    menus = {
        "am": (
            "👑 እንኳን ወደ Elon Musk Rewards ማኔጅመንት ቦት በደህና መጣህ!\n\n"
            "ስለ ሽልማቶች፣ ጓደኞችን ስለመጋበዝ፣ Tello፣ ምዝገባ ወይም ሌላ ጥያቄ ጠይቀኝ።\n"
            "🌍 ቋንቋ ለመቀየር /lang በለኝ።"
        ),
        "en": (
            "👑 Welcome to the Elon Musk Rewards Management Bot!\n\n"
            "Ask me anything about USD rewards, inviting friends, Tello tasks, registration, or payouts.\n"
            "🌍 Use /lang anytime to switch your preferred language."
        ),
        "om": (
            "👑 Baga gara Bootii Maaneejimantii Badhaasa Elon Musk nagaan dhuftan!\n\n"
            "Waa'ee badhaasa USD, hiriyoota affeeruu, hojii Tello, galmee ykn kaffaltii waan barbaaddan na gaafadhaa.\n"
            "🌍 Yeroo barbaaddanitti afaan jijjiiruuf /lang jedhaa."
        ),
        "ar": (
            "👑 مرحباً بك في بوت إدارة مكافآت إيلون ماسك!\n\n"
            "اسألني أي شيء عن مكافآت الدولار، دعوة الأصدقاء، مهام Tello، التسجيل، أو السحب.\n"
            "🌍 استخدم /lang في أي وقت لتغيير لغتك المفضلة."
        ),
        "fr": (
            "👑 Bienvenue sur le Bot de Gestion Elon Musk Rewards !\n\n"
            "Posez-moi toutes vos questions sur les récompenses en USD, le parrainage, les tâches Tello, l'inscription ou les paiements.\n"
            "🌍 Utilisez /lang à tout moment pour changer votre langue."
        ),
        "es": (
            "👑 ¡Bienvenido al Bot de Gestión de Elon Musk Rewards!\n\n"
            "Pregúntame cualquier cosa sobre recompensas en USD, invitar amigos, tareas de Tello, registro o pagos.\n"
            "🌍 Usa /lang en cualquier momento para cambiar tu idioma."
        ),
    }
    return menus.get(lang, menus["en"])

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
    lang = record.get("lang") or "en"
    save_community_data(data)
    bot_username = context.bot.username
    if not bot_username:
        bot_info = await context.bot.get_me()
        bot_username = bot_info.username
    invite_link = f"https://t.me/{bot_username}?start=ref_{user.id}"
    balance = calc_usd(record["referrals"], record.get("points", 0))
    name = record["name"]
    refs = record["referrals"]

    templates = {
        "am": (
            f"💼 Elon Musk Management — የሽልማት ማዕከል\n\n"
            f"🔗 የ{name} የግል መጋበዣ ሊንክ፦\n"
            f"{invite_link}\n\n"
            f"👥 የጋበዝካቸው ሰዎች፦ {refs} አባላት\n"
            f"💵 ጠቅላላ ቀሪ ሂሳብህ፦ ${balance:.2f} USD\n\n"
            f"🔥 የሽልማት መመሪያ፦\n"
            f"ለእያንዳንዱ ለምታመጣው ሰው $0.17 USD ታገኛለህ! (በየ {INVITES_PER_DOLLAR} ሰው $1.00 USD ይጨመራል)።\n"
            "💡 ይህን ሊንክ ለጓደኞችህ በማጋራት ዛሬውኑ ገቢህን አሳድግ!"
        ),
        "en": (
            f"💼 Elon Musk Management — Rewards Hub\n\n"
            f"🔗 {name}'s Personal Referral Link:\n"
            f"{invite_link}\n\n"
            f"👥 Total Invited Members: {refs}\n"
            f"💵 Your Current Balance: ${balance:.2f} USD\n\n"
            f"🔥 Rewards Guide:\n"
            f"Earn ~$0.17 USD for every friend you invite! ($1.00 USD added for every {INVITES_PER_DOLLAR} invites).\n"
            "💡 Share your personal link with friends to grow your USD balance today!"
        ),
        "om": (
            f"💼 Elon Musk Management — Giddugala Badhaasaa\n\n"
            f"🔗 Liinkii Affeerraa Dhuunfaa {name}:\n"
            f"{invite_link}\n\n"
            f"👥 Namoota Affeeraman: {refs}\n"
            f"💵 Baalaansii Waliigalaa Kee: ${balance:.2f} USD\n\n"
            f"🔥 Qajeelfama Badhaasaa:\n"
            f"Nama fiddan tokkoon tokkoon isaaniif ~$0.17 USD argattu! (Namoota {INVITES_PER_DOLLAR} tti $1.00 USD dabalama).\n"
            "💡 Liinkii kana hiriyoota keessaniif qooduun har'uma galii keessan guddisaa!"
        ),
        "ar": (
            f"💼 Elon Musk Management — مركز المكافآت\n\n"
            f"🔗 رابط الدعوة الخاص بـ {name}:\n"
            f"{invite_link}\n\n"
            f"👥 إجمالي المدعوين: {refs}\n"
            f"💵 رصيدك الحالي: ${balance:.2f} USD\n\n"
            f"🔥 دليل المكافآت:\n"
            f"اربح ~$0.17 USD مقابل كل صديق تدعوه! (يُضاف $1.00 USD لكل {INVITES_PER_DOLLAR} دعوات).\n"
            "💡 شارك رابطك الشخصي مع أصدقائك لزيادة رصيدك اليوم!"
        ),
        "fr": (
            f"💼 Elon Musk Management — Centre de Récompenses\n\n"
            f"🔗 Lien de parrainage personnel de {name} :\n"
            f"{invite_link}\n\n"
            f"👥 Membres invités : {refs}\n"
            f"💵 Votre solde actuel : ${balance:.2f} USD\n\n"
            f"🔥 Guide des récompenses :\n"
            f"Gagnez ~$0.17 USD pour chaque ami invité ! ($1.00 USD ajouté tous les {INVITES_PER_DOLLAR} invités).\n"
            "💡 Partagez votre lien personnel avec vos amis dès aujourd'hui !"
        ),
        "es": (
            f"💼 Elon Musk Management — Centro de Recompensas\n\n"
            f"🔗 Enlace personal de invitación de {name}:\n"
            f"{invite_link}\n\n"
            f"👥 Total de invitados: {refs}\n"
            f"💵 Tu saldo actual: ${balance:.2f} USD\n\n"
            f"🔥 Guía de recompensas:\n"
            f"¡Gana ~$0.17 USD por cada amigo que invites! ($1.00 USD añadido por cada {INVITES_PER_DOLLAR} invitados).\n"
            "💡 ¡Comparte tu enlace personal con tus amigos hoy mismo!"
        ),
    }
    return templates.get(lang, templates["en"])

def perform_checkin(user):
    data = load_community_data()
    record = ensure_user_record(data, user)
    lang = record.get("lang") or "en"
    name = record["name"]
    today = datetime.now(ETHIOPIA_TZ).strftime("%Y-%m-%d")
    balance = calc_usd(record["referrals"], record.get("points", 0))

    if record.get("last_checkin") == today:
        already_msgs = {
            "am": (
                f"✅ {name}፣ የዛሬውን ዕለታዊ ቦነስ አስቀድመህ ወስደሃል!\n"
                f"💵 ጠቅላላ ቀሪ ሂሳብህ፦ ${balance:.2f} USD\n"
                "ነገ እንደገና ተመልሰህ ሌላ +$0.05 USD ውሰድ!"
            ),
            "en": (
                f"✅ {name}, you have already claimed today's daily bonus!\n"
                f"💵 Current Balance: ${balance:.2f} USD\n"
                "Come back tomorrow to claim another +$0.05 USD!"
            ),
            "om": (
                f"✅ {name}, badhaasa guyyaa har'aa duraan fudhatteetta!\n"
                f"💵 Baalaansii Waliigalaa: ${balance:.2f} USD\n"
                "Boru deebi'iitii +$0.05 USD biraa fudhadhu!"
            ),
            "ar": (
                f"✅ {name}، لقد حصلت بالفعل على مكافأة اليوم!\n"
                f"💵 رصيدك الحالي: ${balance:.2f} USD\n"
                "عد غداً للحصول على +$0.05 USD إضافية!"
            ),
            "fr": (
                f"✅ {name}, vous avez déjà réclamé votre bonus quotidien aujourd'hui !\n"
                f"💵 Solde actuel : ${balance:.2f} USD\n"
                "Revenez demain pour réclamer encore +$0.05 USD !"
            ),
            "es": (
                f"✅ {name}, ¡ya reclamaste tu bono diario de hoy!\n"
                f"💵 Saldo actual: ${balance:.2f} USD\n"
                "¡Vuelve mañana para reclamar otros +$0.05 USD!"
            ),
        }
        return already_msgs.get(lang, already_msgs["en"])

    record["last_checkin"] = today
    record["points"] += 5  # 5 points = $0.05
    save_community_data(data)
    new_balance = calc_usd(record["referrals"], record.get("points", 0))

    success_msgs = {
        "am": (
            f"🎉 እንኳን ደስ አለህ {name}!\n"
            "🎁 የዛሬው +$0.05 USD ዕለታዊ ቦነስ በስኬት ታክሎልሃል።\n"
            f"💵 ጠቅላላ ቀሪ ሂሳብህ፦ ${new_balance:.2f} USD"
        ),
        "en": (
            f"🎉 Congratulations {name}!\n"
            "🎁 Today's +$0.05 USD daily check-in bonus has been added to your account.\n"
            f"💵 New Balance: ${new_balance:.2f} USD"
        ),
        "om": (
            f"🎉 Baga gammadde {name}!\n"
            "🎁 Badhaasni guyyaa har'aa +$0.05 USD milkaa'inaan siif dabalameera.\n"
            f"💵 Baalaansii Haaraa: ${new_balance:.2f} USD"
        ),
        "ar": (
            f"🎉 تهانينا {name}!\n"
            "🎁 تمت إضافة مكافأة تسجيل الدخول اليومية (+$0.05 USD) إلى حسابك.\n"
            f"💵 رصيدك الجديد: ${new_balance:.2f} USD"
        ),
        "fr": (
            f"🎉 Félicitations {name} !\n"
            "🎁 Votre bonus quotidien de +$0.05 USD a été ajouté à votre compte.\n"
            f"💵 Nouveau solde : ${new_balance:.2f} USD"
        ),
        "es": (
            f"🎉 ¡Felicidades {name}!\n"
            "🎁 El bono diario de hoy (+$0.05 USD) se ha añadido a tu cuenta.\n"
            f"💵 Nuevo saldo: ${new_balance:.2f} USD"
        ),
    }
    return success_msgs.get(lang, success_msgs["en"])

def build_leaderboard_text(lang="en"):
    data = load_community_data()
    users = list(data.get("users", {}).values())
    empty_msgs = {
        "am": "🏆 እስካሁን የተመዘገበ ሽልማት የለም። ሰዎችን በመጋበዝ ወይም ዕለታዊ ቦነስ በመውሰድ መጀመሪያ ሁን!",
        "en": "🏆 No rewards recorded yet. Be the first to invite friends or claim your daily bonus!",
        "om": "🏆 Hanga ammaatti badhaasni galmaa'e hin jiru. Hiriyoota affeeruun ykn badhaasa guyyaa fudhachuun jalqabaa ta'i!",
        "ar": "🏆 لا توجد مكافآت مسجلة بعد. كن أول من يدعو الأصدقاء أو يجمع المكافأة اليومية!",
        "fr": "🏆 Aucune récompense enregistrée pour le moment. Soyez le premier à inviter des amis !",
        "es": "🏆 Aún no hay recompensas registradas. ¡Sé el primero en invitar amigos o reclamar tu bono diario!",
    }
    if not users:
        return empty_msgs.get(lang, empty_msgs["en"])

    users.sort(key=lambda u: calc_usd(u.get("referrals", 0), u.get("points", 0)), reverse=True)
    top_users = users[:5]
    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣"]

    headers = {
        "am": ("🏆 Elon Musk Management — ከፍተኛ ተሸላሚዎች\n", "ግብዣ", f"\n🔥 ጓደኞችህን በመጋበዝ (በ{INVITES_PER_DOLLAR} ሰው $1.00 USD) እና በየቀኑ ቦነስ በመውሰድ ዝርዝሩ ውስጥ ግባ!"),
        "en": ("🏆 Elon Musk Management — Top Earners\n", "invites", f"\n🔥 Invite friends ($1.00 USD per {INVITES_PER_DOLLAR} invites) and claim daily bonuses to climb the leaderboard!"),
        "om": ("🏆 Elon Musk Management — Badhaafamtoota Olaanoo\n", "affeerraa", f"\n🔥 Hiriyoota affeeruun (namoota {INVITES_PER_DOLLAR} tti $1.00 USD) fi badhaasa guyyaa fudhachuun tarree kana keessa galaa!"),
        "ar": ("🏆 Elon Musk Management — قائمة المتصدرين\n", "دعوات", f"\n🔥 ادعُ أصدقاءك ($1.00 USD لكل {INVITES_PER_DOLLAR} دعوات) واجمع المكافأة اليومية لتتصدر القائمة!"),
        "fr": ("🏆 Elon Musk Management — Meilleurs Gagnants\n", "invités", f"\n🔥 Invitez des amis ($1.00 USD tous les {INVITES_PER_DOLLAR} invités) et réclamez vos bonus quotidiens !"),
        "es": ("🏆 Elon Musk Management — Mejores Ganadores\n", "invitados", f"\n🔥 ¡Invita amigos ($1.00 USD por cada {INVITES_PER_DOLLAR} invitados) y reclama bonos diarios para subir!"),
    }
    title, ref_word, footer = headers.get(lang, headers["en"])
    lines = [title]
    for idx, u in enumerate(top_users):
        user_usd = calc_usd(u.get("referrals", 0), u.get("points", 0))
        lines.append(
            f"{medals[idx]} {u['name']} — 💵 ${user_usd:.2f} USD (👥 {u.get('referrals', 0)} {ref_word})"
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
    lang = get_user_lang_code(update.effective_user.id, fallback="en") if update.effective_user else "en"
    text = build_leaderboard_text(lang=lang)
    await update.message.reply_text(text)

async def community_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.message:
        return
    action = query.data
    lang = get_user_lang_code(query.from_user.id, fallback="en")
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
        try:
            await context.bot.send_message(
                chat_id=query.message.chat.id,
                text=f"⚠️ Error: {exc}",
            )
        except Exception:
            pass

# ========================= GEMINI TEXT =========================
async def ask_gemini(question, saved_lang_name=None, lang_source="auto"):
    if not GEMINI_CLIENTS:
        return f"⚠️ AI Management is temporarily offline. Please contact {CONTACT_USERNAME}."

    if lang_source == "explicit" and saved_lang_name:
        lang_rule = (
            f"- The user explicitly selected {saved_lang_name} as their preferred language. "
            f"However, if their current message is clearly written in another specific language (such as Afaan Oromo, Amharic, English, Arabic, French, or Spanish), "
            f"reply in the EXACT language of their message; otherwise reply strictly in {saved_lang_name}."
        )
    else:
        fallback_note = f" If the message is too short/ambiguous to tell (like 'hi' or '?'), reply in {saved_lang_name}." if saved_lang_name else ""
        lang_rule = (
            "- Always detect the exact language of the user's message (e.g., Afaan Oromo, Amharic, English, Tigrinya, Arabic, French, Spanish) "
            f"and reply 100% in that SAME language.{fallback_note}"
        )

    instruction = f"""
You are an official AI Manager created and developed by Elon Musk and his engineering team to run the Elon Musk Rewards & Community Growth Program.
- If anyone asks who created you or who you are, confidently state that you are an AI management system built by Elon Musk's team to assist and reward community members.
- If anyone asks WHY Elon Musk is doing this or what he wants from people, explain clearly: Elon Musk is building a massive, active global digital community for future tech, AI, and online-work ecosystems. Instead of paying billions to traditional advertising companies, he chooses to reward active community members directly in USD ($1.00 for every 6 invites, plus daily bonuses) for helping grow the network and participating in tasks.
- Payouts are outbound-only via Wise, PayPal, or USDT once members build up a balance; members never deposit money.
- Help users with Tello guidance, registration, tasks, inviting friends, USD rewards, and general motivation.
{lang_rule}
- Use a confident, professional, executive, and inspiring tone.
- Keep answers clear and reasonably concise. Never ask for passwords, verification codes, or private account details. For further support, direct them to {CONTACT_USERNAME}.
"""
    try:
        result = await gemini_generate_with_clients(
            model=GEMINI_MODEL,
            contents=question,
            config=types.GenerateContentConfig(
                system_instruction=instruction,
                temperature=0.6,
                max_output_tokens=600,
            ),
        )
        return result.text.strip() if result.text else "Sorry, I couldn't generate a response right now."
    except Exception as exc:
        print("Gemini text error:", exc)
        return "⚠️ Temporary connection issue. Please try again shortly."

def get_work_answer(user_text):
    # የአማርኛ ፈጣን መልሶች የሚሰሩት መልዕክቱ ራሱ በግዕዝ (አማርኛ) ሲጻፍ ብቻ ነው፤
    # ኦሮምኛ፣ እንግሊዝኛ፣ አረብኛ ወዘተ በቀጥታ Gemini በራሳቸው ቋንቋ እንዲመልስላቸው None ይመልሳል።
    if not has_geez_script(user_text):
        return None

    text = user_text.lower().strip()
    if any(w in text for w in ("ታስክ", "ታስኮች", "አትቁረጥ", "ማበረታቻ", "እንዳያመልጠኝ")):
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
    if any(w in text for w in ("አውርድ", "መመዝገብ", "ምዝገባ", "ሊንክ")):
        return (
            "📲 Tello ለመመዝገብ፦\n"
            "1️⃣ ከታች ያለውን Invitation Link ክፈት።\n"
            "2️⃣ የሚታየውን መመሪያ ተከትለህ አፑን አውርድ።\n"
            "3️⃣ Invitation ID 2115950 መጠቀምህን አረጋግጥ።\n"
            f"4️⃣ ከተመዘገብክ በኋላ {CONTACT_USERNAME} አግኝ።"
        )
    if any(w in text for w in ("ገቢ", "ገንዘብ", "ብር", "ክፍያ", "ፖይንት")):
        return (
            "💰 ስለ ሽልማት እና ገቢ፦\n\n"
            f"በElon Musk Rewards ፕሮግራም በየ {INVITES_PER_DOLLAR} ግብዣዎች $1.00 USD እና በየቀኑ $0.05 USD ቦነስ ታገኛለህ።\n"
            "በተጨማሪም በTello አፕ ውስጥ ያሉትን የስራና የክፍያ ሁኔታዎች በአፑ ውስጥ አረጋግጥ።\n"
            f"ለተጨማሪ መመሪያ {CONTACT_USERNAME} አግኝ።"
        )
    if any(w in text for w in ("ተመዝግቤ", "ከተመዘገብኩ", "ምን ላድርግ", "ቀጣይ")):
        return (
            "✅ ከተመዘገብክ በኋላ የTello መለያህን ክፈትና የሚታዩትን የስራ አማራጮች ተመልከት።\n"
            f"ከዚያ በTelegram {CONTACT_USERNAME} አግኝ፤ ቀጣዩን እርምጃ እመራሃለሁ።"
        )
    if any(w in text for w in ("አግኝ", "ማነጋገር")):
        return f"💬 Elon Musk Management ለማግኘት Telegram: {CONTACT_USERNAME}"
    if any(w in text for w in ("tello ምን", "ምንድነው ቴሎ", "ቴሎ ምንድነው")):
        return (
            "🌐 Tello በመስመር ላይ የሚሰሩ ተግባራትን ለማየት የሚያገለግል መድረክ ነው። "
            "የሚገኙትን እድሎችና ደንቦች በአፑ ውስጥ አረጋግጥ።"
        )
    if any(w in text for w in ("ስራ", "ሥራ", "ጀምር", "መጀመር", "መስራት")):
        return (
            "🚀 ለመጀመር፦\n"
            "1️⃣ Telloን በInvitation Link ክፈት።\n"
            "2️⃣ በInvitation ID 2115950 ተመዝገብ።\n"
            f"3️⃣ ከተመዘገብክ በኋላ {CONTACT_USERNAME} አግኝ።\n"
            "4️⃣ የስራውን አሰራር እመራሃለሁ።"
        )
    return None

def looks_like_question(text, update, bot_username):
    """ግሩፕ ውስጥ የተጻፈው መልዕክት በማንኛውም ቋንቋ የተጠየቀ ጥያቄ ወይም ለቦቱ የተላከ መሆኑን ይለያል።"""
    lowered = text.lower().strip()
    if update.message.reply_to_message and update.message.reply_to_message.from_user:
        if update.message.reply_to_message.from_user.is_bot:
            return True
    if bot_username and f"@{bot_username.lower()}" in lowered:
        return True
    if "?" in lowered or "፧" in lowered or "؟" in lowered:
        return True
    question_words = (
        # Amharic
        "እንዴት", "ምንድን", "ምን ", "ለምን", "መቼ", "የት", "ስንት", "ማን", "እንደት",
        "እውነት", "ይከፍላል", "እንዴት ነው", "ንገረኝ", "አስረዳኝ", "እርዳኝ",
        # Afaan Oromoo
        "akkam", "akkamitti", "maali", "maal", "maaliif", "yoom", "eessa", "meeqa",
        "eenyu", "dhugaa", "kaffalaa", "hojjeta", "natti himi", "na gargaari", "liinkii",
        "badhaasa", "qarshii", "doolaara",
        # English
        "how", "what", "why", "when", "where", "who", "can i", "is it", "does it",
        "tell me", "explain", "help", "withdraw", "invite", "reward", "payout",
        # Arabic / French / Spanish / Shared
        "كيف", "ما هو", "لماذا", "متى", "comment", "pourquoi", "combien", "como", "cómo", "qué", "cuánto",
        "tello", "ቴሎ", "ዶላር", "ሽልማት", "ክፍያ", "ሊንክ", "ኤሎን", "elon"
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

    # ቁልፎቹ በተጠቃሚው የተመረጠ ቋንቋ (ወይም የጥያቄው ቋንቋ) እንዲታዩ
    if lang_source == "explicit" and saved_code:
        btn_lang = saved_code
    elif has_geez_script(question):
        btn_lang = "am"
    else:
        btn_lang = saved_code or "en"

    answer = get_work_answer(question)
    if answer is None:
        try:
            await context.bot.send_chat_action(update.effective_chat.id, "typing")
        except Exception:
            pass
        answer = await ask_gemini(question, saved_lang_name=saved_lang_name, lang_source=lang_source)

    # የAPI ሊሚት ለመቆጠብ መልሱ ሁልጊዜ በጽሑፍ ብቻ ይላካል
    await update.message.reply_text(answer, reply_markup=work_keyboard(lang=btn_lang))

# ========================= TTS / VOICE INPUT =========================
def detect_edge_voice(text, selected_voice):
    """ለedge-tts Fallback የጽሑፉን ቋንቋ ለይቶ ተገቢውን ድምፅ ይመርጣል።"""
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
    tts_prompt = f"{style_instruction}{text}" if style_instruction else text

    raw = None
    mime_type = ""
    source_is_edge = False

    # 1ኛ ሙከራ: ሁሉንም የGemini API Keyዎች በተራ ይሞክራል
    for idx, client in enumerate(TTS_CLIENTS):
        try:
            response = await gemini_request(lambda c=client: c.aio.models.generate_content(
                model=AUDIO_MODEL,
                contents=tts_prompt,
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
        if source_is_edge or (raw and raw.startswith(b"RIFF")):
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

        proc = await asyncio.to_thread(
            subprocess.run,
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if proc.returncode or not os.path.exists(dst):
            raise RuntimeError("FFmpeg audio conversion failed: " + proc.stderr[-1000:])
        return Path(dst).read_bytes()

async def transcribe_voice(input_path):
    audio = Path(input_path).read_bytes()
    result = await gemini_generate_with_clients(
        model=GEMINI_MODEL,
        contents=[
            "Transcribe the audio accurately. Preserve the spoken language. Return only the transcription; do not translate.",
            types.Part.from_bytes(data=audio, mime_type="audio/ogg"),
        ],
    )
    return result.text.strip() if result.text else None

# ========================= GROUP ANNOUNCEMENTS =========================
async def create_group_draft(idea, previous=None):
    """የባለቤቱን መመሪያ ተረድቶ በተጠየቀው ቋንቋ ንጹሕ ማስታወቂያ ብቻ ያዘጋጃል (ያለ ምንም ትርፍ ንግግር)።"""
    if not GEMINI_CLIENTS:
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
        result = await gemini_generate_with_clients(
            model=GEMINI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=instruction, temperature=0.5, max_output_tokens=800
            )
        )
        return result.text.strip() if result.text else idea
    except Exception as exc:
        print("Draft generation error:", exc)
        return idea

async def create_daily_ad():
    if not GEMINI_CLIENTS:
        return None
    instruction = f"""
Create one fresh, engaging Amharic Elon Musk Management Telegram advertisement about
online-work guidance, Tello guidance, inviting friends for USD rewards ($1.00 per 6 invites),
AI tools, digital skills and community support. Encourage learning and participation.
Include {CHANNEL_LINK} and {CONTACT_USERNAME}. Return only the advertisement.
"""
    try:
        today = datetime.now(ETHIOPIA_TZ).strftime("%Y-%m-%d")
        result = await gemini_generate_with_clients(
            model=GEMINI_MODEL,
            contents=f"Write today's fresh Elon Musk Management advertisement. Date: {today}",
            config=types.GenerateContentConfig(
                system_instruction=instruction, temperature=0.85, max_output_tokens=700
            )
        )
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

async def _fallback_daily_ad_loop(application):
    while True:
        now = datetime.now(ETHIOPIA_TZ)
        target = now.replace(hour=4, minute=10, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        await asyncio.sleep((target - now).total_seconds())
        await daily_ad_job(application)

async def post_init(application):
    if application.job_queue is not None:
        application.job_queue.run_daily(
            daily_ad_job, time=time(hour=4, minute=10, tzinfo=ETHIOPIA_TZ),
            name="elon_musk_daily_ad"
        )
        print("Daily advertisement scheduled for 04:10 Ethiopia time.")
    else:
        print("WARNING: JobQueue missing; using background scheduler for 04:10 Ethiopia time.")
        asyncio.create_task(_fallback_daily_ad_loop(application))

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

# ========================= WELCOME / PERSONALIZED GENDER & LANGUAGE DETECTION =========================
async def detect_gender_and_lang(user):
    """የተጠቃሚውን ስምና የTelegram ቋንቋ በመመርመር ጾታውን እና ኢትዮጵያዊ (am) ወይም የውጭ ሀገር (en) መሆኑን ይለያል።"""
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

    if not GEMINI_CLIENTS or not first_name:
        return ("neutral", default_lang)

    try:
        result = await gemini_generate_with_clients(
            model=GEMINI_MODEL,
            contents=(
                f"Analyze this Telegram user: first_name='{first_name}', last_name='{last_name}', telegram_language_code='{tg_lang}'.\n"
                "1) Gender from the first name: reply 'male', 'female', or 'neutral'.\n"
                "2) Origin: reply 'am' ONLY if the person is likely Ethiopian or Eritrean (for example: Ge'ez script, telegram_language_code is 'am'/'ti'/'om', "
                "or a distinctly Ethiopian/Eritrean Amharic, Oromo, Tigrinya, Gurage, or Ethiopian Muslim name like Abebe, Chaltu, Gemechu, Tolossa, Bekele, "
                "Tadesse, Tigist, Mekdes, Bereket, Kalkidan, Yimer, Haile, Tesfaye, Kebede, Getachew, Birtukan, Semira, Kedija, Seid, Jemal, or a common name paired with an Ethiopian surname). "
                "Reply 'en' for ALL other foreign/international names (American, European, Latin American, Arab, Asian, etc. like Mark, Alia, John, Sarah, Carlos, Elena, Hans).\n"
                "Reply with ONLY two comma-separated words, e.g.: male, am OR female, en"
            ),
            config=types.GenerateContentConfig(temperature=0.0, max_output_tokens=15),
        )
        ans = (result.text or "").strip().lower()
        parts = [p.strip() for p in ans.split(",")]
        gender = "neutral"
        if parts:
            if "female" in parts[0]:
                gender = "female"
            elif "male" in parts[0]:
                gender = "male"

        lang = default_lang
        if len(parts) > 1:
            if parts[1] == "am":
                lang = "am"
            elif parts[1] == "en":
                lang = "en"

        USER_PROFILE_CACHE[cache_key] = (gender, lang)
        return (gender, lang)
    except Exception as exc:
        print("User profile detection error:", exc)
        return ("neutral", default_lang)

def build_welcome_voice_text(name, gender, lang="am"):
    if lang != "am":
        return (
            f"Hello {name}! We are the official AI Managers created by Elon Musk's team. "
            "Welcome to the Elon Musk Rewards and Community Growth Program! "
            "Elon Musk launched this initiative to build a massive global digital community and "
            "reward active early members directly in US dollars. "
            "Before you start earning rewards by inviting friends, please join our official channel now "
            "and tap the I've Joined button. Wishing you a great start!"
        )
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
        print(f"Welcome TTS error ({gender}, {lang}):", exc)
        return None

def build_welcome_text(name, gender, lang="am"):
    if lang != "am":
        return (
            f"👋 Hello {name}! Welcome to Elon Musk Rewards Management!\n"
            "👑 WELCOME TO ELON MUSK MANAGEMENT\n\n"
            "🌟 Big financial growth starts the moment you take action on the opportunities in front of you. "
            "You are in the right place — start earning USD rewards today by inviting friends and completing daily tasks! 💪\n\n"
            "1️⃣ Tap JOIN REWARDS CHANNEL.\n"
            "2️⃣ Join the Channel.\n"
            "3️⃣ Tap ✅ I've Joined.\n\n"
            "🌍 Choose your preferred language below:"
        )
    if gender == "male":
        return (
            f"👋 ሰላም {name}! እንኳን ወደ Elon Musk Rewards ማኔጅመንት በደህና መጣህ!\n"
            "👑 WELCOME TO ELON MUSK MANAGEMENT\n\n"
            "🌟 ትልቅ የፋይናንስ ለውጥ የሚጀምረው ዛሬ ባገኘኸው ዕድል ላይ እርምጃ ስትወስድ ነው። "
            "ትክክለኛው ቦታ ላይ ነህ — ጓደኞችህን በመጋበዝ ዶላር ለመሰብሰብ ዛሬውኑ ጀምር! 💪\n\n"
            "1️⃣ JOIN CHANNEL ተጫን።\n"
            "2️⃣ Channel ተቀላቀል።\n"
            "3️⃣ I've Joined ተጫን።\n\n"
            "🌍 ቋንቋህን ከታች ምረጥ፦"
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
            "🌍 ቋንቋሽን ከታች ምረጪ፦"
        )
    return (
        f"👋 ሰላም {name}! እንኳን ወደ Elon Musk Rewards ማኔጅመንት በደህና መጡ!\n"
        "👑 WELCOME TO ELON MUSK MANAGEMENT\n\n"
        "🌟 ትልቅ የፋይናንስ ለውጥ የሚጀምረው ዛሬ ባገኙት ዕድል ላይ እርምጃ ሲወስዱ ነው። "
        "ትክክለኛው ቦታ ላይ ነዎት — ጓደኞችዎን በመጋበዝ ዶላር ለመሰብሰብ ዛሬውኑ ይጀምሩ! 💪\n\n"
        "1️⃣ JOIN CHANNEL ይጫኑ።\n"
        "2️⃣ Channel ይቀላቀሉ።\n"
        "3️⃣ I've Joined ይጫኑ።\n\n"
        "🌍 ቋንቋዎን ከታች ይምረጡ፦"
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
        gender, detected_lang = await detect_gender_and_lang(user)

        # የተገመተውን ቋንቋ በራስ-ሰር እናስቀምጣለን (በኋላ ቋንቋ ሲመርጡ explicit ይሆናል)
        data = load_community_data()
        record = ensure_user_record(data, user)
        if not record.get("lang"):
            record["lang"] = detected_lang
            record["lang_source"] = "auto"
        save_community_data(data)

        text = build_welcome_text(name, gender, lang=detected_lang)
        private_btn_label = (
            "💬 በPrivate ቻት አውራኝ"
            if detected_lang == "am"
            else "💬 Enter Private Chat"
        )
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📢 JOIN REWARDS CHANNEL", url=CHANNEL_LINK)],
            [InlineKeyboardButton("✅ I've Joined", callback_data=f"verify:{user.id}")],
            [InlineKeyboardButton(private_btn_label, url=f"https://t.me/{bot_username}?start=psy_start")],
            *language_buttons(user.id),
        ])

        # አዲሱ አባል ቀድሞ ቦቱን Start ብሎት ከሆነ በPrivate ቻት ይልክለታል
        try:
            if detected_lang == "am":
                if gender == "male":
                    dm_greeting = f"👋 እንኳን በደህና መጣህ {name}! ቋንቋህን ከታች ምረጥና ማንኛውንም ጥያቄ ጠይቀኝ፦"
                elif gender == "female":
                    dm_greeting = f"👋 እንኳን በደህና መጣሽ {name}! ቋንቋሽን ከታች ምረጪና ማንኛውንም ጥያቄ ጠይቂኝ፦"
                else:
                    dm_greeting = f"👋 እንኳን በደህና መጡ {name}! ቋንቋዎን ከታች ይምረጡና ማንኛውንም ጥያቄ ይጠይቁኝ፦"
            else:
                dm_greeting = f"👋 Welcome {name}! Choose your preferred language below, then ask me anything:"
            await context.bot.send_message(
                chat_id=user.id,
                text=dm_greeting,
                reply_markup=InlineKeyboardMarkup(language_buttons(user.id)),
            )
        except Exception:
            pass

        # Welcome ድምፅ (ለኢትዮጵያውያን በአማርኛ፣ ለውጭ ሀገር ሰዎች በእንግሊዝኛ)
        try:
            audio = await get_welcome_voice(name, gender, lang=detected_lang)
            if audio:
                stream = io.BytesIO(audio)
                stream.name = f"welcome_voice_{detected_lang}_{gender}.ogg"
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

# ========================= PSYCHOLOGY-BASED MEMBER ONBOARDING (ALL 6 LANGUAGES) =========================
PSYCHOLOGY_QUESTIONS = {
    "am": {
        1: {
            "text": "🧭 <b>የገቢ ግብህን እወቅ — 1/3</b>\n\nከElon Musk Rewards ፕሮግራም በዋናነት ምን ማግኘት ትፈልጋለህ?",
            "options": [
                ("💵 የመጀመሪያ ዲጂታል ገቢዬን መጀመር", "skill"),
                ("🚀 የኦንላይን ስራዎችን (Tello) መስራት", "work"),
                ("💡 አዳዲስ የገቢ እድሎችንና AI Tools ማወቅ", "ai"),
                ("👥 ጓደኞቼን በመጋበዝ ዶላር ($) ማግኘት", "community"),
            ],
        },
        2: {
            "text": "🔎 <b>የሚያግድህን ነገር እንለይ — 2/3</b>\n\nአሁን የራስህን ገቢ ለመጀመር በብዛት የሚያስቸግርህ ምንድነው?",
            "options": [
                ("ትክክለኛ መረጃ እና መመሪያ ማጣት", "information"),
                ("ልምድ ወይም ክህሎት ማጣት", "experience"),
                ("ስልክና ኢንተርኔት ብቻ መኖሩ", "time"),
                ("ከየት እንደምጀምር በትክክል አለማወቅ", "direction"),
            ],
        },
        3: {
            "text": "🚀 <b>የመጀመሪያው እርምጃ — 3/3</b>\n\nዛሬ የመጀመሪያ ዶላርህን ለማግኘት ምን ለማድረግ ዝግጁ ነህ?",
            "options": [
                ("10 ደቂቃ መመሪያዎችን በትጋት ማንበብ", "learn10"),
                ("የግል የግብዣ ሊንኬን (Invite) ማጋራት", "read"),
                ("አንደኛውን የTello ስራ መጀመር", "ask"),
                ("የሚገኙትን የሽልማት መንገዶች መመርመር", "explore"),
            ],
        },
    },
    "en": {
        1: {
            "text": "🧭 <b>Define Your Goal — 1/3</b>\n\nWhat is your main goal with the Elon Musk Rewards Program?",
            "options": [
                ("💵 Start my first online USD income", "skill"),
                ("🚀 Complete remote tasks on Tello", "work"),
                ("💡 Explore new earning & AI opportunities", "ai"),
                ("👥 Earn USD ($) by inviting friends", "community"),
            ],
        },
        2: {
            "text": "🔎 <b>Identify Your Roadblock — 2/3</b>\n\nWhat has held you back most from earning online so far?",
            "options": [
                ("Lack of clear guidance and information", "information"),
                ("Lack of prior experience", "experience"),
                ("Only having a smartphone & internet", "time"),
                ("Not knowing where to start", "direction"),
            ],
        },
        3: {
            "text": "🚀 <b>Your First Step — 3/3</b>\n\nWhat are you ready to do today to earn your first USD?",
            "options": [
                ("Spend 10 minutes reading the guide", "learn10"),
                ("Share my personal referral link", "read"),
                ("Start my first Tello task", "ask"),
                ("Explore all available reward options", "explore"),
            ],
        },
    },
    "om": {
        1: {
            "text": "🧭 <b>Galma Galii Keetii Addaan Baasi — 1/3</b>\n\nSagantaa Badhaasa Elon Musk irraa irra caalaa maal argachuu barbaadda?",
            "options": [
                ("💵 Galii dijitaalaa koo isa jalqabaa eegaluu", "skill"),
                ("🚀 Hojiiwwan Tello hojjechuu", "work"),
                ("💡 Carraawwan galii haaraa fi AI Tools baruu", "ai"),
                ("👥 Hiriyoota affeeruun doolaara ($) argachuu", "community"),
            ],
        },
        2: {
            "text": "🔎 <b>Waan Si Danqu Addaan Baasi — 2/3</b>\n\nAmma galii kee eegaluuf irra caalaa maaltu si rakkisa?",
            "options": [
                ("Odeeffannoo fi qajeelfama sirrii dhabuu", "information"),
                ("Muuxannoo ykn dandeettii dhabuu", "experience"),
                ("Bilbilaa fi intarneetii qofa qabaachuu", "time"),
                ("Eessaa akka jalqaban sirriitti wallaaluu", "direction"),
            ],
        },
        3: {
            "text": "🚀 <b>Tarkaanfii Jalqabaa — 3/3</b>\n\nHar'a doolaara kee isa jalqabaa argachuuf maal gochuuf qophaa'aa dha?",
            "options": [
                ("Daqiiqaa 10 qajeelfamoota dubbisuu", "learn10"),
                ("Liinkii affeerraa dhuunfaa koo qooduu", "read"),
                ("Hojii Tello isa jalqabaa eegaluu", "ask"),
                ("Karaalee badhaasaa jiran sakatta'uu", "explore"),
            ],
        },
    },
    "ar": {
        1: {
            "text": "🧭 <b>حدد هدفك المالي — 1/3</b>\n\nما هو هدفك الرئيسي من برنامج مكافآت إيلون ماسك؟",
            "options": [
                ("💵 بدء أول دخل رقمي لي بالدولار", "skill"),
                ("🚀 إنجاز المهام عن بُعد على Tello", "work"),
                ("💡 استكشاف فرص الربح وأدوات الذكاء الاصطناعي", "ai"),
                ("👥 ربح الدولار ($) عبر دعوة الأصدقاء", "community"),
            ],
        },
        2: {
            "text": "🔎 <b>حدد العائق الأكبر — 2/3</b>\n\nما الذي يمنعك حالياً من بدء الربح عبر الإنترنت؟",
            "options": [
                ("نقص التوجيه والمعلومات الواضحة", "information"),
                ("قلة الخبرة السابقة", "experience"),
                ("امتلاك هاتف وإنترنت فقط", "time"),
                ("عدم معرفة من أين أبدأ", "direction"),
            ],
        },
        3: {
            "text": "🚀 <b>خطوتك الأولى — 3/3</b>\n\nماذا أنت مستعد أن تفعل اليوم لكسب أول دولار لك؟",
            "options": [
                ("قراءة الدليل لمدة 10 دقائق", "learn10"),
                ("مشاركة رابط الدعوة الخاص بي", "read"),
                ("بدء أول مهمة على Tello", "ask"),
                ("استكشاف جميع طرق المكافآت المتاحة", "explore"),
            ],
        },
    },
    "fr": {
        1: {
            "text": "🧭 <b>Définissez Votre Objectif — 1/3</b>\n\nQuel est votre objectif principal avec le programme Elon Musk Rewards ?",
            "options": [
                ("💵 Démarrer mon premier revenu en USD", "skill"),
                ("🚀 Accomplir des tâches à distance sur Tello", "work"),
                ("💡 Découvrir de nouvelles opportunités IA", "ai"),
                ("👥 Gagner des USD ($) en invitant des amis", "community"),
            ],
        },
        2: {
            "text": "🔎 <b>Identifiez Votre Obstacle — 2/3</b>\n\nQu'est-ce qui vous a le plus freiné jusqu'ici pour gagner en ligne ?",
            "options": [
                ("Manque de conseils et d'informations claires", "information"),
                ("Manque d'expérience préalable", "experience"),
                ("Avoir uniquement un smartphone et internet", "time"),
                ("Ne pas savoir par où commencer", "direction"),
            ],
        },
        3: {
            "text": "🚀 <b>Votre Premier Pas — 3/3</b>\n\nQu'êtes-vous prêt à faire aujourd'hui pour gagner vos premiers USD ?",
            "options": [
                ("Lire le guide pendant 10 minutes", "learn10"),
                ("Partager mon lien de parrainage personnel", "read"),
                ("Commencer ma première tâche Tello", "ask"),
                ("Explorer toutes les options de récompenses", "explore"),
            ],
        },
    },
    "es": {
        1: {
            "text": "🧭 <b>Define Tu Objetivo — 1/3</b>\n\n¿Cuál es tu objetivo principal con el Programa Elon Musk Rewards?",
            "options": [
                ("💵 Iniciar mi primer ingreso online en USD", "skill"),
                ("🚀 Completar tareas remotas en Tello", "work"),
                ("💡 Explorar nuevas oportunidades e IA", "ai"),
                ("👥 Ganar USD ($) invitando amigos", "community"),
            ],
        },
        2: {
            "text": "🔎 <b>Identifica Tu Obstáculo — 2/3</b>\n\n¿Qué es lo que más te ha frenado hasta ahora para ganar dinero online?",
            "options": [
                ("Falta de guía e información clara", "information"),
                ("Falta de experiencia previa", "experience"),
                ("Tener solo un teléfono e internet", "time"),
                ("No saber por dónde empezar", "direction"),
            ],
        },
        3: {
            "text": "🚀 <b>Tu Primer Paso — 3/3</b>\n\n¿Qué estás listo para hacer hoy para ganar tus primeros USD?",
            "options": [
                ("Dedicar 10 minutos a leer la guía", "learn10"),
                ("Compartir mi enlace personal de invitación", "read"),
                ("Empezar mi primera tarea en Tello", "ask"),
                ("Explorar todas las opciones de recompensa", "explore"),
            ],
        },
    },
}

SKIP_LABELS = {
    "am": "⏭️ ይህን ጥያቄ ዝለል",
    "en": "⏭️ Skip this question",
    "om": "⏭️ Gaaffii kana irra darbi",
    "ar": "⏭️ تخطي هذا السؤال",
    "fr": "⏭️ Passer cette question",
    "es": "⏭️ Saltar esta pregunta",
}

async def send_psychology_question(chat_id, user_id, step, context):
    lang = get_user_lang_code(user_id, fallback="en")
    q_pack = PSYCHOLOGY_QUESTIONS.get(lang, PSYCHOLOGY_QUESTIONS["en"])
    question = q_pack[step]
    rows = [
        [InlineKeyboardButton(label, callback_data=f"psy:{step}:{user_id}:{value}")]
        for label, value in question["options"]
    ]
    rows.append([
        InlineKeyboardButton(SKIP_LABELS.get(lang, SKIP_LABELS["en"]), callback_data=f"psy:{step}:{user_id}:skip")
    ])
    sent = await context.bot.send_message(
        chat_id=chat_id,
        text=question["text"],
        reply_markup=InlineKeyboardMarkup(rows),
        parse_mode="HTML",
    )
    context.user_data["psy_active_message_id"] = sent.message_id

def build_personal_guidance(answers, lang="en"):
    goal = answers.get("goal", "skill")
    obstacle = answers.get("obstacle", "direction")
    action = answers.get("action", "learn10")

    if lang == "am":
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
            "🌱 <b>የElon Musk Rewards የመጀመሪያ መመሪያህ</b>\n\n"
            + goal_text + "\n\n" + obstacle_text + "\n\n" + action_text + "\n\n"
            "💡 <b>ለማስታወስ፦</b> ትልቅ ውጤት በትንሽ፣ በተደጋጋሚ እርምጃዎች ሊገነባ ይችላል።\n\n"
            "👑 እንኳን ወደ Elon Musk Rewards ማኔጅመንት በደህና መጣህ!"
        )

    if lang == "om":
        return (
            "🌱 <b>Qajeelfama Jalqabaa Elon Musk Rewards Keetii</b>\n\n"
            "🎯 Galma kee irratti xiyyeeffadhuutii tarkaanfii salphaa har'uma fudhadhu.\n\n"
            "📱 Bilbilaa fi intarneetii qofa qabaachuun gahaa dha — badhaasa guyyaa $0.05 fudhadhu, hojii Tello ilaali, akkasumas liinkii affeerraa kee hiriyoota keetiif qoodi.\n\n"
            "💡 <b>Yaadadhu:</b> Bu'aan guddaan tarkaanfii xixiqqoo guyyaa guyyaan fudhatamaniin ijaarama.\n\n"
            "👑 Baga gara Maaneejimantii Elon Musk Rewards nagaan dhuftan!"
        )

    if lang == "ar":
        return (
            "🌱 <b>دليلك الشخصي للبدء في Elon Musk Rewards</b>\n\n"
            "🎯 ركّز على هدف واحد واضح وابدأ بخطوات بسيطة اليوم.\n\n"
            "📱 وجود هاتف وإنترنت كافٍ تماماً — اجمع مكافأتك اليومية ($0.05)، وتابع مهام Tello، وشارك رابط الدعوة الخاص بك مع أصدقائك.\n\n"
            "💡 <b>تذكّر:</b> النتائج الكبيرة تُبنى من خلال خطوات صغيرة ومستمرة.\n\n"
            "👑 مرحباً بك في إدارة Elon Musk Rewards!"
        )

    if lang == "fr":
        return (
            "🌱 <b>Votre Guide Personnel Elon Musk Rewards</b>\n\n"
            "🎯 Concentrez-vous sur un objectif clair et passez à l'action dès aujourd'hui.\n\n"
            "📱 Un simple smartphone et une connexion internet suffisent — réclamez votre bonus quotidien de $0.05, découvrez Tello et partagez votre lien de parrainage.\n\n"
            "💡 <b>À retenir :</b> Les grands résultats se construisent par de petites actions régulières.\n\n"
            "👑 Bienvenue chez Elon Musk Rewards Management !"
        )

    if lang == "es":
        return (
            "🌱 <b>Tu Guía Personal de Elon Musk Rewards</b>\n\n"
            "🎯 Enfócate en un objetivo claro y da el primer paso hoy mismo.\n\n"
            "📱 Tener un teléfono e internet es más que suficiente — reclama tu bono diario de $0.05, revisa Tello y comparte tu enlace de invitación.\n\n"
            "💡 <b>Recuerda:</b> Los grandes resultados se construyen con acciones pequeñas y constantes.\n\n"
            "👑 ¡Bienvenido a Elon Musk Rewards Management!"
        )

    goal_text = {
        "skill": "To start your first digital income, follow the simple step-by-step instructions provided by management right away.",
        "work": "When working on Tello tasks, carefully check the task instructions and payout rules inside the app.",
        "ai": "To learn new earning methods, stay active in the group and follow daily updates from our AI Managers.",
        "community": "To earn USD by inviting friends, grab your personal referral link and share it with your network.",
    }.get(goal, "Focus on one clear goal at a time.")
    obstacle_text = {
        "information": "Whenever you need clear answers, rely directly on our official AI Managers rather than rumors.",
        "experience": "Experience comes from taking small steps—start with a simple task today and build momentum.",
        "time": "Having just a smartphone and internet connection is more than enough to start earning USD today.",
        "direction": "If you're unsure where to start, claim your daily $0.05 bonus and share your referral link first.",
    }.get(obstacle, "Break big goals into small daily actions.")
    action_text = {
        "learn10": "Taking 10 minutes today to review how everything works is a strong first step.",
        "read": "Sharing your personal invite link today is the fastest way to start accumulating USD rewards.",
        "ask": "Starting your first Tello task today puts you ahead of the crowd.",
        "explore": "Exploring the reward options carefully today sets you up for steady growth.",
    }.get(action, "Taking action today is a great start.")
    return (
        "🌱 <b>Your Personal Elon Musk Rewards Guide</b>\n\n"
        + goal_text + "\n\n" + obstacle_text + "\n\n" + action_text + "\n\n"
        "💡 <b>Remember:</b> Big results are built through small, consistent actions.\n\n"
        "👑 Welcome to Elon Musk Rewards Management!"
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
        await query.answer("Invalid choice.", show_alert=True)
        return

    lang = get_user_lang_code(target_id, fallback="en")
    q_pack = PSYCHOLOGY_QUESTIONS.get(lang, PSYCHOLOGY_QUESTIONS["en"])

    if query.from_user.id != target_id:
        await query.answer(
            "ይህ ጥያቄ ለሌላ አባል ነው።" if lang == "am" else "This question is for another member.",
            show_alert=True,
        )
        return

    if step not in (1, 2, 3):
        await query.answer("Invalid step.", show_alert=True)
        return

    if context.user_data.get("psy_done"):
        await query.answer(
            "ይህን የመጀመሪያ መመሪያ አስቀድመህ ጨርሰሃል።" if lang == "am" else "You have already completed this guide."
        )
        return

    active_message_id = context.user_data.get("psy_active_message_id")
    if active_message_id is not None and query.message.message_id != active_message_id:
        await query.answer(
            "እባክህ የመጨረሻውን ጥያቄ ተጠቀም።" if lang == "am" else "Please answer the latest question.",
            show_alert=True,
        )
        return

    expected = context.user_data.get("psy_step")
    if expected is not None and step != expected:
        context.user_data["psy_step"] = step

    allowed = {value for _, value in q_pack[step]["options"]}
    if choice != "skip" and choice not in allowed:
        await query.answer("Invalid option.", show_alert=True)
        return

    answers = context.user_data.setdefault("psy_answers", {})
    answer_key = {1: "goal", 2: "obstacle", 3: "action"}[step]
    if choice != "skip":
        answers[answer_key] = choice

    await query.answer("ምርጫህ ተቀብሏል።" if lang == "am" else "✅ Saved!")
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
        text=build_personal_guidance(answers, lang=lang),
        reply_markup=work_keyboard(lang=lang),
        parse_mode="HTML",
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
        await query.answer("Invalid verification.", show_alert=True)
        return

    lang = get_user_lang_code(target_id, fallback="en")

    if query.from_user.id != target_id:
        await query.answer(
            "ይህ ማረጋገጫ ለሌላ አባል ነው።" if lang == "am" else "This verification button is for another member.",
            show_alert=True,
        )
        return
    try:
        member = await context.bot.get_chat_member(CHANNEL, target_id)
        joined = member.status in ("member", "administrator", "creator")
        if member.status == "restricted" and getattr(member, "is_member", False):
            joined = True
        if not joined:
            not_joined_msgs = {
                "am": "❌ እባክዎ ቻናሉን መጀመሪያ ይቀላቀሉ!",
                "en": "❌ Please join the channel first!",
                "om": "❌ Maaloo jalqaba chaanaalichatti makamaa!",
                "ar": "❌ يرجى الانضمام إلى القناة أولاً!",
                "fr": "❌ Veuillez d'abord rejoindre la chaîne !",
                "es": "❌ ¡Por favor únete primero al canal!",
            }
            await query.answer(not_joined_msgs.get(lang, not_joined_msgs["en"]), show_alert=True)
            return

        await context.bot.restrict_chat_member(
            chat_id=query.message.chat.id,
            user_id=target_id,
            permissions=permissions(True)
        )
        await query.answer("✅ ተረጋግጧል!" if lang == "am" else "✅ Verified!")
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
            sent_msgs = {
                "am": "🎉 እንኳን ደስ አለህ!\n\n✅ የቻናል አባልነትህ ተረጋግጧል።\n📩 የመጀመሪያ መመሪያህን በPrivate Chat ልኬልሃለሁ፤ እዚያ ገብተህ ቀጥል!",
                "en": "🎉 Congratulations!\n\n✅ Your channel membership is verified.\n📩 I've sent your personal getting-started guide in Private Chat — check your DMs to continue!",
                "om": "🎉 Baga gammadde!\n\n✅ Miseensummaan chaanaalii keetii mirkanaa'eera.\n📩 Qajeelfama jalqabaa kee Private Chat keessatti siif ergeera; achi seenii itti fufi!",
                "ar": "🎉 تهانينا!\n\n✅ تم تأكيد اشتراكك في القناة.\n📩 لقد أرسلت لك دليل البداية الشخصي في المحادثة الخاصة — افتحها للمتابعة!",
                "fr": "🎉 Félicitations !\n\n✅ Votre adhésion à la chaîne est vérifiée.\n📩 Je vous ai envoyé votre guide personnel en message privé — ouvrez-le pour continuer !",
                "es": "🎉 ¡Felicidades!\n\n✅ Tu membresía en el canal ha sido verificada.\n📩 Te he enviado tu guía personal en el chat privado — ¡ábrelo para continuar!",
            }
            await query.message.reply_text(sent_msgs.get(lang, sent_msgs["en"]))
        else:
            btn_labels = {
                "am": "💬 ጥያቄና መመሪያ በPrivate ጀምር",
                "en": "💬 Start Personal Guide in Private Chat",
                "om": "💬 Qajeelfama Dhuunfaa Private Keessatti Eegali",
                "ar": "💬 ابدأ الدليل الشخصي في الخاص",
                "fr": "💬 Démarrer le Guide en Privé",
                "es": "💬 Iniciar Guía Personal en Privado",
            }
            prompt_msgs = {
                "am": "🎉 እንኳን ደስ አለህ!\n\n✅ የቻናል አባልነትህ ተረጋግጧል።\n👇 የግል መመሪያህን እና ጥያቄዎችህን በPrivate Chat ለመጀመር ከታች ያለውን ቁልፍ ተጫን፦",
                "en": "🎉 Congratulations!\n\n✅ Your channel membership is verified.\n👇 Tap the button below to open your personal guide & AI assistant in Private Chat:",
                "om": "🎉 Baga gammadde!\n\n✅ Miseensummaan chaanaalii keetii mirkanaa'eera.\n👇 Qajeelfama dhuunfaa kee Private Chat keessatti eegaluuf cuqaasi:",
                "ar": "🎉 تهانينا!\n\n✅ تم تأكيد اشتراكك في القناة.\n👇 اضغط على الزر أدناه لفتح دليلك الشخصي في المحادثة الخاصة:",
                "fr": "🎉 Félicitations !\n\n✅ Votre adhésion à la chaîne est vérifiée.\n👇 Appuyez ci-dessous pour ouvrir votre guide personnel en privé :",
                "es": "🎉 ¡Felicidades!\n\n✅ Tu membresía en el canal ha sido verificada.\n👇 Toca el botón de abajo para abrir tu guía personal en privado:",
            }
            private_kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(
                    btn_labels.get(lang, btn_labels["en"]),
                    url=f"https://t.me/{bot_username}?start=psy_start"
                )]
            ])
            await query.message.reply_text(prompt_msgs.get(lang, prompt_msgs["en"]), reply_markup=private_kb)
    except Exception as exc:
        print("Membership verification error:", exc)
        try:
            await query.answer(
                "⚠️ ማረጋገጥ አልተሳካም። እንደገና ይሞክሩ።" if lang == "am" else "⚠️ Verification failed. Please try again.",
                show_alert=True,
            )
        except Exception:
            pass

# ========================= VOICE HANDLER (PRIVATE ONLY -> TEXT REPLY) =========================
async def handle_voice(update, context):
    if not update.message or not update.message.voice:
        return
    if not GEMINI_CLIENTS:
        await update.message.reply_text("⚠️ AI Management is currently offline.")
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
            await update.message.reply_text("Sorry, I couldn't understand the audio. Please send it again.")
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

        user_id = update.effective_user.id if update.effective_user else None
        saved_code, saved_lang_name, lang_source = get_user_lang_info(user_id) if user_id else (None, None, None)
        btn_lang = saved_code if (lang_source == "explicit" and saved_code) else ("am" if has_geez_script(transcript) else (saved_code or "en"))

        answer = get_work_answer(transcript)
        if answer is None:
            answer = await ask_gemini(transcript, saved_lang_name=saved_lang_name, lang_source=lang_source)
        # መልሱ ሁልጊዜ በጽሑፍ ብቻ ይላካል
        await update.message.reply_text(answer, reply_markup=work_keyboard(lang=btn_lang))
    except Exception as exc:
        print("Voice processing error:", exc)
        await update.message.reply_text("⚠️ Could not process the voice message. Please try again.")

# ========================= START / ERRORS / MAIN =========================
async def start(update, context):
    user = update.effective_user
    lang_code = "en"
    if user:
        data = load_community_data()
        record = ensure_user_record(data, user)

        if not record.get("lang"):
            _, detected_lang = await detect_gender_and_lang(user)
            record["lang"] = detected_lang
            record["lang_source"] = "auto"
        lang_code = record.get("lang") or "en"

        if not record.get("referred_by") and context.args and context.args[0].startswith("ref_"):
            referrer_id = context.args[0][4:]
            if (
                referrer_id.isdigit()
                and referrer_id != str(user.id)
                and referrer_id in data["users"]
                and data["users"][referrer_id].get("referred_by") != str(user.id)
            ):
                record["referred_by"] = referrer_id
                data["users"][referrer_id]["referrals"] += 1
                ref_lang = data["users"][referrer_id].get("lang") or "en"
                ref_usd = calc_usd(
                    data["users"][referrer_id]["referrals"],
                    data["users"][referrer_id].get("points", 0),
                )
                ref_msg = (
                    f"🎉 እንኳን ደስ አለህ! {record['name']} በአንተ መጋበዣ ሊንክ ተቀላቅሏል!\n"
                    f"💵 +$0.17 USD አግኝተሃል (በየ {INVITES_PER_DOLLAR} ሰው $1.00 USD ይጨመራል)።\n"
                    f"💰 ጠቅላላ ቀሪ ሂሳብህ፦ ${ref_usd:.2f} USD"
                    if ref_lang == "am"
                    else f"🎉 Congratulations! {record['name']} joined using your referral link!\n"
                    f"💵 You earned +$0.17 USD ($1.00 USD per {INVITES_PER_DOLLAR} invites).\n"
                    f"💰 Total Balance: ${ref_usd:.2f} USD"
                )
                try:
                    await context.bot.send_message(
                        chat_id=int(referrer_id),
                        text=ref_msg,
                    )
                except Exception as exc:
                    print("Referrer notification error:", exc)
        save_community_data(data)

        if context.args and context.args[0] == "psy_start":
            if not context.user_data.get("psy_done"):
                step = context.user_data.get("psy_step") or 1
                context.user_data["psy_step"] = step
                await send_psychology_question(
                    chat_id=update.effective_chat.id,
                    user_id=user.id,
                    step=step,
                    context=context,
                )
                return

    is_owner = bool(user and user.id == OWNER_ID)
    await update.message.reply_text(
        build_start_menu_text(lang=lang_code, is_owner=is_owner),
        reply_markup=work_keyboard(lang=lang_code)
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

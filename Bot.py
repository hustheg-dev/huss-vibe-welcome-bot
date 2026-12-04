
import os
import asyncio
import subprocess
import tempfile
import io
from pathlib import Path
from datetime import time, datetime
from zoneinfo import ZoneInfo

import imageio_ffmpeg

from google import genai
from google.genai import types

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ChatPermissions,
)
from telegram.ext import (
    Application,
    MessageHandler,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    filters,
)


# =========================================================
# ENVIRONMENT VARIABLES
# =========================================================

TOKEN = os.environ.get("BOT_TOKEN")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

OWNER_ID = int(os.environ.get("OWNER_ID", "0"))
GROUP_ID = int(os.environ.get("GROUP_ID", "0"))

GEMINI_CLIENT = (
    genai.Client(api_key=GEMINI_API_KEY)
    if GEMINI_API_KEY else None
)

TTS_CLIENT = (
    genai.Client(
        api_key=GEMINI_API_KEY,
        http_options={"api_version": "v1beta"},
    )
    if GEMINI_API_KEY else None
)

GEMINI_MODEL = "gemini-3.5-flash-lite"
AUDIO_MODEL = "gemini-3.8-flash-tts"
VOICE_NAME = "Aoede"

CHANNEL = "@Hussvibe01"
CHANNEL_LINK = "https://t.me/Hussvibe01"

TELLO_LINK = (
    "https://static-cdn.tellowebs.com/web/"
    "invite.html#/invite-host?uid=2115950"
)

TELEGRAM_LINK = "https://t.me/Hussvibe"

IMAGE = (
    Path(__file__).resolve().parent
    / "fc68ee937fa797a9dfbdef5d798a8b041d6394cf8157bfeb5b0e77b97dc700b7.png"
)

WELCOME_VOICE_FILE = (
    Path(__file__).resolve().parent
    / "welcome_voice.ogg"
)

WELCOME_VOICE_TEXT = (
    "ሰላም! ወደ HUSS VIBE እንኳን በደህና መጡ። "
    "የHUSS VIBE Channel ተቀላቀሉ። "
    "ከዚያም I've Joined የሚለውን ቁልፍ በመጫን "
    "አባልነታችሁን ያረጋግጡ። "
    "በHUSS VIBE ቤተሰብ ውስጥ በደህና ቆዩ!"
)

WELCOME_VOICE_FAILED = False

ETHIOPIA_TZ = ZoneInfo("Africa/Addis_Ababa")


# =========================================================
# GEMINI RETRY
# =========================================================

async def gemini_request(request_function, attempts=3):
    for attempt in range(attempts):
        try:
            return await request_function()

        except Exception as error:
            error_text = str(error).upper()

            quota_exhausted = any(
                word in error_text
                for word in [
                    "RESOURCE_EXHAUSTED",
                    "QUOTA EXCEEDED",
                    "FREE_TIER_REQUESTS",
                    "DAILY LIMIT",
                ]
            )

            if quota_exhausted:
                raise

            temporary_error = any(
                code in error_text
                for code in [
                    "503", "UNAVAILABLE", "429",
                    "500", "INTERNAL",
                ]
            )

            if temporary_error and attempt < attempts - 1:
                wait_seconds = 2 ** (attempt + 1)
                print(
                    f"Gemini temporary error. "
                    f"Retrying in {wait_seconds} seconds..."
                )
                await asyncio.sleep(wait_seconds)
                continue

            raise


# =========================================================
# CHAT PERMISSIONS
# =========================================================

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


# =========================================================
# KEYBOARDS
# =========================================================

def work_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "📲 Tello አፕን ክፈት / ተመዝገብ",
                url=TELLO_LINK,
            )
        ],
        [
            InlineKeyboardButton(
                "💬 ከHUSS VIBE ጋር ተገናኝ",
                url=TELEGRAM_LINK,
            )
        ],
    ])


def draft_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✅ Approve & Send",
                callback_data="draft_approve",
            )
        ],
        [
            InlineKeyboardButton(
                "✏️ Edit",
                callback_data="draft_edit",
            ),
            InlineKeyboardButton(
                "❌ Cancel",
                callback_data="draft_cancel",
            ),
        ],
    ])


def onboarding_channel_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "📢 JOIN HUSS VIBE CHANNEL",
                url=CHANNEL_LINK,
            )
        ],
        [
            InlineKeyboardButton(
                "✅ ቻናሉን ተቀላቅያለሁ",
                callback_data="onboard_verify",
            )
        ],
    ])


def onboarding_quiz_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "1️⃣ አዲስ የዲጂታል ክህሎት መማር",
                callback_data="quiz:1",
            )
        ],
        [
            InlineKeyboardButton(
                "2️⃣ በስልኬ የመስመር ላይ ስራ መጀመር",
                callback_data="quiz:2",
            )
        ],
        [
            InlineKeyboardButton(
                "3️⃣ አንድ እድልን በትጋት መከታተል",
                callback_data="quiz:3",
            )
        ],
        [
            InlineKeyboardButton(
                "4️⃣ ከሌሎች ጋር በመማር ራሴን ማሻሻል",
                callback_data="quiz:4",
            )
        ],
    ])


# =========================================================
# TELEGRAM IDS
# =========================================================

async def get_ids(update, context):
    if not update.message:
        return

    await update.message.reply_text(
        f"Your Telegram ID: {update.effective_user.id}\n"
        f"Chat ID: {update.effective_chat.id}"
    )


# =========================================================
# AI GROUP ANNOUNCEMENT CREATOR
# =========================================================

async def create_group_draft(idea, previous_draft=None):
    if not GEMINI_CLIENT:
        return None

    system_instruction = """
You are HUSS VIBE's official community announcement writer.

Turn the owner's ideas into polished Telegram group announcements.

LANGUAGE CONTROL:
- Follow the exact output language requested by the owner.
- English means English.
- Amharic means Amharic.
- Afaan Oromo means Afaan Oromo.
- If no output language is specified, use the language of the
  main message idea.
- Do not mix languages unless requested.

WRITING STYLE:
- Natural, engaging and professional.
- Motivational but honest.
- Use appropriate emojis and readable paragraphs.
- Preserve the owner's intended meaning.
- Never promise guaranteed income.
- Never invent Tello policies, payments or task details.
- Do not mention that the message was generated by AI.
- Return only the finished announcement.
"""

    prompt = idea

    if previous_draft:
        prompt = (
            "Previous announcement:\n"
            + previous_draft
            + "\n\nOwner's requested changes:\n"
            + idea
        )

    try:
        response = await gemini_request(
            lambda: GEMINI_CLIENT.aio.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=0.7,
                    max_output_tokens=1000,
                ),
            )
        )

        if response.text and response.text.strip():
            return response.text.strip()

        return None

    except Exception as error:
        print("Draft generation error:", error)
        return None


# =========================================================
# DAILY ADVERTISEMENT CREATOR
# =========================================================

async def create_daily_ad():
    if not GEMINI_CLIENT:
        return None

    system_instruction = """
You are the official HUSS VIBE community advertising writer.

Create one fresh daily promotional message in Amharic.

HUSS VIBE topics:
- Online work guidance
- Tello platform guidance
- AI tools and technology
- Learning digital skills
- Community support and motivation

Rules:
- Write a new message, not a copied generic advertisement.
- Use natural, engaging Amharic.
- Keep it suitable for Telegram groups.
- Encourage learning and participation.
- Never promise guaranteed income.
- Never claim that a job or payment is guaranteed.
- Never invent Tello rules, tasks, rewards or payment details.
- Do not use misleading or spam-like language.
- Include the HUSS VIBE channel and contact details.
- Return only the finished advertisement.
"""

    try:
        response = await gemini_request(
            lambda: GEMINI_CLIENT.aio.models.generate_content(
                model=GEMINI_MODEL,
                contents=(
                    "Write today's fresh HUSS VIBE advertisement. "
                    "Date: "
                    + datetime.now(ETHIOPIA_TZ).strftime("%Y-%m-%d")
                ),
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=0.9,
                    max_output_tokens=700,
                ),
            )
        )

        if response.text and response.text.strip():
            ad = response.text.strip()

            if CHANNEL_LINK not in ad:
                ad += f"\n\n📢 HUSS VIBE Channel: {CHANNEL_LINK}"

            if "@Hussvibe" not in ad:
                ad += "\n📩 Contact: @Hussvibe"

            return ad

        return None

    except Exception as error:
        print("Daily ad creation error:", error)
        return None


# =========================================================
# DAILY ADVERTISEMENT JOB
# =========================================================

async def daily_ad_job(context):
    if not OWNER_ID:
        print("Daily ad skipped: OWNER_ID missing.")
        return

    try:
        ad = await create_daily_ad()

        if not ad:
            await context.bot.send_message(
                chat_id=OWNER_ID,
                text=(
                    "⚠️ የዛሬን ማስታወቂያ ማዘጋጀት "
                    "አልተቻለም። Gemini API እና Logs ፈትሽ።"
                ),
            )
            return

        await context.bot.send_message(
            chat_id=OWNER_ID,
            text=(
                "🌅 HUSS VIBE — DAILY ADVERTISEMENT\n"
                "⏰ 4:10 ጠዋት · የኢትዮጵያ ሰዓት\n\n"
                + ad
                + "\n\n"
                "📌 ማስታወቂያውን አንብበህ "
                "ወደፈለግከው ግሩፕ ማጋራት ትችላለህ።"
            ),
            disable_web_page_preview=True,
        )

        print("Daily advertisement sent to owner.")

    except Exception as error:
        print("Daily advertisement job error:", error)


# =========================================================
# SCHEDULE DAILY ADVERTISEMENT
# =========================================================

async def post_init(application):
    if application.job_queue is None:
        raise RuntimeError(
            "JobQueue unavailable. Install "
            "python-telegram-bot[job-queue]==21.10"
        )

    application.job_queue.run_daily(
        daily_ad_job,
        time=time(
            hour=4,
            minute=10,
            tzinfo=ETHIOPIA_TZ,
        ),
        name="huss_vibe_daily_ad",
    )

    print(
        "Daily HUSS VIBE advertisement scheduled "
        "for 04:10 Africa/Addis_Ababa."
    )


# =========================================================
# GEMINI TEXT TO SPEECH
# =========================================================

async def generate_voice_audio(text):
    if not TTS_CLIENT:
        raise RuntimeError("TTS client is unavailable")

    tts_response = await gemini_request(
        lambda: TTS_CLIENT.aio.models.generate_content(
            model=AUDIO_MODEL,
            contents=text,
            config=types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=(
                            types.PrebuiltVoiceConfig(
                                voice_name=VOICE_NAME,
                            )
                        )
                    )
                ),
            ),
        )
    )

    audio_data = None

    if tts_response.candidates:
        for part in tts_response.candidates[0].content.parts:
            if part.inline_data and part.inline_data.data:
                audio_data = part.inline_data.data
                break

    if not audio_data:
        raise RuntimeError("Gemini did not return audio data")

    with tempfile.TemporaryDirectory() as temp_dir:
        input_path = os.path.join(temp_dir, "input_audio")
        output_path = os.path.join(temp_dir, "voice.ogg")

        with open(input_path, "wb") as audio_file:
            audio_file.write(audio_data)

        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

        if audio_data[:4] == b"RIFF":
            input_options = ["-i", input_path]
        else:
            input_options = [
                "-f", "s16le",
                "-ar", "24000",
                "-ac", "1",
                "-i", input_path,
            ]

        conversion = subprocess.run(
            [
                ffmpeg,
                "-y",
                *input_options,
                "-c:a", "libopus",
                "-b:a", "32k",
                "-ac", "1",
                "-ar", "48000",
                "-application", "voip",
                "-f", "ogg",
                output_path,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        if (
            conversion.returncode != 0
            or not os.path.exists(output_path)
        ):
            print("FFmpeg conversion error:", conversion.stderr[-1500:])
            raise RuntimeError("Could not convert audio to Telegram voice")

        with open(output_path, "rb") as voice_file:
            return voice_file.read()


# =========================================================
# WELCOME GENDER ESTIMATION
# =========================================================

async def detect_name_gender(first_name):
    if not GEMINI_CLIENT or not first_name:
        return "unknown"

    prompt = f"""
Analyze this first name: {first_name}

Estimate which form of address is more likely:
- male
- female
- unknown

Rules:
- Use only the first name.
- Do not claim certainty.
- If the name is ambiguous or unfamiliar, return unknown.
- Return exactly one word: male, female, or unknown.
"""

    try:
        response = await gemini_request(
            lambda: GEMINI_CLIENT.aio.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0,
                    max_output_tokens=10,
                ),
            )
        )

        result = (response.text or "").strip().lower()

        if result == "male":
            return "male"

        if result == "female":
            return "female"

        return "unknown"

    except Exception as error:
        print("Name gender estimation error:", error)
        return "unknown"


# =========================================================
# CACHED WELCOME VOICE
# =========================================================

async def get_welcome_voice():
    global WELCOME_VOICE_FAILED

    if WELCOME_VOICE_FILE.exists():
        try:
            return WELCOME_VOICE_FILE.read_bytes()
        except Exception as error:
            print("Welcome voice file error:", error)

    if WELCOME_VOICE_FAILED or not TTS_CLIENT:
        return None

    try:
        voice_data = await generate_voice_audio(
            WELCOME_VOICE_TEXT
        )

        WELCOME_VOICE_FILE.write_bytes(voice_data)

        print("Welcome voice generated and cached.")

        return voice_data

    except Exception as error:
        WELCOME_VOICE_FAILED = True
        print("Welcome voice generation failed:", error)
        return None


# =========================================================
# SHOW TEXT DRAFT
# =========================================================

async def show_text_draft(update, context, draft):
    context.user_data["draft_text"] = draft
    context.user_data["draft_type"] = "text"
    context.user_data["draft_state"] = "preview"
    context.user_data.pop("draft_voice", None)

    await update.message.reply_text(
        "📝 HUSS VIBE GROUP MESSAGE PREVIEW\n\n"
        + draft
        + "\n\n👇 መልዕክቱን አረጋግጥ፦",
        reply_markup=draft_keyboard(),
    )


# =========================================================
# SHOW VOICE DRAFT
# =========================================================

async def show_voice_draft(update, context, draft):
    try:
        voice_data = await generate_voice_audio(draft)

        context.user_data["draft_text"] = draft
        context.user_data["draft_voice"] = voice_data
        context.user_data["draft_type"] = "voice"
        context.user_data["draft_state"] = "preview"

        await update.message.reply_text(
            "🎙️ የግሩፕ የድምፅ ማስታወቂያህ ተዘጋጅቷል!\n\n"
            "📝 የሚነገረው ጽሑፍ፦\n\n"
            + draft
            + "\n\n🎧 የድምፁን Preview አድምጥ።"
        )

        voice_stream = io.BytesIO(voice_data)
        voice_stream.name = "huss_vibe_voice.ogg"

        await update.message.reply_voice(
            voice=voice_stream,
            caption="🎙️ HUSS VIBE Voice Message Preview",
            reply_markup=draft_keyboard(),
        )

    except Exception as error:
        print("Group voice generation error:", error)

        await update.message.reply_text(
            "⚠️ የድምፅ Preview ማዘጋጀት አልተቻለም።\n"
            "ስለዚህ በጽሑፍ እንድታረጋግጥ አዘጋጅቼልሃለሁ።"
        )

        await show_text_draft(update, context, draft)


# =========================================================
# OWNER PRIVATE TEXT MESSAGE
# =========================================================

async def admin_broadcast(update, context):
    if not update.message or not update.message.text:
        return

    if update.effective_user.id != OWNER_ID:
        return

    user_text = update.message.text.strip()
    state = context.user_data.get("draft_state")

    if state in ("waiting_idea", "waiting_edit"):
        previous = (
            context.user_data.get("draft_text")
            if state == "waiting_edit"
            else None
        )

        previous_type = context.user_data.get("draft_type")

        await update.message.reply_text(
            "🤖 መልዕክቱን እያዘጋጀሁ ነው..."
        )

        draft = await create_group_draft(user_text, previous)

        if not draft:
            await update.message.reply_text(
                "⚠️ መልዕክቱን ማዘጋጀት አልተቻለም። "
                "እንደገና ሞክር።"
            )
            return

        if previous_type == "voice" and state == "waiting_edit":
            await show_voice_draft(update, context, draft)
        else:
            await show_text_draft(update, context, draft)

        return

    trigger_words = [
        "ለgroup",
        "ለግሩፕ",
        "ለግሩፑ",
        "ለአባላት",
        "ለሜምበሮች",
        "መልዕክት አዘጋጅ",
        "ማስታወቂያ አዘጋጅ",
        "prepare group",
        "group message",
        "create announcement",
        "announcement",
    ]

    if any(word in user_text.lower() for word in trigger_words):
        context.user_data["draft_state"] = "waiting_idea"

        await update.message.reply_text(
            "✍️ ምን ዓይነት መልዕክት ላዘጋጅልህ?\n\n"
            "ሀሳብህን ንገረኝ። የሚፈልገውን "
            "ቋንቋም ግለጽ።\n\n"
            "ምሳሌ፦ ስለ Tello Tasks አባላትን "
            "የሚያበረታታ መልዕክት በEnglish አዘጋጅ።\n\n"
            "🎙️ ወይም የድምፅ መመሪያ ላክልኝ።"
        )
        return

    await answer_work_questions(update, context)


# =========================================================
# VOICE TRANSCRIPTION
# =========================================================

async def transcribe_voice(input_path):
    with open(input_path, "rb") as audio_file:
        audio_bytes = audio_file.read()

    audio_part = types.Part.from_bytes(
        data=audio_bytes,
        mime_type="audio/ogg",
    )

    response = await gemini_request(
        lambda: GEMINI_CLIENT.aio.models.generate_content(
            model=GEMINI_MODEL,
            contents=[
                (
                    "Transcribe the spoken audio accurately. "
                    "Preserve the language spoken. "
                    "Return only the transcription. "
                    "Do not translate it."
                ),
                audio_part,
            ],
        )
    )

    if response.text and response.text.strip():
        return response.text.strip()

    return None


# =========================================================
# DETECT GROUP ANNOUNCEMENT INTENT
# =========================================================

def is_group_announcement_request(transcript, state=None):
    if state in ("waiting_idea", "waiting_edit"):
        return True

    text = transcript.lower()

    group_words = [
        "ለግሩፕ",
        "ለግሩፑ",
        "ለግሩፖች",
        "ለአባላት",
        "ለሜምበሮች",
        "ግሩፑ ላይ",
        "ግሩፕ ላይ",
        "ለgroup",
        "ለ group",
        "group announcement",
        "group message",
        "send to group",
        "post to group",
        "prepare group",
        "create announcement",
        "announcement for members",
        "ማስታወቂያ",
    ]

    return any(word in text for word in group_words)


# =========================================================
# OWNER VOICE ANNOUNCEMENT
# =========================================================

async def owner_voice_announcement(update, context, transcript):
    state = context.user_data.get("draft_state")

    previous = (
        context.user_data.get("draft_text")
        if state == "waiting_edit"
        else None
    )

    await update.message.reply_text(
        "🎙️ የድምፅ መመሪያህን ተረድቻለሁ።\n"
        "🤖 የግሩፕ ማስታወቂያውን እያዘጋጀሁ ነው..."
    )

    draft = await create_group_draft(transcript, previous)

    if not draft:
        await update.message.reply_text(
            "⚠️ መልዕክቱን ማዘጋጀት አልተቻለም።"
        )
        return

    await show_voice_draft(update, context, draft)


# =========================================================
# DRAFT APPROVAL CALLBACK
# =========================================================

async def draft_callback(update, context):
    query = update.callback_query

    if not query:
        return

    if query.from_user.id != OWNER_ID:
        await query.answer(
            "ይህ ቁልፍ ለBot ባለቤቱ ብቻ ነው።",
            show_alert=True,
        )
        return

    action = query.data

    if action == "draft_cancel":
        context.user_data.pop("draft_text", None)
        context.user_data.pop("draft_voice", None)
        context.user_data.pop("draft_type", None)
        context.user_data.pop("draft_state", None)

        await query.answer("ተሰርዟል።")
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text("❌ መልዕክቱ ተሰርዟል።")
        return

    if action == "draft_edit":
        context.user_data["draft_state"] = "waiting_edit"

        await query.answer()
        await query.edit_message_reply_markup(reply_markup=None)

        await query.message.reply_text(
            "✏️ ምን እንድቀይር ትፈልጋለህ?\n\n"
            "በጽሑፍ ወይም በድምፅ ንገረኝ።"
        )
        return

    if action == "draft_approve":
        draft = context.user_data.get("draft_text")
        draft_type = context.user_data.get("draft_type")

        if not draft:
            await query.answer(
                "መልዕክቱ አልተገኘም።",
                show_alert=True,
            )
            return

        if not GROUP_ID:
            await query.answer(
                "GROUP_ID አልተዘጋጀም።",
                show_alert=True,
            )
            return

        try:
            if draft_type == "voice":
                voice_data = context.user_data.get("draft_voice")

                if not voice_data:
                    await query.answer(
                        "የድምፅ ፋይሉ አልተገኘም።",
                        show_alert=True,
                    )
                    return

                voice_stream = io.BytesIO(voice_data)
                voice_stream.name = "huss_vibe_voice.ogg"

                await context.bot.send_voice(
                    chat_id=GROUP_ID,
                    voice=voice_stream,
                    caption="👑 HUSS VIBE",
                )

            else:
                await context.bot.send_message(
                    chat_id=GROUP_ID,
                    text=draft,
                    disable_web_page_preview=True,
                )

            context.user_data.pop("draft_text", None)
            context.user_data.pop("draft_voice", None)
            context.user_data.pop("draft_type", None)
            context.user_data.pop("draft_state", None)

            await query.answer("በተሳካ ሁኔታ ተልኳል!")
            await query.edit_message_reply_markup(reply_markup=None)

            await query.message.reply_text(
                "✅ መልዕክቱ ወደ HUSS VIBE Group ተልኳል!"
            )

        except Exception as error:
            print("Approved broadcast error:", error)
            await query.answer(
                "መላክ አልተቻለም።",
                show_alert=True,
            )


# =========================================================
# PRIVATE ONBOARDING WELCOME
# =========================================================

async def send_onboarding_welcome(update, context):
    if not update.message:
        return

    context.user_data["onboarding_started"] = True
    context.user_data["onboarding_verified"] = False

    text = (
        "👋 እንኳን ወደ HUSS VIBE በደህና መጣህ!\n\n"
        "ከመጀመራችን በፊት አንድ ነገር እንድታስብ "
        "እንፈልጋለን።\n\n"
        "ብዙ ሰዎች አዲስ እድል ይፈልጋሉ፤ "
        "ግን የሚያስፈልጋቸው እድል ብቻ አይደለም። "
        "ከየት እንደሚጀምሩ ማወቅ፣ ትክክለኛ መመሪያ "
        "ማግኘትና በተግባር መሞከርም ያስፈልጋል።\n\n"
        "🎯 HUSS VIBE ዓላማም ይህ ነው፦\n"
        "አዲስ የዲጂታል እድሎችን እንድትረዳ፣ "
        "እንድትማርና በተግባር እንድትሞክር መርዳት።\n\n"
        "🔐 ከመቀጠልህ በፊት የHUSS VIBE Channel "
        "መቀላቀል አለብህ።\n\n"
        "1️⃣ JOIN CHANNEL ተጫን።\n"
        "2️⃣ ቻናሉን ተቀላቀል።\n"
        "3️⃣ ከዚያ የታችኛውን ማረጋገጫ ቁልፍ ተጫን።"
    )

    await update.message.reply_text(
        text,
        reply_markup=onboarding_channel_keyboard(),
        disable_web_page_preview=True,
    )


# =========================================================
# PRIVATE CHANNEL VERIFICATION
# =========================================================

async def onboarding_verify(update, context):
    query = update.callback_query

    if not query:
        return

    if query.message.chat.type != "private":
        await query.answer(
            "ይህ ማረጋገጫ በግል ቦት ውስጥ ብቻ ይሰራል።",
            show_alert=True,
        )
        return

    try:
        member = await context.bot.get_chat_member(
            chat_id=CHANNEL,
            user_id=query.from_user.id,
        )

        joined = member.status in (
            "member",
            "administrator",
            "creator",
        )

        if member.status == "restricted" and member.is_member:
            joined = True

        if not joined:
            await query.answer(
                "❌ መጀመሪያ HUSS VIBE Channel ተቀላቀል።",
                show_alert=True,
            )
            return

        context.user_data["onboarding_verified"] = True

        await query.answer("✅ አባልነትህ ተረጋግጧል!")

        await query.edit_message_reply_markup(
            reply_markup=None
        )

        await query.message.reply_text(
            "🎉 በጣም ጥሩ! የChannel አባልነትህ "
            "ተረጋግጧል።\n\n"
            "አሁን አንድ ጥያቄ እንጠይቅህ።\n\n"
            "ከዛሬ 3 ወር በኋላ ወደ ኋላ ተመልሰህ "
            "ስታይ፣ በራስህ እንድትኮራ በዚህ ጊዜ "
            "ምን ማሳካት ትፈልጋለህ?\n\n"
            "👇 ከታች ያለውን ምርጫ ምረጥ።",
            reply_markup=onboarding_quiz_keyboard(),
        )

    except Exception as error:
        print("Private onboarding verification error:", error)

        await query.answer(
            "⚠️ ማረጋገጥ አልተሳካም። "
            "ቆይተህ እንደገና ሞክር።",
            show_alert=True,
        )


# =========================================================
# ONBOARDING QUIZ ANSWERS
# =========================================================

async def quiz_callback(update, context):
    query = update.callback_query

    if not query:
        return

    if query.message.chat.type != "private":
        await query.answer(
            "ይህ ጥያቄ በግል ቦት ውስጥ ይመለሳል።",
            show_alert=True,
        )
        return

    if not context.user_data.get("onboarding_verified"):
        await query.answer(
            "መጀመሪያ የChannel አባልነትህን አረጋግጥ።",
            show_alert=True,
        )
        return

    try:
        answer_number = int(query.data.split(":")[1])
    except (ValueError, IndexError):
        await query.answer("የመረጥከው መልስ ትክክል አይደለም።")
        return

    if answer_number not in (1, 2, 3, 4):
        await query.answer("የመረጥከው መልስ አልተገኘም።")
        return

    context.user_data["onboarding_answer"] = answer_number

    responses = {
        1: (
            "📚 አዲስ ክህሎት መማር ጥሩ መጀመሪያ ነው!\n\n"
            "አዲስ ነገር መማር ለተለያዩ የዲጂታል "
            "እድሎች ያዘጋጅሃል። HUSS VIBE ውስጥ "
            "አዳዲስ መመሪያዎችን በደረጃ በደረጃ "
            "መማር ትችላለህ።"
        ),
        2: (
            "📱 በስልክህ መጀመር መፈለግህ ጥሩ ነው!\n\n"
            "Tello የሚባለውን መድረክ እንዴት "
            "መጠቀምና የሚቀርቡትን ተግባራት "
            "እንዴት መረዳት እንደሚቻል እንመራሃለን።"
        ),
        3: (
            "🎯 ትጋትና ቀጣይነት አስፈላጊ ናቸው!\n\n"
            "አንድ እድልን በትዕግስት መከታተል፣ "
            "መመሪያውን መረዳትና ተግባራትን "
            "በትክክል መፈጸም ጠቃሚ ነው።"
        ),
        4: (
            "🤝 ከሌሎች ጋር መማር ጥሩ ምርጫ ነው!\n\n"
            "በHUSS VIBE ውስጥ ጥያቄ መጠየቅ፣ "
            "መመሪያ ማግኘትና ከሌሎች አባላት "
            "ጋር ልምድ መለዋወጥ ትችላለህ።"
        ),
    }

    await query.answer("ምርጫህ ተመዝግቧል!")

    await query.edit_message_reply_markup(
        reply_markup=None
    )

    await query.message.reply_text(
        responses[answer_number]
        + "\n\n"
        "🚀 **ቀጣዩ እርምጃ፦ Telloን መረዳት**\n\n"
        "Tello በመስመር ላይ የሚቀርቡ ተግባራትን "
        "በመፈጸም ነጥቦችን ለማግኘት የሚያስችል "
        "መድረክ ነው። የሚገኙት ተግባራት፣ "
        "የPoints እና የማውጣት ሁኔታዎች "
        "በመድረኩ የሚወሰኑ ናቸው።\n\n"
        "HUSS VIBE አፑን እንዴት መጠቀም፣ "
        "ምዝገባ እና ተግባራትን መጀመር "
        "እንደሚቻል ይመራሃል።\n\n"
        "👇 ለመጀመር ከታች ያለውን ቁልፍ ተጫን።",
        reply_markup=work_keyboard(),
    )


# =========================================================
# NEW MEMBER GROUP WELCOME
# =========================================================

async def welcome(update, context):
    if not update.message:
        return

    for member in update.message.new_chat_members:
        if member.is_bot:
            continue

        chat_id = update.effective_chat.id

        try:
            await context.bot.restrict_chat_member(
                chat_id=chat_id,
                user_id=member.id,
                permissions=permissions(False),
            )

        except Exception as error:
            print("Restriction error:", error)
            continue

        name = member.first_name or "Friend"

        gender = await detect_name_gender(name)

        if gender == "female":
            greeting = (
                f"👋 ሰላም {name}!\n"
                "👑 እንኳን ወደ HUSS VIBE በደህና መጣሽ!\n\n"
                "በGroup ውስጥ መጻፍ ከመጀመርሽ በፊት "
                "የHUSS VIBE Channel መቀላቀል ያስፈልጋል።"
            )

            steps = (
                "1️⃣ JOIN CHANNEL ተጫኚ።\n"
                "2️⃣ Channel ተቀላቀይ።\n"
                "3️⃣ I've Joined ተጫኚ።"
            )

        elif gender == "male":
            greeting = (
                f"👋 ሰላም {name}!\n"
                "👑 እንኳን ወደ HUSS VIBE በደህና መጣህ!\n\n"
                "በGroup ውስጥ መጻፍ ከመጀመርህ በፊት "
                "የHUSS VIBE Channel መቀላቀል ያስፈልጋል።"
            )

            steps = (
                "1️⃣ JOIN CHANNEL ተጫን።\n"
                "2️⃣ Channel ተቀላቀል።\n"
                "3️⃣ I've Joined ተጫን።"
            )

        else:
            greeting = (
                f"👋 ሰላም {name}!\n"
                "👑 WELCOME TO HUSS VIBE\n\n"
                "በGroup ውስጥ መጻፍ ከመቻል በፊት "
                "የHUSS VIBE Channel መቀላቀል ያስፈልጋል።"
            )

            steps = (
                "1️⃣ JOIN CHANNEL ተጫን።\n"
                "2️⃣ Channel ተቀላቀል።\n"
                "3️⃣ I've Joined ተጫን።"
            )

        message = (
            greeting
            + "\n\n"
            + steps
            + "\n\n"
            + "🔐 Bot አባልነትን በራሱ ያረጋግጣል።"
        )

        keyboard = [
            [
                InlineKeyboardButton(
                    "📢 JOIN HUSS VIBE CHANNEL",
                    url=CHANNEL_LINK,
                )
            ],
            [
                InlineKeyboardButton(
                    "✅ I've Joined",
                    callback_data=f"verify:{member.id}",
                )
            ],
        ]

        # Dynamically obtain the bot username for private onboarding.
        try:
            bot_info = await context.bot.get_me()

            if bot_info.username:
                private_start_link = (
                    f"https://t.me/{bot_info.username}?start=welcome"
                )

                keyboard.append([
                    InlineKeyboardButton(
                        "🧭 የግል መመሪያውን ጀምር",
                        url=private_start_link,
                    )
                ])

        except Exception as error:
            print("Could not create private onboarding link:", error)

        try:
            voice_data = await get_welcome_voice()

            if voice_data:
                voice_stream = io.BytesIO(voice_data)
                voice_stream.name = "welcome_voice.ogg"

                await update.message.reply_voice(
                    voice=voice_stream,
                    caption="🎙️ HUSS VIBE WELCOME",
                )

        except Exception as error:
            print("Welcome voice sending error:", error)

        try:
            if IMAGE.exists():
                with IMAGE.open("rb") as photo:
                    await update.message.reply_photo(
                        photo=photo,
                        caption=message,
                        reply_markup=InlineKeyboardMarkup(keyboard),
                    )
            else:
                await update.message.reply_text(
                    message,
                    reply_markup=InlineKeyboardMarkup(keyboard),
                )

        except Exception as error:
            print("Welcome message error:", error)


# =========================================================
# GROUP CHANNEL MEMBERSHIP VERIFICATION
# =========================================================

async def verify_member(update, context):
    query = update.callback_query

    if not query or not query.message:
        return

    try:
        target_id = int(query.data.split(":")[1])
    except (ValueError, IndexError):
        await query.answer(
            "ማረጋገጫው ትክክል አይደለም።",
            show_alert=True,
        )
        return

    if query.from_user.id != target_id:
        await query.answer(
            "ይህ ማረጋገጫ ለሌላ አባል ነው።",
            show_alert=True,
        )
        return

    chat_id = query.message.chat.id

    try:
        member = await context.bot.get_chat_member(
            chat_id=CHANNEL,
            user_id=target_id,
        )

        joined = member.status in (
            "member",
            "administrator",
            "creator",
        )

        if member.status == "restricted" and member.is_member:
            joined = True

        if not joined:
            await query.answer(
                "❌ እባክዎ Channel መጀመሪያ Join ያድርጉ!",
                show_alert=True,
            )
            return

        await context.bot.restrict_chat_member(
            chat_id=chat_id,
            user_id=target_id,
            permissions=permissions(True),
        )

        await query.answer("✅ ተረጋግጧል!")

        await query.message.reply_text(
            "🎉 እንኳን ደስ አለህ!\n\n"
            "✅ የChannel አባልነትህ ተረጋግጧል።\n"
            "💬 አሁን በHUSS VIBE Group መጻፍ ትችላለህ!\n\n"
            "👑 WELCOME TO HUSS VIBE!"
        )

        await query.edit_message_reply_markup(reply_markup=None)

    except Exception as error:
        print("Verification error:", error)

        try:
            await query.answer(
                "⚠️ ማረጋገጥ አልተሳካም። "
                "እንደገና ይሞክሩ።",
                show_alert=True,
            )
        except Exception:
            pass


# =========================================================
# GEMINI AI TEXT ANSWER
# =========================================================

async def ask_gemini(question):
    if not GEMINI_CLIENT:
        return (
            "⚠️ Gemini AI አሁን አልተገናኘም። "
            "እባክዎ @Hussvibe ያግኙ።"
        )

    system_instruction = """
You are HUSS VIBE Assistant, a helpful Telegram community assistant.

Your main topics are:
- Tello platform information
- Registration guidance
- Tasks and online work
- Points and earnings explanations
- Motivation and general questions
- Helping HUSS VIBE community members

LANGUAGE:
- Reply in the language the user uses by default.
- If the user explicitly requests another language,
  follow that language instead.
- Support Amharic, English, Afaan Oromo and other languages.

IMPORTANT RULES:
1. Be respectful, helpful and encouraging.
2. Never promise guaranteed income or profits.
3. Never invent Tello payment rates, task availability,
   withdrawal rules or platform policies.
4. If you do not know a specific Tello detail,
   tell the user to verify it inside the Tello app
   or contact @Hussvibe.
5. Never ask users to share passwords, API keys,
   verification codes or private account information.
6. Do not pretend to be a human.
7. Keep answers reasonably short and clear.
8. You may help with general questions too.
9. Do not invent official Tello announcements.
"""

    try:
        response = await gemini_request(
            lambda: GEMINI_CLIENT.aio.models.generate_content(
                model=GEMINI_MODEL,
                contents=question,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=0.6,
                    max_output_tokens=600,
                ),
            )
        )

        if response.text and response.text.strip():
            return response.text.strip()

        return "ይቅርታ፣ መልስ ማግኘት አልቻልኩም።"

    except Exception as error:
        print("Gemini API error:", error)

        return (
            "⚠️ አሁን መልስ ማግኘት ላይ ችግር ተፈጥሯል። "
            "እባክዎ ቆይተው እንደገና ይሞክሩ።"
        )


# =========================================================
# COMMON WORK ANSWERS
# =========================================================

def get_work_answer(user_text):
    text = user_text.lower().strip()

    if any(word in text for word in [
        "task", "tasks", "ታስክ", "ታስኮች",
        "ተስፋ", "አትቁረጥ", "አልችልም",
        "ማበረታቻ", "ከባድ", "እንዳያመልጠኝ",
    ]):
        return (
            "🌟 አትቁረጥ! ስኬት በትንሽ እርምጃ ይጀምራል!\n\n"
            "መጀመሪያ ላይ ሁሉንም ነገር አለማወቅ "
            "ተፈጥሯዊ ነው። በደረጃ በደረጃ ተማር።\n\n"
            "📌 Tasks እንዳያመልጡህ፦\n\n"
            "1️⃣ በየቀኑ Tello አፕህን ተመልከት።\n"
            "2️⃣ አዳዲስ Tasks መጥተው እንደሆነ ፈትሽ።\n"
            "3️⃣ የጊዜ ገደብ ያላቸውን Tasks በጊዜው አጠናቅቅ።\n"
            "4️⃣ የTask መመሪያዎችን በጥንቃቄ አንብብ።\n"
            "5️⃣ ያልገባህን ነገር ጠይቅ።\n\n"
            "🔥 ሁሉንም በአንድ ቀን ማወቅ አያስፈልግም። "
            "ትንሽ ትንሽ ተማርና በትጋት ቀጥል!\n\n"
            "💬 ለእርዳታ @Hussvibe"
        )

    if any(word in text for word in [
        "አውርድ", "አፕ", "app", "download",
        "register", "registration", "መመዝገብ",
        "ምዝገባ", "invitation", "invite", "ሊንክ",
        "id", "አድራሻ",
    ]):
        return (
            "📲 Tello እንዴት መመዝገብ ይቻላል?\n\n"
            "1️⃣ ከታች ያለውን Invitation Link ክፈት።\n"
            "2️⃣ የሚታየውን መመሪያ ተከትለህ አፑን አውርድ።\n"
            "3️⃣ በInvitation ID 2115950 ስር "
            "መመዝገብህን አረጋግጥ።\n"
            "4️⃣ ከተመዘገብክ በኋላ @Hussvibe አግኝ።\n\n"
            "⚠️ ምዝገባህ በትክክል መፈጸሙን አረጋግጥ።"
        )

    if any(word in text for word in [
        "ገቢ", "ገንዘብ", "ብር", "ክፍያ",
        "earn", "earning", "money", "payment",
        "points", "ፖይንት",
    ]):
        return (
            "💰 ስለ Tello ገቢና Points\n\n"
            "በTello ውስጥ የሚገኘው ገቢ በስራ አይነት፣ "
            "በተግባርና በመድረኩ ደንቦች ላይ ይመሰረታል።\n\n"
            "የተወሰነ ገቢ ወይም ፈጣን ትርፍ ዋስትና የለም። "
            "የPoints እና የክፍያ ሁኔታዎችን በአፑ ውስጥ አረጋግጥ።\n\n"
            "ለተጨማሪ መመሪያ @Hussvibe አግኝ።"
        )

    if any(word in text for word in [
        "ተመዝግቤ", "ተመዝግቤያለሁ",
        "registered", "after registration",
        "ከተመዘገብኩ", "ከዚያ በኋላ",
        "ምን ላድርግ", "ቀጣይ",
    ]):
        return (
            "✅ ከተመዘገብክ በኋላ\n\n"
            "አሁን የTello መለያህን ከፍተህ "
            "የሚታዩትን የስራ አማራጮች ተመልከት።\n\n"
            "ከዚያ በTelegram @Hussvibe አግኝኝ። "
            "የሚቀጥለውን እርምጃ እመራሃለሁ።"
        )

    if any(word in text for word in [
        "አግኝ", "contact", "telegram",
        "ማነጋገር", "ልናገር", "አንተን",
    ]):
        return (
            "💬 ከHUSS VIBE ጋር ለመገናኘት፦\n\n"
            "Telegram: @Hussvibe\n\n"
            "ጥያቄህን በቀጥታ ላክልኝ።"
        )

    if any(word in text for word in [
        "tello ምን", "ምንድነው ቴሎ",
        "what is tello", "tell me about tello",
        "ቴሎ ምንድነው",
    ]):
        return (
            "🌐 Tello ምንድነው?\n\n"
            "Tello በመስመር ላይ የሚሰራበት መድረክ ነው። "
            "እዚህ የሚገኙ የስራ እድሎችን ለመረዳት "
            "አፑን በመጫን መመዝገብና የስራ ሂደቱን "
            "መማር ይቻላል።\n\n"
            "ለመጀመር ከታች ያለውን ሊንክ ተጠቀም።"
        )

    if any(word in text for word in [
        "ስራ", "ሥራ", "work", "job", "ጀምር",
        "መጀመር", "እጀምራለሁ", "እሰራለሁ",
        "ከአንተ ጋር", "አብሮ", "መስራት",
    ]):
        return (
            "🚀 እንኳን ወደ HUSS VIBE በደህና መጣህ!\n\n"
            "ከእኔ ጋር ስራ ለመጀመር፦\n"
            "1️⃣ Telloን በInvitation Link ክፈት።\n"
            "2️⃣ በእኔ Invitation ID 2115950 ተመዝገብ።\n"
            "3️⃣ ከተመዘገብክ በኋላ በTelegram አግኘኝ።\n"
            "4️⃣ የስራውን አሰራር እመራሃለሁ።\n\n"
            "ለመጀመር ከታች ያለውን ሊንክ ተጫን።"
        )

    return None


# =========================================================
# TEXT MESSAGE HANDLER
# =========================================================

async def answer_work_questions(update, context):
    if not update.message or not update.message.text:
        return

    user_text = update.message.text.strip()

    answer = get_work_answer(user_text)

    if answer is None:
        try:
            await context.bot.send_chat_action(
                chat_id=update.effective_chat.id,
                action="typing",
            )
        except Exception as error:
            print("Typing action error:", error)

        answer = await ask_gemini(user_text)

    try:
        await update.message.reply_text(
            answer,
            reply_markup=work_keyboard(),
        )
    except Exception as error:
        print("Text reply error:", error)


# =========================================================
# VOICE MESSAGE HANDLER
# =========================================================

async def handle_voice(update, context):
    if not update.message or not update.message.voice:
        return

    if not GEMINI_CLIENT:
        await update.message.reply_text(
            "⚠️ Gemini AI አሁን አልተገናኘም።"
        )
        return

    try:
        try:
            await context.bot.send_chat_action(
                chat_id=update.effective_chat.id,
                action="record_voice",
            )
        except Exception as error:
            print("Voice action error:", error)

        voice_file = await update.message.voice.get_file()

        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = os.path.join(temp_dir, "input.ogg")
            await voice_file.download_to_drive(input_path)

            transcript = await transcribe_voice(input_path)

            if not transcript:
                await update.message.reply_text(
                    "ይቅርታ፣ ድምፅህን መረዳት አልቻልኩም። "
                    "እባክህ እንደገና ላክ።"
                )
                return

            print("Voice transcription:", transcript)

        is_owner_private = (
            update.effective_user.id == OWNER_ID
            and update.effective_chat.type == "private"
        )

        if is_owner_private:
            state = context.user_data.get("draft_state")

            if is_group_announcement_request(transcript, state):
                await owner_voice_announcement(
                    update,
                    context,
                    transcript,
                )
                return

        answer = get_work_answer(transcript)

        if answer is None:
            answer = await ask_gemini(transcript)

        if not answer or not answer.strip():
            await update.message.reply_text(
                "ይቅርታ፣ መልስ ማዘጋጀት አልቻልኩም።"
            )
            return

        try:
            voice_data = await generate_voice_audio(answer)

            voice_stream = io.BytesIO(voice_data)
            voice_stream.name = "huss_vibe_reply.ogg"

            await update.message.reply_voice(
                voice=voice_stream,
                caption="🎙️ HUSS VIBE Assistant",
            )

        except Exception as voice_error:
            print("Private voice generation failed:", voice_error)

            await update.message.reply_text(
                "📝 የድምፅ አገልግሎቱ አሁን ላይ ችግር ስላለ "
                "በጽሑፍ እመልስልሃለሁ።\n\n"
                + answer,
                reply_markup=work_keyboard(),
            )

    except Exception as error:
        print("Voice processing error:", error)

        try:
            await update.message.reply_text(
                "⚠️ የድምፅ መልዕክቱን ማስተናገድ ላይ "
                "ችግር ተፈጥሯል። እባክህ እንደገና ሞክር።"
            )
        except Exception as reply_error:
            print("Voice error reply failed:", reply_error)


# =========================================================
# START COMMAND
# =========================================================

async def start(update, context):
    if not update.message:
        return

    # Deep link: /start welcome
    if context.args and context.args[0].lower() == "welcome":
        await send_onboarding_welcome(update, context)
        return

    await update.message.reply_text(
        "👑 እንኳን ወደ HUSS VIBE Assistant Bot "
        "በደህና መጣህ!\n\n"
        "ስለ Tello፣ ምዝገባ፣ Tasks፣ ስራ መጀመር "
        "ወይም ሌላ ጥያቄ ጠይቀኝ።\n\n"
        "🎙️ በድምፅ ስታናግረኝ በድምፅ እመልስልሃለሁ።\n\n"
        "🤖 ለGroup ማስታወቂያ ማዘጋጀት "
        "«ለGroup መልዕክት አዘጋጅ» በለኝ።\n\n"
        "🎙️ የግሩፕ የድምፅ ማስታወቂያ ለመላክ "
        "በድምፅ «ለግሩፕ ማስታወቂያ አዘጋጅ» በል።\n\n"
        "የምትፈልገውን ቋንቋ በግልጽ ግለጽ።",
        reply_markup=work_keyboard(),
    )


# =========================================================
# ERROR HANDLER
# =========================================================

async def error_handler(update, context):
    print("Telegram application error:", context.error)


# =========================================================
# MAIN
# =========================================================

def main():
    if not TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is missing from environment variables"
        )

    if not GEMINI_API_KEY:
        print(
            "WARNING: GEMINI_API_KEY is missing. "
            "Gemini AI is disabled."
        )

    if not OWNER_ID:
        raise RuntimeError(
            "OWNER_ID is missing from environment variables"
        )

    if not GROUP_ID:
        raise RuntimeError(
            "GROUP_ID is missing from environment variables"
        )

    app = (
        Application.builder()
        .token(TOKEN)
        .post_init(post_init)
        .connect_timeout(30)
        .read_timeout(30)
        .write_timeout(30)
        .pool_timeout(30)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("id", get_ids))

    app.add_handler(
        MessageHandler(
            filters.StatusUpdate.NEW_CHAT_MEMBERS,
            welcome,
        )
    )

    # Existing group channel verification.
    app.add_handler(
        CallbackQueryHandler(
            verify_member,
            pattern=r"^verify:\d+$",
        )
    )

    # Private onboarding channel verification.
    app.add_handler(
        CallbackQueryHandler(
            onboarding_verify,
            pattern=r"^onboard_verify$",
        )
    )

    # Private onboarding quiz.
    app.add_handler(
        CallbackQueryHandler(
            quiz_callback,
            pattern=r"^quiz:[1-4]$",
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            draft_callback,
            pattern=r"^draft_(approve|edit|cancel)$",
        )
    )

    app.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE
            & filters.User(user_id=OWNER_ID)
            & filters.TEXT
            & ~filters.COMMAND,
            admin_broadcast,
        )
    )

    app.add_handler(
        MessageHandler(
            filters.VOICE,
            handle_voice,
        )
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            answer_work_questions,
        )
    )

    app.add_error_handler(error_handler)

    print("HUSS VIBE Assistant Bot is running...")
    app.run_polling()


if __name__ == "__main__":
    main()


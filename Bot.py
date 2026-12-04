
import os
import asyncio
import subprocess
import tempfile
from pathlib import Path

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
    / "file_0000000030b48243bb3498f60ee6c4eb.png"
)


# =========================================================
# GEMINI RETRY
# =========================================================

async def gemini_request(request_function, attempts=3):
    for attempt in range(attempts):
        try:
            return await request_function()

        except Exception as error:
            error_text = str(error).upper()

            temporary_error = any(
                code in error_text
                for code in [
                    "503",
                    "UNAVAILABLE",
                    "429",
                    "RESOURCE_EXHAUSTED",
                    "500",
                    "INTERNAL",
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
# KEYBOARD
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


# =========================================================
# GET TELEGRAM IDS
# =========================================================

async def get_ids(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not update.message:
        return

    await update.message.reply_text(
        f"Your Telegram ID: {update.effective_user.id}\n"
        f"Chat ID: {update.effective_chat.id}"
    )


# =========================================================
# PRIVATE MESSAGE TO GROUP
# =========================================================

async def admin_broadcast(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not update.message:
        return

    if update.effective_user.id != OWNER_ID:
        return

    if not GROUP_ID:
        await update.message.reply_text(
            "⚠️ GROUP_ID አልተዘጋጀም።"
        )
        return

    try:
        await context.bot.copy_message(
            chat_id=GROUP_ID,
            from_chat_id=update.effective_chat.id,
            message_id=update.message.message_id,
        )

        await update.message.reply_text(
            "✅ መልዕክትህ ወደ HUSS VIBE Group ተልኳል።"
        )

    except Exception as error:
        print("Broadcast error:", error)

        await update.message.reply_text(
            "⚠️ መልዕክቱን ወደ Group መላክ አልተቻለም። "
            "Bot በGroup ውስጥ መሆኑንና የGROUP_ID "
            "ትክክለኛነትን አረጋግጥ።"
        )


# =========================================================
# NEW MEMBER WELCOME
# =========================================================

async def welcome(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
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

        markup = InlineKeyboardMarkup(keyboard)

        message = (
            f"👋 ሰላም {member.first_name}!\n\n"
            "👑 WELCOME TO HUSS VIBE\n\n"
            "በGroup ውስጥ መጻፍ ከመጀመርህ በፊት "
            "የHUSS VIBE Channel መቀላቀል ያስፈልጋል።\n\n"
            "1️⃣ JOIN CHANNEL ተጫን።\n"
            "2️⃣ Channel ተቀላቀል።\n"
            "3️⃣ I've Joined ተጫን።\n\n"
            "🔐 Bot አባልነትህን በራሱ ያረጋግጣል።"
        )

        try:
            if IMAGE.exists():
                with IMAGE.open("rb") as photo:
                    await update.message.reply_photo(
                        photo=photo,
                        caption=message,
                        reply_markup=markup,
                    )
            else:
                await update.message.reply_text(
                    message,
                    reply_markup=markup,
                )

        except Exception as error:
            print("Welcome message error:", error)


# =========================================================
# CHANNEL MEMBERSHIP VERIFICATION
# =========================================================

async def verify_member(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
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

        chat = await context.bot.get_chat(chat_id)

        await context.bot.restrict_chat_member(
            chat_id=chat_id,
            user_id=target_id,
            permissions=chat.permissions or permissions(True),
        )

        await query.answer("✅ ተረጋግጧል!")

        await query.message.reply_text(
            "🎉 እንኳን ደስ አለህ!\n\n"
            "✅ የChannel አባልነትህ ተረጋግጧል።\n"
            "💬 አሁን በHUSS VIBE Group መጻፍ ትችላለህ!\n\n"
            "👑 WELCOME TO HUSS VIBE!"
        )

        await query.edit_message_reply_markup(
            reply_markup=None,
        )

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
Reply in the same language the user uses.
You can communicate in Amharic and English.
Use simple, friendly and understandable language.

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

        answer = response.text

        if answer and answer.strip():
            return answer.strip()

        return (
            "ይቅርታ፣ መልስ ማግኘት አልቻልኩም። "
            "እንደገና ጠይቀኝ።"
        )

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
            "ከዚያ በTelegram @Hussvibe አግኘኝ። "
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

async def answer_work_questions(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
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

async def handle_voice(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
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
            output_path = os.path.join(temp_dir, "reply.wav")
            telegram_voice_path = os.path.join(
                temp_dir,
                "reply.ogg",
            )

            await voice_file.download_to_drive(input_path)

            with open(input_path, "rb") as audio_file:
                audio_bytes = audio_file.read()

            audio_part = types.Part.from_bytes(
                data=audio_bytes,
                mime_type="audio/ogg",
            )

            transcription_response = await gemini_request(
                lambda: GEMINI_CLIENT.aio.models.generate_content(
                    model=GEMINI_MODEL,
                    contents=[
                        (
                            "Transcribe the spoken audio exactly "
                            "in the language spoken. Do not answer "
                            "the question. Do not explain or summarize. "
                            "Return only the transcription."
                        ),
                        audio_part,
                    ],
                )
            )

            transcript = transcription_response.text

            if not transcript or not transcript.strip():
                await update.message.reply_text(
                    "ይቅርታ፣ ድምፅህን መረዳት አልቻልኩም። "
                    "እባክህ እንደገና ላክ።"
                )
                return

            transcript = transcript.strip()
            print("Voice transcription:", transcript)

            answer = get_work_answer(transcript)

            if answer is None:
                answer = await ask_gemini(transcript)

            if not answer or not answer.strip():
                await update.message.reply_text(
                    "ይቅርታ፣ መልስ ማዘጋጀት አልቻልኩም።"
                )
                return

            tts_response = await gemini_request(
                lambda: GEMINI_CLIENT.aio.models.generate_content(
                    model=AUDIO_MODEL,
                    contents=answer,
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
                for part in (
                    tts_response.candidates[0].content.parts
                ):
                    if part.inline_data and part.inline_data.data:
                        audio_data = part.inline_data.data
                        break

            if not audio_data:
                raise RuntimeError(
                    "Gemini did not return audio data"
                )

            with open(output_path, "wb") as audio_file:
                audio_file.write(audio_data)

            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

            conversion = subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-i", output_path,
                    "-c:a", "libopus",
                    "-b:a", "32k",
                    "-ac", "1",
                    "-ar", "48000",
                    "-f", "ogg",
                    telegram_voice_path,
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )

            if (
                conversion.returncode == 0
                and os.path.exists(telegram_voice_path)
            ):
                with open(telegram_voice_path, "rb") as voice:
                    await update.message.reply_voice(
                        voice=voice,
                        caption="🎙️ HUSS VIBE Assistant",
                    )

            else:
                print(
                    "OPUS conversion failed:",
                    conversion.stderr[-1000:],
                )

                with open(output_path, "rb") as audio:
                    await update.message.reply_audio(
                        audio=audio,
                        caption=(
                            "🎙️ HUSS VIBE Assistant "
                            "(Audio reply)"
                        ),
                    )

    except Exception as error:
        print("Voice processing error:", error)

        try:
            await update.message.reply_text(
                "⚠️ የድምፅ መልስ ማዘጋጀት ላይ ችግር ተፈጥሯል። "
                "እባክህ እንደገና ሞክር።"
            )
        except Exception as reply_error:
            print("Voice error reply failed:", reply_error)


# =========================================================
# START COMMAND
# =========================================================

async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not update.message:
        return

    await update.message.reply_text(
        "👑 እንኳን ወደ HUSS VIBE Assistant Bot "
        "በደህና መጣህ!\n\n"
        "ስለ Tello፣ ምዝገባ፣ Tasks፣ ስራ መጀመር "
        "ወይም ሌላ ጥያቄ ጠይቀኝ።\n\n"
        "🤖 አሁን Gemini AI የሚያግዘኝ ስለሆነ "
        "ሌሎች አጠቃላይ ጥያቄዎችንም መጠየቅ ትችላለህ።",
        reply_markup=work_keyboard(),
    )


# =========================================================
# ERROR HANDLER
# =========================================================

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE,
):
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

    app = (
        Application.builder()
        .token(TOKEN)
        .connect_timeout(30)
        .read_timeout(30)
        .write_timeout(30)
        .pool_timeout(30)
        .build()
    )

    # Commands
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("id", get_ids))

    # Welcome and channel verification
    app.add_handler(
        MessageHandler(
            filters.StatusUpdate.NEW_CHAT_MEMBERS,
            welcome,
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            verify_member,
            pattern=r"^verify:\d+$",
        )
    )

    # Owner private messages are copied to the group.
    # This handler must come before voice and text handlers.
    app.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE
            & filters.User(user_id=OWNER_ID)
            & ~filters.COMMAND,
            admin_broadcast,
        )
    )

    # Voice messages
    app.add_handler(
        MessageHandler(
            filters.VOICE,
            handle_voice,
        )
    )

    # Text messages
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

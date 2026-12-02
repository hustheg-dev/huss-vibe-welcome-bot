import os
from pathlib import Path

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ChatPermissions
)
from telegram.ext import (
    Application,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters
)

TOKEN = os.environ.get("BOT_TOKEN")

CHANNEL = "@Hussvibe01"
CHANNEL_LINK = "https://t.me/Hussvibe01"

IMAGE = Path(__file__).resolve().parent / "file_0000000030b48243bb3498f60ee6c4eb.png"

WELCOME = """
🎉 እንኳን ወደ HUSS VIBE COMMUNITY በደህና መጣህ!

👋 ሰላም {name}!

❓ ሥራ ፈልገህ አላገኘህም?
❓ በኢንተርኔት ገቢ ማግኘት ትፈልጋለህ ግን ከየት እንደምትጀምር አታውቅም?
❓ አዳዲስ እድሎችን ለማግኘት ፍላጎት አለህ ግን ትክክለኛ መመሪያ አጥተሃል?

አንተ ብቻህን አይደለህም!

🚀 HUSS VIBE የተፈጠረው እንደ አንተ አዳዲስ እድሎችን ለሚፈልጉ ሰዎች መማሪያ፣ የሥራ መረጃና የልምድ መለዋወጫ ቦታ እንዲሆን ነው።

💡 እዚህ የምናደርገው፦
✅ የመስመር ላይ የሥራ እድሎችን እንጋራለን።
✅ እንዴት መጀመር እንደሚቻል እንማማራለን።
✅ ችግሮችን እንወያያለን፣ መፍትሄዎችንም እንፈልጋለን።
✅ እርስ በርስ እንረዳዳለን።

⚠️ እውነቱን እንናገር!
በውሸት የተረጋገጠ ገቢ ወይም ፈጣን ሀብት ብለን ቃል አንገባም። እዚህ የምንሰጠው እውነተኛ መረጃ፣ ትክክለኛ አቅጣጫና የመማር እድል ነው። እንማራለን፣ እንሞክራለን፣ በትጋትም እንሻሻላለን።

🔥 እድልን መጠበቅ ብቻ አይበቃም፤ ለመጠቀም መዘጋጀትም ያስፈልጋል!

❤️ ወደ ቤተሰባችን በደህና መጣህ!

HUSS VIBE — Learn. Work. Grow.
"""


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
        can_add_web_page_previews=allowed
    )


async def welcome(update: Update, context: ContextTypes.DEFAULT_TYPE):
    for member in update.message.new_chat_members:
        if member.is_bot:
            continue

        chat_id = update.effective_chat.id

        # Temporarily restrict the new member
        try:
            await context.bot.restrict_chat_member(
                chat_id=chat_id,
                user_id=member.id,
                permissions=permissions(False)
            )
        except Exception as e:
            print("Restriction error:", e)
            continue

        keyboard = [
            [
                InlineKeyboardButton(
                    "📢 JOIN HUSS VIBE CHANNEL",
                    url=CHANNEL_LINK
                )
            ],
            [
                InlineKeyboardButton(
                    "✅ I've Joined",
                    callback_data=f"verify:{member.id}"
                )
            ]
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

        if IMAGE.exists():
            with IMAGE.open("rb") as photo:
                await update.message.reply_photo(
                    photo=photo,
                    caption=message,
                    reply_markup=markup
                )
        else:
            await update.message.reply_text(
                message,
                reply_markup=markup
            )


async def verify_member(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    query = update.callback_query
    await query.answer()

    try:
        target_id = int(query.data.split(":")[1])
    except (ValueError, IndexError):
        return

    if query.from_user.id != target_id:
        await query.answer(
            "ይህ ማረጋገጫ ለሌላ አባል ነው።",
            show_alert=True
        )
        return

    chat_id = query.message.chat.id

    try:
        member = await context.bot.get_chat_member(
            chat_id=CHANNEL,
            user_id=target_id
        )

        if member.status not in ("member", "administrator", "creator"):
            if not (member.status == "restricted" and member.is_member):
                await query.answer(
                    "❌ እባክዎ Channel መጀመሪያ Join ያድርጉ!",
                    show_alert=True
                )
                return

        await context.bot.restrict_chat_member(
            chat_id=chat_id,
            user_id=target_id,
            permissions=permissions(True)
        )

        await query.message.reply_text(
            "🎉 እንኳን ደስ አለህ!\n\n"
            "✅ የChannel አባልነትህ ተረጋግጧል።\n"
            "💬 አሁን በHUSS VIBE Group መጻፍ ትችላለህ!\n\n"
            "👑 WELCOME TO HUSS VIBE!"
        )

        await query.edit_message_reply_markup(
            reply_markup=None
        )

    except Exception as e:
        print("Verification error:", e)
        await query.answer(
            "⚠️ ማረጋገጥ አልተሳካም። እባክዎ እንደገና ይሞክሩ።",
            show_alert=True
        )


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is missing")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(
        MessageHandler(
            filters.StatusUpdate.NEW_CHAT_MEMBERS,
            welcome
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            verify_member,
            pattern=r"^verify:\d+$"
        )
    )

    print("HUSS VIBE Welcome Bot is running...")
    app.run_polling()


if __name__ == "__main__":
    main()
    

import os
from pathlib import Path
from telegram import Update
from telegram.ext import (
    Application,
    MessageHandler,
    ContextTypes,
    filters
)

TOKEN = os.environ.get("BOT_TOKEN")
IMAGE = Path(__file__).resolve().parent / "file_0000000030b48243bb3498f60ee6c4eb.png"
WELCOME = """
👋 እንኳን ወደ HUSS VIBE Community በደህና መጡ! ❤️

🌐 እዚህ ስለ Online Work፣ Digital Skills፣ AI Tools እና የኢንተርኔት የስራ እድሎች እንማራለን።

🤝 እውቀትን እንለዋወጥ፣ እርስ በርስ እንረዳዳ።

⚠️ ያልተረጋገጡ የገቢ ተስፋዎችን አንስጥ።

🚀 Learn • Share • Grow

Enjoy your stay!
"""


async def welcome(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    print("NEW MEMBER EVENT RECEIVED!")

    for member in update.message.new_chat_members:
        if member.is_bot:
            continue

        message = WELCOME.replace(
            "Welcome",
            f"Welcome {member.first_name}"
        )

        if IMAGE.exists():
            with IMAGE.open("rb") as photo:
                await update.message.reply_photo(
                    photo=photo,
                    caption=message
                )
        else:
            await update.message.reply_text(message)
            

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

    print("HUSS VIBE Welcome Bot is running...")
    app.run_polling()

if __name__ == "__main__":
    main()

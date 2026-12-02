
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


async def welcome(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    print("NEW MEMBER EVENT RECEIVED!")

    for member in update.message.new_chat_members:
        if member.is_bot:
            continue

        message = WELCOME.format(
            name=member.first_name or "Friend"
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
    

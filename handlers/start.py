from pyrogram import Client, filters
from pyrogram.types import Message
from config import OWNER_ID

@Client.on_message(filters.command("start") & filters.user(OWNER_ID))
async def start_cmd(client: Client, message: Message):
    text = (
        "👋 **Welcome to Video Merger Bot!**\n\n"
        "I can merge your pre-set intro to any video instantly with perfect matching.\n\n"
        "**Available Commands:**\n"
        "🔹 /setintro - Reply to a video to set as intro\n"
        "🔹 /viewintro - See your current intro\n"
        "🔹 /delintro - Delete current intro\n"
        "🔹 /speedtest - Check server internet speed\n"
        "🔹 /help - Detailed usage guide"
    )
    await message.reply_text(text)

@Client.on_message(filters.command("help") & filters.user(OWNER_ID))
async def help_cmd(client: Client, message: Message):
    text = (
        "🛠 **How to use the Bot:**\n\n"
        "1️⃣ **Set Intro:** Send the intro video to this chat, then reply to that video with `/setintro`.\n"
        "2️⃣ **Merge Video:** Simply send any video you want to merge. The bot will automatically add your intro at the beginning.\n"
        "3️⃣ **Queue:** If you send multiple videos, they will be processed one-by-one.\n\n"
        "🚀 **Features:**\n"
        "• Smart matching: Auto-matches resolution, FPS, and codecs.\n"
        "• High speed: Uses lossless merging for standard formats.\n"
        "• Custom Thumbnail: Automatically uses the original video's thumbnail.\n\n"
        "💡 *Use /speedtest to see if the server network is fast enough.*"
    )
    await message.reply_text(text)
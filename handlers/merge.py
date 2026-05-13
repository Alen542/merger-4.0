import re
import uuid
from pyrogram import Client, filters
from pyrogram.types import Message
from config import OWNER_ID
from core.storage import load_intro, get_thumb
from core.queue_manager import task_queue

GDRIVE_REGEX = r"(https?://)?(drive\.google\.com|docs\.google\.com)/[^\s]+"

@Client.on_message((filters.video | (filters.text & ~filters.regex(r"^/"))) & filters.user(OWNER_ID))
async def handle_main_video(client: Client, message: Message):
    # Check for GDrive link if text
    gdrive_link = None
    if message.text:
        match = re.search(GDRIVE_REGEX, message.text)
        if match:
            gdrive_link = match.group(0)
        else:
            return # Ignore other text

    intro_data = load_intro()
    
    if not intro_data:
        await message.reply_text("⚠️ Please set an intro first using /setintro")
        return

    # logic fix: capturing thumb_id right now!
    active_thumb = get_thumb()

    # Queue position
    position = task_queue.qsize() + 1
    status_msg = await message.reply_text(f"📥 Added to queue. Position: #{position}\n⏳ Waiting for processing...")
    
    task_id = str(uuid.uuid4())
    
    task = {
        "task_id": task_id,
        "user_id": message.from_user.id,
        "chat_id": message.chat.id,
        "main_video_message": message,
        "gdrive_link": gdrive_link,
        "status_message": status_msg,
        "thumb_id": active_thumb
    }
    
    # Add to queue
    await task_queue.put(task)

import asyncio
import os
import shutil
import time
import re
import aiohttp
from pyrogram import Client
from pyrogram.types import Message
from core.storage import (
    load_intro, get_thumb, get_replacements, get_prefixes
)
from core.ffmpeg_utils import merge_videos, get_video_properties

# Global Queue
task_queue = asyncio.Queue()

def humanbytes(size):
    if not size:
        return "0 B"
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size < 1024:
            return f"{size:.2f} {unit}"
        size /= 1024
    return f"{size:.2f} PB"

def time_formatter(seconds: int) -> str:
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    tmp = (
        ((str(days) + "d, ") if days else "")
        + ((str(hours) + "h, ") if hours else "")
        + ((str(minutes) + "m, ") if minutes else "")
        + ((str(seconds) + "s, ") if seconds else "")
    )
    return tmp[:-2] if tmp.endswith(", ") else tmp

def apply_naming_rules(caption: str) -> str:
    if not caption:
        return ""
    
    # 1. Remove Prefixes
    prefixes = get_prefixes()
    for p in prefixes:
        if caption.startswith(p):
            caption = caption[len(p):].strip()
    
    # 2. Apply Replacements
    replaces = get_replacements()
    for old, new in replaces.items():
        caption = caption.replace(old, new)
    
    return caption

async def download_gdrive(url: str, dest: str, status_msg: Message, start_time: float):
    """Robust GDrive downloader that handles large file confirmation."""
    async with aiohttp.ClientSession() as session:
        # Extract ID
        file_id = ""
        if "id=" in url:
            file_id = url.split("id=")[1].split("&")[0]
        elif "d/" in url:
            file_id = url.split("d/")[1].split("/")[0]
        
        if not file_id:
            raise Exception("Invalid GDrive URL")

        download_url = f"https://drive.google.com/uc?export=download&id={file_id}"
        
        async with session.get(download_url) as response:
            # Handle confirmation page for large files
            if "confirm=" in str(response.url):
                confirm_token = str(response.url).split("confirm=")[1].split("&")[0]
                download_url += f"&confirm={confirm_token}"
                async with session.get(download_url) as response:
                    return await _save_file(response, dest, status_msg, start_time)
            else:
                return await _save_file(response, dest, status_msg, start_time)

async def _save_file(response, dest, status_msg, start_time):
    total_size = int(response.headers.get("Content-Length", 0))
    current_size = 0
    with open(dest, "wb") as f:
        async for chunk in response.content.iter_chunked(1024 * 1024):
            if chunk:
                f.write(chunk)
                current_size += len(chunk)
                if total_size > 0:
                    await progress_callback(current_size, total_size, status_msg, "⏳ Downloading from GDrive...", start_time)
    return dest

async def progress_callback(current, total, status_msg: Message, text: str, start_time: float):
    now = time.time()
    diff = now - start_time
    if diff < 1:
        return

    if current == total or round(diff % 4.0) == 0:
        percentage = current * 100 / total
        speed = current / diff
        elapsed_time = round(diff)
        eta = round((total - current) / speed)
        
        # Visual Bar
        bar_length = 10
        filled_length = int(bar_length * current // (total if total > 0 else 1))
        bar = "█" * filled_length + "░" * (bar_length - filled_length)

        progress_str = (
            f"**{text}**\n\n"
            f"┌ {bar} {percentage:.1f}%\n"
            f"├ **Size:** {humanbytes(current)} / {humanbytes(total) if total > 0 else 'Unknown'}\n"
            f"├ **Speed:** {humanbytes(speed)}/s\n"
            f"└ **ETA:** {time_formatter(eta) if eta > 0 else '0s'}"
        )
        
        try:
            await status_msg.edit_text(progress_str)
        except Exception:
            pass

async def worker_loop(client: Client):
    if os.path.exists("downloads"):
        shutil.rmtree("downloads", ignore_errors=True)
    
    while True:
        task = await task_queue.get()
        task_id = task["task_id"]
        main_msg: Message = task["main_video_message"]
        gdrive_link = task.get("gdrive_link")
        status_msg: Message = task["status_message"]
        thumb_id = task["thumb_id"]
        
        work_dir = os.path.join("downloads", task_id)
        os.makedirs(work_dir, exist_ok=True)
        
        try:
            intro_data = load_intro()
            if not intro_data:
                await status_msg.edit_text("❌ Error: Intro video not found.")
                continue

            # 1. Download Intro
            start_time = time.time()
            intro_path = await client.download_media(
                intro_data["file_id"], 
                file_name=os.path.join(work_dir, "intro.mp4"),
                progress=progress_callback,
                progress_args=(status_msg, "⏳ Downloading intro...", start_time)
            )

            # 2. Download Main Video
            start_time = time.time()
            if gdrive_link:
                main_path = os.path.join(work_dir, "main.mp4")
                await download_gdrive(gdrive_link, main_path, status_msg, start_time)
                # For GDrive, we don't have a caption from the video message if it was just a link
                # But wait, if the user sent a link with a caption? 
                # Message text might be just the link or link with text.
                original_caption = main_msg.caption or main_msg.text or "merged_video.mp4"
            else:
                main_path = await client.download_media(
                    main_msg, 
                    file_name=os.path.join(work_dir, "main.mp4"),
                    progress=progress_callback,
                    progress_args=(status_msg, "⏳ Downloading main video...", start_time)
                )
                original_caption = main_msg.caption or main_msg.video.file_name or "merged_video.mp4"

            # Process Caption/Filename
            final_caption = apply_naming_rules(original_caption)
            if not final_caption.lower().endswith(".mp4"):
                final_filename = final_caption + ".mp4"
            else:
                final_filename = final_caption

            # 3. Download Thumbnail
            thumb_path = None
            if thumb_id:
                thumb_path = await client.download_media(
                    thumb_id, 
                    file_name=os.path.join(work_dir, "thumb.jpg")
                )

            # 4. Merge
            await status_msg.edit_text("🔄 Matching intro & Merging videos...")
            output_path = os.path.join(work_dir, final_filename)
            await merge_videos(intro_path, main_path, output_path, work_dir)

            # 5. Properties check
            await status_msg.edit_text("⏱️ Finalizing...")
            final_props = await get_video_properties(output_path)
            duration = final_props['duration']
            width = final_props['width']
            height = final_props['height']

            # 6. Upload
            start_time = time.time()
            await main_msg.reply_video(
                video=output_path,
                caption=final_caption,
                duration=duration,
                width=width,
                height=height,
                thumb=thumb_path,
                supports_streaming=True,
                progress=progress_callback,
                progress_args=(status_msg, "📤 Uploading merged video...", start_time)
            )
            
            await status_msg.edit_text("✅ Done! Video merged successfully.")

        except Exception as e:
            print(f"Task Error: {e}")
            import traceback
            traceback.print_exc()
            await status_msg.edit_text(f"❌ Merge failed. Error: {str(e)[:100]}...")

        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
            task_queue.task_done()
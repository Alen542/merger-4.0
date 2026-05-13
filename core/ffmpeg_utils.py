import asyncio
import os
import json
import shutil
from config import DEBUG_MODE

# System FFmpeg ebong FFprobe use korbe (Jekono VPS-er jonno universal)
FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"

async def _run_cmd(cmd: str):
    """Run shell command asynchronously and handle errors."""
    if DEBUG_MODE:
        print(f"\n[DEBUG] Running Command: {cmd}")

    # On Windows/Linux, handle subprocess shell
    proc = await asyncio.create_subprocess_shell(
        cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )
    stdout, stderr = await proc.communicate()

    out = stdout.decode(errors='ignore').strip()
    err = stderr.decode(errors='ignore').strip()

    if DEBUG_MODE:
        if out: print(f"[DEBUG STDOUT]\n{out}")
        if err: print(f"[DEBUG STDERR]\n{err}")

    if proc.returncode != 0:
        raise Exception(f"FFmpeg error (code {proc.returncode}): {err[:100]}")
    return out

async def get_video_properties(file_path: str):
    """Extract duration, width, height, fps, codecs, pix_fmt, and audio channels using ffprobe."""
    # Check if ffprobe exists
    if not shutil.which(FFPROBE):
        raise Exception("FFprobe not found on your system! Please install FFmpeg/FFprobe (sudo apt install ffmpeg).")

    # Wrap paths in quotes to handle spaces
    cmd = (
        f'{FFPROBE} -v quiet -print_format json -show_streams -show_format "{file_path}"'
    )

    stdout = await _run_cmd(cmd)

    if not stdout:
        raise Exception("FFprobe returned empty output. The file might be corrupted or inaccessible.")

    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as e:
        raise Exception(f"Failed to parse video info: {str(e)}")

    v_stream = next((s for s in data['streams'] if s['codec_type'] == 'video'), None)
    a_stream = next((s for s in data['streams'] if s['codec_type'] == 'audio'), None)

    if not v_stream:
        raise Exception("No video stream found in the file.")

    # Basic properties
    duration = int(float(data['format'].get('duration', 0)))
    width = int(v_stream.get('width', 1280))
    height = int(v_stream.get('height', 720))

    # FPS calculation
    fps_eval = v_stream.get('avg_frame_rate', '30/1')
    if '/' in fps_eval:
        try:
            num, den = map(int, fps_eval.split('/'))
            fps = num / den if den != 0 else 30.0
        except:
            fps = 30.0
    else:
        fps = float(fps_eval)

    # Advanced properties for perfect matching
    v_codec = v_stream.get('codec_name', 'h264')
    pix_fmt = v_stream.get('pix_fmt', 'yuv420p')
    a_codec = a_stream.get('codec_name', 'aac') if a_stream else 'aac'
    ar = int(a_stream.get('sample_rate', 48000)) if a_stream else 48000
    ac = int(a_stream.get('channels', 2)) if a_stream else 2

    return {
        "duration": duration,
        "width": width,
        "height": height,
        "fps": fps,
        "v_codec": v_codec,
        "pix_fmt": pix_fmt,
        "a_codec": a_codec,
        "ar": ar,
        "ac": ac
    }

async def merge_videos(intro_path: str, main_path: str, output_path: str, work_dir: str) -> bool:
    """Match Intro to Main Video properties perfectly, then merge."""

    props = await get_video_properties(main_path)
    w, h = props['width'], props['height']
    fps = props['fps']
    v_codec = props['v_codec']
    pix_fmt = props['pix_fmt']
    a_codec = props['a_codec']
    ar = props['ar']
    ac = props['ac']

    w = w if w % 2 == 0 else w + 1
    h = h if h % 2 == 0 else h + 1

    matched_intro = os.path.join(work_dir, "matched_intro.mp4")
    vf_scale = f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"

    # Encoders
    v_encoder = "libx264"
    if v_codec == "hevc":
        v_encoder = "libx265"
    elif v_codec == "vp9":
        v_encoder = "libvpx-vp9"

    a_encoder = "aac"
    if a_codec == "opus":
        a_encoder = "libopus"
    elif a_codec == "mp3":
        a_encoder = "libmp3lame"

    # Re-encode Intro
    cmd_match = (
        f'{FFMPEG} -i "{intro_path}" '
        f'-vf "{vf_scale}" -pix_fmt {pix_fmt} -r {fps} -c:v {v_encoder} -preset superfast '
        f'-c:a {a_encoder} -ar {ar} -ac {ac} "{matched_intro}" -y'
    )
    await _run_cmd(cmd_match)

    # Concat Logic
    if v_codec in ["h264", "hevc"]:
        intro_ts = os.path.join(work_dir, "intro.ts")
        main_ts = os.path.join(work_dir, "main.ts")
        bsf = "h264_mp4toannexb" if v_codec == "h264" else "hevc_mp4toannexb"

        await _run_cmd(f'{FFMPEG} -i "{matched_intro}" -c copy -bsf:v {bsf} -f mpegts "{intro_ts}" -y')
        await _run_cmd(f'{FFMPEG} -i "{main_path}" -c copy -bsf:v {bsf} -f mpegts "{main_ts}" -y')

        concat_str = f"concat:{intro_ts}|{main_ts}"
        cmd_merge = f'{FFMPEG} -i "{concat_str}" -c copy -movflags +faststart "{output_path}" -y'
        await _run_cmd(cmd_merge)

    else:
        # Fallback for other formats
        intro_ts = os.path.join(work_dir, "intro.ts")
        main_ts = os.path.join(work_dir, "main.ts")

        await _run_cmd(f'{FFMPEG} -i "{matched_intro}" -c:v libx264 -c:a aac -bsf:v h264_mp4toannexb -f mpegts "{intro_ts}" -y')
        await _run_cmd(f'{FFMPEG} -i "{main_path}" -c:v libx264 -c:a aac -bsf:v h264_mp4toannexb -f mpegts "{main_ts}" -y')

        concat_str = f"concat:{intro_ts}|{main_ts}"
        cmd_merge = f'{FFMPEG} -i "{concat_str}" -c copy -movflags +faststart "{output_path}" -y'
        await _run_cmd(cmd_merge)

    return True

import os
import time
import subprocess
import threading
from pathlib import Path

from playlist import make_cycle

FFMPEG = os.getenv("FFMPEG", "ffmpeg")

SEGMENT_LENGTH = 6
PLAYLIST_SIZE = 8
MAX_RETRIES = 3

VIDEO_WIDTH = 1280
VIDEO_HEIGHT = 720

VIDEO_BITRATE = "1800k"
AUDIO_BITRATE = "128k"


def ffmpeg_command(url, output_dir):
    playlist_path = output_dir / "stream.m3u8"
    segment_path = output_dir / "segment_%09d.ts"

    return [
        FFMPEG,
        "-hide_banner",
        "-loglevel", "warning",
        "-nostdin",
        "-y",

        "-reconnect", "1",
        "-reconnect_streamed", "1",
        "-reconnect_delay_max", "5",
        "-rw_timeout", "20000000",
        "-re",
        "-i", url,

        "-map", "0:v:0",
        "-map", "0:a:0?",

        "-vf",
        (
            "scale=1280:720:"
            "force_original_aspect_ratio=decrease,"
            "pad=1280:720:(ow-iw)/2:(oh-ih)/2,"
            "setsar=1,fps=30"
        ),

        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-tune", "zerolatency",
        "-profile:v", "main",
        "-pix_fmt", "yuv420p",
        "-r", "30",
        "-g", "180",
        "-keyint_min", "180",
        "-sc_threshold", "0",
        "-b:v", VIDEO_BITRATE,
        "-maxrate", "2200k",
        "-bufsize", "3600k",

        "-c:a", "aac",
        "-b:a", AUDIO_BITRATE,
        "-ac", "2",
        "-ar", "48000",

        "-f", "hls",
        "-hls_time", str(SEGMENT_LENGTH),
        "-hls_list_size", str(PLAYLIST_SIZE),

        "-hls_flags",
        (
            "append_list+delete_segments+omit_endlist+"
            "discont_start+program_date_time+independent_segments"
        ),

        "-hls_segment_filename", str(segment_path),
        str(playlist_path)
    ]


def clear_old_files(output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)

    for file in output_dir.iterdir():
        if file.is_file():
            file.unlink()


def run_video(item, output_dir):
    command = ffmpeg_command(item["url"], output_dir)

    try:
        result = subprocess.run(
            command,
            check=False
        )
        return result.returncode == 0

    except Exception as error:
        print(f"FFmpeg error: {error}", flush=True)
        return False


def broadcaster(output_dir, update_status):
    previous_last_song = None

    output_dir = Path(output_dir)
    clear_old_files(output_dir)

    print("MTV Afterlife 90s broadcaster started.", flush=True)

    while True:
        schedule = make_cycle(previous_last_song)

        print("New randomized song cycle created.", flush=True)

        for item in schedule:
            title = item["title"]
            kind = item["kind"]

            update_status({
                "state": "playing",
                "kind": kind,
                "title": title,
                "started_at": time.time()
            })

            print(
                f"Now playing: {kind} - {title}",
                flush=True
            )

            success = False

            for attempt in range(1, MAX_RETRIES + 1):
                print(
                    f"Attempt {attempt}/{MAX_RETRIES}",
                    flush=True
                )

                if run_video(item, output_dir):
                    success = True
                    break

                print(
                    f"Playback failed: {title}",
                    flush=True
                )

                time.sleep(3)

            if not success:
                print(
                    f"Skipping unavailable video: {title}",
                    flush=True
                )

                update_status({
                    "state": "error",
                    "kind": kind,
                    "title": title,
                    "started_at": time.time()
                })

                continue

            if kind == "song":
                previous_last_song = item["id"]

            time.sleep(0.5)

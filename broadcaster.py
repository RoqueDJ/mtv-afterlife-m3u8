
import os
import time
import json
import subprocess
from pathlib import Path

from playlist import make_cycle

FFMPEG = os.getenv("FFMPEG", "ffmpeg")
FFPROBE = os.getenv("FFPROBE", "ffprobe")

SEGMENT_LENGTH = 6
PLAYLIST_SIZE = 8
MAX_RETRIES = 3

VIDEO_BITRATE = "1800k"
AUDIO_BITRATE = "128k"

PROBE_TIMEOUT = 30


def probe_media(url):
    """Detect video and audio codecs."""

    command = [
        FFPROBE,
        "-v", "error",
        "-rw_timeout", "20000000",
        "-show_entries",
        "stream=codec_type,codec_name",
        "-of", "json",
        url
    ]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=PROBE_TIMEOUT,
            check=True
        )

        data = json.loads(result.stdout)

        video_codec = None
        audio_codec = None

        for stream in data.get("streams", []):
            if stream.get("codec_type") == "video":
                video_codec = stream.get("codec_name")

            elif stream.get("codec_type") == "audio":
                audio_codec = stream.get("codec_name")

        return video_codec, audio_codec

    except Exception as error:
        print(
            f"Codec detection failed: {error}",
            flush=True
        )
        return None, None


def ffmpeg_command(url, output_dir, mode="copy"):
    playlist_path = output_dir / "stream.m3u8"

    # Give every FFmpeg process unique segment filenames.
    unique_id = time.time_ns()
    segment_path = (
        output_dir / f"segment_{unique_id}_%09d.ts"
    )

    command = [
        FFMPEG,
        "-hide_banner",
        "-loglevel", "warning",
        "-nostdin",
        "-y",

        # Network recovery.
        "-reconnect", "1",
        "-reconnect_streamed", "1",
        "-reconnect_delay_max", "5",
        "-rw_timeout", "20000000",

        # Generate missing presentation timestamps.
        "-fflags", "+genpts",

        "-re",
        "-i", url,

        "-map", "0:v:0",
        "-map", "0:a:0?"
    ]

    if mode == "copy":
        command.extend([
            "-c:v", "copy",
            "-c:a", "copy"
        ])

    else:
        command.extend([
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
            "-ar", "48000"
        ])

    command.extend([
        # Normalize negative output timestamps.
        "-avoid_negative_ts", "make_zero",

        "-f", "hls",
        "-hls_time", str(SEGMENT_LENGTH),
        "-hls_list_size", str(PLAYLIST_SIZE),

        # Keep additional old segments available to lagging players.
        "-hls_delete_threshold", "12",

        # Do not advertise independent segments.
        # Write completed files atomically.
        "-hls_flags",
        (
            "append_list+delete_segments+omit_endlist+"
            "discont_start+program_date_time+temp_file"
        ),

        "-hls_segment_filename", str(segment_path),
        str(playlist_path)
    ])

    return command


def clear_old_files(output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)

    for file in output_dir.iterdir():
        if file.is_file():
            file.unlink()


def run_video(item, output_dir):
    url = item["url"]

    video_codec, audio_codec = probe_media(url)

    print(
        f"Detected codecs: video={video_codec}, audio={audio_codec}",
        flush=True
    )

    copy_compatible = (
        video_codec == "h264"
        and audio_codec in ("aac", None)
    )

    modes = (
        ["copy", "encode"]
        if copy_compatible
        else ["encode"]
    )

    for mode in modes:
        print(
            f"Starting {item['title']} using {mode} mode.",
            flush=True
        )

        command = ffmpeg_command(
            url,
            output_dir,
            mode
        )

        try:
            result = subprocess.run(
                command,
                check=False
            )

            if result.returncode == 0:
                return True

            print(
                f"FFmpeg exited with code {result.returncode} "
                f"using {mode} mode.",
                flush=True
            )

        except Exception as error:
            print(
                f"FFmpeg error: {error}",
                flush=True
            )

    return False


def broadcaster(output_dir, update_status):
    previous_last_song = None

    output_dir = Path(output_dir)
    clear_old_files(output_dir)

    print(
        "MTV Afterlife 90s broadcaster started.",
        flush=True
    )

    while True:
        schedule = make_cycle(previous_last_song)

        print(
            "New randomized song cycle created.",
            flush=True
        )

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

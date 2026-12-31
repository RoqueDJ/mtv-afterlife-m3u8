
import os
import time
import json
import math
import shutil
import subprocess
import tempfile

from pathlib import Path

from playlist import make_cycle

FFMPEG = os.getenv("FFMPEG", "ffmpeg")
FFPROBE = os.getenv("FFPROBE", "ffprobe")

SEGMENT_LENGTH = 6
PLAYLIST_SIZE = 8
BUFFER_SEGMENTS = 3
MAX_RETRIES = 3

VIDEO_BITRATE = "1800k"
AUDIO_BITRATE = "128k"

PROBE_TIMEOUT = 30
POLL_INTERVAL = 0.25


def probe_media(url):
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


def ffmpeg_command(url, staging_dir, mode="copy"):
    playlist_path = staging_dir / "staging.m3u8"
    segment_path = staging_dir / "segment_%09d.ts"

    command = [
        FFMPEG,
        "-hide_banner",
        "-loglevel", "warning",
        "-nostdin",
        "-y",

        "-rw_timeout", "20000000",
        "-reconnect", "1",
        "-reconnect_streamed", "1",
        "-reconnect_delay_max", "5",

        "-fflags", "+genpts",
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
        "-avoid_negative_ts", "make_zero",

        "-f", "hls",
        "-hls_time", str(SEGMENT_LENGTH),
        "-hls_list_size", "0",
        "-hls_flags", "temp_file+program_date_time",
        "-hls_segment_filename", str(segment_path),
        str(playlist_path)
    ])

    return command


def read_staging_playlist(playlist_path):
    if not playlist_path.exists():
        return []

    try:
        lines = playlist_path.read_text(
            encoding="utf-8"
        ).splitlines()
    except OSError:
        return []

    segments = []
    duration = None
    discontinuity = False

    for line in lines:
        line = line.strip()

        if line == "#EXT-X-DISCONTINUITY":
            discontinuity = True

        elif line.startswith("#EXTINF:"):
            try:
                duration = float(
                    line.split(":", 1)[1].split(",", 1)[0]
                )
            except ValueError:
                duration = None

        elif line and not line.startswith("#"):
            if duration is not None:
                segments.append({
                    "filename": line,
                    "duration": duration,
                    "discontinuity": discontinuity
                })

                duration = None
                discontinuity = False

    return segments


def write_live_playlist(output_dir, entries, sequence):
    playlist_path = output_dir / "stream.m3u8"
    temp_path = output_dir / "stream.m3u8.tmp"

    max_duration = max(
        [entry["duration"] for entry in entries]
        or [SEGMENT_LENGTH]
    )

    target_duration = max(
        8,
        math.ceil(max_duration)
    )

    lines = [
        "#EXTM3U",
        "#EXT-X-VERSION:3",
        f"#EXT-X-TARGETDURATION:{target_duration}",
        f"#EXT-X-MEDIA-SEQUENCE:{sequence}"
    ]

    for entry in entries:
        if entry["discontinuity"]:
            lines.append("#EXT-X-DISCONTINUITY")

        lines.append(
            f"#EXTINF:{entry['duration']:.6f},"
        )

        lines.append(entry["filename"])

    temp_path.write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8"
    )

    os.replace(temp_path, playlist_path)


def publish_segment(
    source,
    duration,
    output_dir,
    entries,
    sequence,
    first_segment
):
    filename = f"segment_{sequence:09d}.ts"
    destination = output_dir / filename

    shutil.copyfile(source, destination)

    entries.append({
        "filename": filename,
        "duration": duration,
        "discontinuity": first_segment
    })

    while len(entries) > PLAYLIST_SIZE:
        removed = entries.pop(0)
        old_file = output_dir / removed["filename"]

        try:
            old_file.unlink()
        except FileNotFoundError:
            pass

    write_live_playlist(
        output_dir,
        entries,
        max(0, sequence - len(entries) + 1)
    )

    return sequence + 1


def wait_for_segment(playlist_path, index, process):
    while True:
        segments = read_staging_playlist(playlist_path)

        if index < len(segments):
            segment = segments[index]
            segment_path = (
                playlist_path.parent / segment["filename"]
            )

            if segment_path.is_file():
                return segment

        if process.poll() is not None:
            segments = read_staging_playlist(playlist_path)

            if index >= len(segments):
                return None

        time.sleep(POLL_INTERVAL)


def run_video(item, output_dir, entries, sequence):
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

        with tempfile.TemporaryDirectory(
            prefix="mtv-staging-"
        ) as temporary_directory:

            staging_dir = Path(temporary_directory)

            command = ffmpeg_command(
                url,
                staging_dir,
                mode
            )

            process = None

            try:
                process = subprocess.Popen(command)

                playlist_path = staging_dir / "staging.m3u8"

                published = 0
                first_segment = True
                next_sequence = sequence

                # The next allowed publication time.
                next_publish_at = None

                while True:
                    # Always request the next segment in order.
                    segment = wait_for_segment(
                        playlist_path,
                        published,
                        process
                    )

                    if segment is None:
                        break

                    source = (
                        staging_dir / segment["filename"]
                    )

                    source_duration = segment["duration"]

                    # After the initial buffer, maintain
                    # real-time segment publication.
                    if next_publish_at is not None:
                        delay = (
                            next_publish_at - time.monotonic()
                        )

                        if delay > 0:
                            time.sleep(delay)

                    next_sequence = publish_segment(
                        source,
                        source_duration,
                        output_dir,
                        entries,
                        next_sequence,
                        first_segment
                    )

                    first_segment = False
                    published += 1

                    # Once the initial buffer is published,
                    # schedule the next segment using the
                    # duration of the segment just published.
                    next_publish_at = (
                        time.monotonic() + source_duration
                    )

                return_code = process.wait()

                if return_code == 0 and published > 0:
                    return True, next_sequence

                print(
                    f"FFmpeg exited with code {return_code}.",
                    flush=True
                )

            except Exception as error:
                print(
                    f"FFmpeg error: {error}",
                    flush=True
                )

                if process is not None:
                    process.terminate()
                    process.wait()

    return False, sequence


def clear_old_files(output_dir):
    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    for file in output_dir.iterdir():
        if file.is_file():
            file.unlink()


def broadcaster(output_dir, update_status):
    previous_last_song = None

    output_dir = Path(output_dir)
    clear_old_files(output_dir)

    entries = []
    sequence = 0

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

                success, sequence = run_video(
                    item,
                    output_dir,
                    entries,
                    sequence
                )

                if success:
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

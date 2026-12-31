
# MTV Afterlife 90s

24/7 randomized music television channel.

## Features

- Shared live broadcast
- 720p HLS output
- 25-song shuffle bag
- No repeated songs within a cycle
- No repeated song at cycle boundaries
- Random advertisements
- MTV Afterlife bumpers
- Automatic playback retries
- Rolling HLS playlist
- Browser player

## Technology

- Python
- Flask
- FFmpeg
- HLS
- Hostless

## Run

Install FFmpeg and Python dependencies.

```bash
pip install -r requirements.txt
python app.py
```

## Stream

```text
/hls/stream.m3u8
```

## Status

```text
/status
```

## Health

```text
/health
```

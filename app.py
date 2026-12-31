
import os
import threading
from pathlib import Path

from flask import (
    Flask,
    jsonify,
    redirect,
    render_template,
    send_from_directory,
    abort
)

from broadcaster import broadcaster

app = Flask(__name__)

HLS_DIR = Path(
    os.getenv("HLS_DIR", "/tmp/mtv-afterlife-hls")
)

ASSETS_DIR = Path("assets")

status_lock = threading.Lock()

current_status = {
    "state": "starting",
    "kind": None,
    "title": None,
    "started_at": None
}

broadcast_thread = None


def update_status(data):
    with status_lock:
        current_status.update(data)


def get_status():
    with status_lock:
        return current_status.copy()


def start_broadcaster():
    global broadcast_thread

    if (
        broadcast_thread is not None
        and broadcast_thread.is_alive()
    ):
        return

    broadcast_thread = threading.Thread(
        target=broadcaster,
        args=(HLS_DIR, update_status),
        daemon=True,
        name="mtv-afterlife-broadcaster"
    )

    broadcast_thread.start()


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/health")
def health():
    return jsonify({
        "ok": True,
        "broadcaster_running": (
            broadcast_thread is not None
            and broadcast_thread.is_alive()
        ),
        "stream_ready": (
            HLS_DIR / "stream.m3u8"
        ).exists()
    })


@app.route("/status")
def status():
    return jsonify(get_status())


@app.route("/stream.m3u8")
def stream_redirect():
    return redirect("/hls/stream.m3u8", code=302)


@app.route("/hls/<path:filename>")
def hls_files(filename):
    if filename.endswith(".m3u8"):
        mimetype = "application/vnd.apple.mpegurl"
    elif filename.endswith(".ts"):
        mimetype = "video/mp2t"
    else:
        abort(404)

    path = HLS_DIR / filename

    if not path.is_file():
        return (
            jsonify({"error": "Stream is not ready yet"}),
            503,
            {"Retry-After": "5"}
        )

    response = send_from_directory(
        HLS_DIR,
        filename,
        mimetype=mimetype,
        conditional=True
    )

    if filename.endswith(".m3u8"):
        response.headers["Cache-Control"] = (
            "no-store, no-cache, must-revalidate"
        )
    else:
        response.headers["Cache-Control"] = (
            "public, max-age=30"
        )

    return response


@app.route("/assets/<path:filename>")
def assets(filename):
    return send_from_directory(ASSETS_DIR, filename)


start_broadcaster()


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        debug=False,
        use_reloader=False,
        threaded=True
    )

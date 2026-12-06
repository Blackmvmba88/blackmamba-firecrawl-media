import base64
import hashlib
import ipaddress
import json
import math
import mimetypes
import os
import re
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from threading import Lock
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, build_opener, Request
from uuid import uuid4

from flask import Flask, abort, jsonify, request, send_file

app = Flask(__name__, static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 8192
app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost"]
downloads = Path(os.getenv("MEDIA_DOWNLOAD_DIR", Path.home() / "Downloads" / "BlackMamba Media")).expanduser().resolve()
worker = ThreadPoolExecutor(max_workers=2)
jobs = {}
cuts = {}
job_urls = {}
registry_lock = Lock()
suno_lock = Lock()
extensions = {".mp4", ".m4v", ".webm", ".mov", ".mp3", ".m4a", ".ogg", ".oga", ".ogv", ".opus", ".wav", ".flac", ".aac"}
media_extensions = {
    "video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov",
    "video/ogg": ".ogv", "audio/mpeg": ".mp3", "audio/mp4": ".m4a",
    "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/webm": ".webm",
    "audio/ogg": ".ogg", "audio/opus": ".opus", "audio/flac": ".flac",
    "audio/aac": ".aac", "audio/x-m4a": ".m4a",
}
limit = 1024 ** 3


def web_url(value):
    parts = urlsplit(value)
    if parts.scheme not in ("https", "http") or not parts.hostname or parts.username is not None:
        raise ValueError("Pega un enlace público que empiece con https:// o http://.")
    return parts


def public_url(value):
    parts = web_url(value)
    addresses = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
    if any(not ipaddress.ip_address(address[4][0]).is_global for address in addresses):
        raise ValueError("El enlace apunta a una dirección privada.")
    return parts


class PublicRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class MediaSources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("audio", "video", "source"):
            self.urls.extend(attrs[key] for key in ("src", "data-src") if attrs.get(key))
        if tag == "meta" and attrs.get("property") in (
            "og:video", "og:video:url", "og:video:secure_url", "og:audio", "og:audio:url", "og:audio:secure_url"
        ) and attrs.get("content"):
            self.urls.append(attrs["content"])


def candidates(url):
    result = subprocess.run(
        ["npx", "--yes", "firecrawl-cli@1.24.4", "scrape", "--format", "rawHtml,links", "--json", "--", url],
        capture_output=True, text=True, timeout=75,
        env={**os.environ, "FIRECRAWL_NO_ENDPOINT_FEEDBACK": "1"},
    )
    if result.returncode:
        raise RuntimeError("Firecrawl no pudo leer la página. Revisa su sesión y vuelve a pegar el enlace.")
    data = json.loads(result.stdout)
    metadata = data.get("metadata") or {}
    base = metadata.get("url") or url
    parser = MediaSources()
    parser.feed(data.get("rawHtml") or "")
    links = [link for link in data.get("links", []) if Path(urlsplit(link).path).suffix.lower() in extensions]
    urls = dict.fromkeys(urljoin(base, item) for item in parser.urls + links)
    ordered = sorted(urls, key=lambda item: Path(urlsplit(item).path).suffix.lower() != ".mp4")
    return metadata.get("title") or urlsplit(url).hostname, ordered[:12]


def download(url, job_id, job):
    parts = public_url(url)
    opener = build_opener(PublicRedirects())
    with opener.open(Request(url, headers={"User-Agent": "BlackMambaMedia/1.0"}), timeout=25) as response:
        mime = response.headers.get_content_type()
        suffix = Path(urlsplit(response.url).path).suffix.lower()
        if mime in media_extensions:
            suffix = media_extensions[mime]
        elif mime not in ("application/octet-stream", "binary/octet-stream") or suffix not in extensions:
            raise ValueError("La dirección no devolvió un archivo multimedia compatible.")
        total = int(response.headers.get("Content-Length") or 0)
        if total > limit:
            raise ValueError("El archivo supera 1 GB.")
        job.update(state="downloading", total=total, received=0)
        downloads.mkdir(parents=True, exist_ok=True)
        temporary = downloads / (job_id + ".part")
        target = downloads / (job_id + suffix)
        try:
            with temporary.open("wb") as output:
                while chunk := response.read(128 * 1024):
                    job["received"] += len(chunk)
                    if job["received"] > limit:
                        raise ValueError("El archivo supera 1 GB.")
                    output.write(chunk)
            if not job["received"] or (total and job["received"] != total):
                raise ValueError("La descarga llegó incompleta.")
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        job.update(state="done", folder=str(downloads), mime=mime if mime in media_extensions else None, path=target,
                   name=Path(parts.path).stem + suffix if Path(parts.path).suffix else "descarga" + suffix)


def youtube_video(parts):
    host = parts.hostname
    segments = parts.path.strip("/").split("/")
    if host == "youtu.be" and len(segments) == 1:
        video_id = segments[0]
    elif host == "youtube.com" or host.endswith(".youtube.com"):
        if segments == ["watch"]:
            video_id = parse_qs(parts.query).get("v", [""])[0]
        elif len(segments) == 2 and segments[0] in ("shorts", "live", "embed"):
            video_id = segments[1]
        else:
            return None
    else:
        return None
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        return "https://www.youtube.com/watch?v=" + video_id
    return None


def download_youtube(url, job_id, job):
    job["state"] = "extracting"
    downloads.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".youtube-", dir=downloads) as temporary:
        command = [
            "yt-dlp", "--ignore-config", "--no-playlist", "--no-progress",
            "--max-filesize", "1G", "--socket-timeout", "20",
            "--print", "after_move:%(title)j",
            "-o", str(Path(temporary) / "media.%(ext)s"),
        ]
        formats = [
            ["-f", "bv[vcodec^=avc1]+ba[ext=m4a]/b[vcodec^=avc1][ext=mp4]", "--merge-output-format", "mp4"],
            ["-f", "ba/b", "-x", "--audio-format", "mp3"],
        ]
        for options in formats:
            result = subprocess.run(command + options + ["--", url], capture_output=True, text=True, timeout=180)
            if result.returncode:
                for partial in Path(temporary).iterdir():
                    partial.unlink()
                continue
            for suffix, mime in ((".mp4", "video/mp4"), (".mp3", "audio/mpeg")):
                path = Path(temporary) / ("media" + suffix)
                if not path.is_file() or not result.stdout.strip():
                    continue
                size = path.stat().st_size
                if not 0 < size <= limit:
                    raise ValueError("El archivo está vacío o supera 1 GB.")
                title = json.loads(result.stdout.strip().splitlines()[-1])
                target = downloads / (job_id + suffix)
                path.replace(target)
                job.update(state="done", title=title, folder=str(downloads), mime=mime,
                           path=target, name=title + suffix, received=size, total=size)
                return
        raise ValueError("yt-dlp no pudo descargar un formato reproducible de YouTube.")


def run_job(url, job_id):
    job = jobs[job_id]
    try:
        parts = public_url(url)
        if Path(parts.path).suffix.lower() in extensions:
            job["title"] = Path(parts.path).name
            download(url, job_id, job)
            remember_media(job_id, job)
            return
        job["state"] = "resolving"
        youtube = youtube_video(parts)
        try:
            job["title"], urls = candidates(youtube or url)
        except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired):
            if not youtube:
                raise
            urls = []
        for candidate in urls:
            try:
                download(candidate, job_id, job)
                remember_media(job_id, job)
                return
            except (OSError, ValueError):
                continue
        if youtube:
            download_youtube(youtube, job_id, job)
            remember_media(job_id, job)
            return
        raise ValueError("Firecrawl no encontró un archivo público descargable en esta página.")
    except ValueError as error:
        job.update(state="error", error=str(error))
    except subprocess.TimeoutExpired:
        engine = "yt-dlp" if job["state"] == "extracting" else "Firecrawl"
        job.update(state="error", error=f"{engine} tardó demasiado. Vuelve a pegar el enlace.")
    except RuntimeError as error:
        job.update(state="error", error=str(error))
    except FileNotFoundError:
        job.update(state="error", error="Falta yt-dlp o Node.js en el PATH de la aplicación.")
    except OSError:
        job.update(state="error", error="No se pudo conectar con el origen o guardar el archivo.")


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.post("/api/jobs")
def start():
    if request.headers.get("Origin") not in (None, request.host_url.rstrip("/")):
        abort(403)
    data = request.get_json(silent=True)
    url = data.get("url", "").strip() if isinstance(data, dict) and isinstance(data.get("url"), str) else ""
    try:
        web_url(url)
    except ValueError as error:
        return jsonify(error=str(error)), 400
    source = youtube_video(web_url(url)) or url
    with registry_lock:
        job_id = job_urls.get(source)
        if job_id and jobs[job_id]["state"] != "error":
            return jsonify(id=job_id), 202
        for path in downloads.glob("*.json"):
            info = media_info(path)
            if info.get("source") == source and media_job(path.stem):
                return jsonify(id=path.stem), 202
        job_id = uuid4().hex
        job_urls[source] = job_id
        jobs[job_id] = {"state": "queued", "source": source}
        worker.submit(run_job, source, job_id)
    return jsonify(id=job_id), 202


@app.get("/api/jobs/<job_id>")
def status(job_id):
    job = media_job(job_id)
    if job and job.get("state") == "done":
        remember_media(job_id, job)
    if job is None:
        abort(404)
    return jsonify({key: value for key, value in job.copy().items() if key != "path"})


def remember_media(job_id, job):
    path = downloads / (job_id + ".json")
    if not path.exists():
        try:
            with path.open("x") as output:
                json.dump({key: job.get(key) for key in ("name", "title", "source")}, output)
        except OSError:
            pass


def media_info(path):
    try:
        info = json.loads(path.read_text())
        return info if isinstance(info, dict) else {}
    except (ValueError, OSError):
        return {}


@lru_cache(maxsize=128)
def content_hash(path, modified, size):
    digest = hashlib.sha256()
    with path.open("rb") as media:
        while chunk := media.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def fingerprint(path):
    metadata = path.stat()
    return content_hash(path, metadata.st_mtime_ns, metadata.st_size)


def media_job(job_id):
    if job_id in jobs:
        return jobs[job_id]
    if not re.fullmatch(r"[0-9a-f]{32}", job_id) or not downloads.is_dir():
        return None
    for path in downloads.glob(job_id + ".*"):
        if path.suffix not in extensions or not path.is_file():
            continue
        info = media_info(path.with_suffix(".json"))
        label = "Archivo " + job_id[:8]
        return dict(state="done", path=path, mime=mimetypes.guess_type(path)[0],
                    folder=str(downloads), name=info.get("name", label + path.suffix),
                    title=info.get("title") or label)
    return None


@app.get("/api/recent")
def recent():
    paths = (path for path in downloads.glob("*") if path.suffix in extensions)
    latest = sorted(paths, key=lambda path: path.stat().st_mtime, reverse=True)
    unique = {}
    for path in latest:
        if media_job(path.stem):
            unique.setdefault(fingerprint(path), path.stem)
        if len(unique) == 12:
            break
    return jsonify(list(unique.values()))


def split_media(source, count, cut_id):
    cut = cuts[cut_id]
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(source["path"])],
            check=True, capture_output=True, text=True, timeout=20,
        )
        info = json.loads(probe.stdout)
        duration = float(info["format"]["duration"])
        if not math.isfinite(duration) or duration / count < 0.1:
            raise ValueError("El archivo es demasiado corto para esa cantidad de partes.")
        video = next((stream for stream in info["streams"]
                      if stream["codec_type"] == "video" and not stream.get("disposition", {}).get("attached_pic")), None)
        suffix, mime = (".mp4", "video/mp4") if video else (".mp3", "audio/mpeg")
        codecs = (["-map", "0:" + str(video["index"]), "-map", "0:a:0?",
                   "-pix_fmt", "yuv420p", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                   "-c:a", "aac", "-movflags", "+faststart"] if video else
                  ["-map", "0:a:0", "-c:a", "libmp3lame", "-q:a", "2"])
        software = ["-c:v", "libx264", "-preset", "veryfast"] if video else []
        encoder = software
        if video and sys.platform == "darwin":
            encoder = ["-c:v", "h264_videotoolbox", "-allow_sw", "0", "-q:v", "60"]
        folder = cut_folder(cut_id)
        folder.parent.mkdir(parents=True, exist_ok=True)
        parts = []
        with TemporaryDirectory(prefix=".cortes-", dir=downloads) as temporary:
            staging = Path(temporary) / "parts"
            staging.mkdir()
            for index in range(count):
                number = index + 1
                filename = f"parte-{number:02d}{suffix}"
                start = duration * index / count
                end = duration * number / count
                output = staging / filename
                command = ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{start:.6f}", "-i",
                           str(source["path"]), "-t", f"{end - start:.6f}", *codecs]
                try:
                    subprocess.run(command + encoder + [str(output)], check=True, capture_output=True, timeout=600)
                except subprocess.CalledProcessError:
                    if encoder == software:
                        raise
                    output.unlink(missing_ok=True)
                    encoder = software
                    subprocess.run(command + encoder + [str(output)], check=True, capture_output=True, timeout=600)
                parts.append(dict(number=number, start=start, end=end, mime=mime, filename=filename))
                cut["completed"] = number
            result = dict(cut, state="done", parts=parts, folder=str(folder))
            (staging / ".corte.json").write_text(json.dumps(result))
            staging.rename(folder)
        cut.update(result)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        message = str(error) if type(error) is ValueError else "FFmpeg no pudo dividir el archivo."
        cut.update(state="error", error=message)


@app.post("/api/jobs/<job_id>/cuts")
def create_cut(job_id):
    if request.headers.get("Origin") not in (None, request.host_url.rstrip("/")):
        abort(403)
    job = media_job(job_id)
    if not job or job["state"] != "done":
        abort(404)
    data = request.get_json(silent=True)
    count = data.get("count") if isinstance(data, dict) else None
    if type(count) is not int or not 2 <= count <= 24:
        return jsonify(error="Elige entre 2 y 24 partes."), 400
    cut_id = f"{fingerprint(job['path'])}-{count:02d}"
    with registry_lock:
        existing = get_cut(cut_id)
        if existing and existing["state"] != "error":
            return jsonify(id=cut_id), 202
        cuts[cut_id] = dict(state="working", completed=0, count=count)
        worker.submit(split_media, job, count, cut_id)
    return jsonify(id=cut_id), 202


def cut_folder(cut_id):
    fingerprint_value, count = cut_id.split("-")
    return downloads / "Cortes" / fingerprint_value / (count + " partes")


def get_cut(cut_id):
    if not re.fullmatch(r"[a-f0-9]{64}-(0[2-9]|1[0-9]|2[0-4])", cut_id):
        return None
    return cuts.get(cut_id) or media_info(cut_folder(cut_id) / ".corte.json")


@app.get("/api/cuts/<cut_id>")
def cut_status(cut_id):
    cut = get_cut(cut_id)
    if not cut:
        abort(404)
    return jsonify(cut.copy())


@app.get("/cuts/<cut_id>/<int:number>")
def cut_media(cut_id, number):
    cut = get_cut(cut_id) or {}
    if cut.get("state") != "done" or not 1 <= number <= len(cut["parts"]):
        abort(404)
    part = cut["parts"][number - 1]
    return send_file(cut_folder(cut_id) / part["filename"], mimetype=part["mime"],
                     conditional=True, as_attachment="download" in request.args)


@app.post("/api/cuts/<cut_id>/suno")
def prepare_suno(cut_id):
    if request.headers.get("Origin") not in (None, request.host_url.rstrip("/")):
        abort(403)
    cut = get_cut(cut_id)
    if not cut or cut.get("state") != "done":
        abort(404)
    folder = cut_folder(cut_id)
    batch = folder / "Suno"
    try:
        with suno_lock:
            if not batch.is_dir():
                with TemporaryDirectory(prefix=".suno-", dir=folder) as temporary:
                    staging = Path(temporary) / "Suno"
                    staging.mkdir()
                    for part in cut["parts"]:
                        source = folder / part["filename"]
                        output = staging / (source.stem + ".mp3")
                        if source.suffix == ".mp3":
                            os.link(source, output)
                        else:
                            subprocess.run(
                                ["ffmpeg", "-nostdin", "-v", "error", "-i", str(source), "-map", "0:a:0",
                                 "-c:a", "libmp3lame", "-q:a", "2", str(output)],
                                check=True, capture_output=True, timeout=120,
                            )
                    staging.rename(batch)
    except (OSError, subprocess.SubprocessError):
        return jsonify(error="No se pudo preparar el lote. Comprueba que el archivo tenga audio y que FFmpeg funcione."), 422
    safari = False
    if sys.platform == "darwin":
        subprocess.run(["open", str(batch)], check=False, timeout=10)
        script = Path(__file__).with_name("safari_suno.applescript")
        try:
            safari = subprocess.run(["osascript", str(script)], capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.SubprocessError):
            pass
    return jsonify(folder=str(batch), count=len(cut["parts"]), safari=safari)


def send_safari_batch(files):
    root = Path(__file__).resolve().parent
    with TemporaryDirectory(prefix="bm-safari-") as temporary:
        js_file = Path(temporary) / "transfer.js"

        def evaluate(source):
            js_file.write_text(source)
            result = subprocess.run(
                ["osascript", str(root / "safari_transfer.applescript"), str(js_file)],
                capture_output=True, text=True, timeout=12,
            )
            if result.returncode or result.stdout.strip() != "ready":
                raise RuntimeError("Safari no permitió preparar el lote. Revisa que Suno Studio esté abierto y que JavaScript en Eventos Apple esté activo.")

        state = "window.__blackMambaMediaSunoBatch"
        initialize = (root / "suno_drop.js").read_text()
        evaluate(initialize)
        try:
            for path in files:
                with path.open("rb") as clip:
                    while chunk := clip.read(512 * 1024):
                        args = (path.name, mimetypes.guess_type(path)[0], base64.b64encode(chunk).decode("ascii"))
                        evaluate(f"{state}.append(" + ",".join(map(json.dumps, args)) + "); 'ready'")
            evaluate(f"{state}.ready(); 'ready'")
        except (OSError, RuntimeError, subprocess.SubprocessError):
            try:
                evaluate(f"{state}?.close(); 'ready'")
            except (OSError, RuntimeError, subprocess.SubprocessError):
                pass
            raise


@app.post("/api/cuts/<cut_id>/suno-timeline")
def suno_timeline(cut_id):
    if request.headers.get("Origin") not in (None, request.host_url.rstrip("/")):
        abort(403)
    cut = get_cut(cut_id)
    if not cut or cut.get("state") != "done":
        abort(404)
    if sys.platform != "darwin":
        return jsonify(error="El envío a Safari requiere macOS."), 422
    folder = cut_folder(cut_id)
    files = [folder / part["filename"] for part in sorted(cut["parts"], key=lambda part: part["number"])]
    try:
        with suno_lock:
            if sum(path.stat().st_size for path in files) > 100 * 1024 * 1024:
                return jsonify(error="El envío por Safari admite hasta 100 MiB por lote."), 422
            script = Path(__file__).with_name("safari_suno.applescript")
            subprocess.run(["osascript", str(script)], check=True, capture_output=True, timeout=12)
            send_safari_batch(files)
    except RuntimeError as error:
        return jsonify(error=str(error)), 422
    except (OSError, subprocess.SubprocessError):
        return jsonify(error="No se pudo preparar el envío a Safari."), 422
    return jsonify(count=len(files))


@app.get("/media/<job_id>")
def media(job_id):
    job = media_job(job_id) or {}
    if job.get("state") != "done":
        abort(404)
    response = send_file(job["path"], mimetype=job["mime"], conditional=True,
                         as_attachment="download" in request.args, download_name=job["name"])
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("MEDIA_PORT", "8765")))

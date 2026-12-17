"""A fake Tiiny device for contract tests: answers what Tiiny Studio asks the real one, with canned data.
Usage: python fake_tiiny.py [--port N] [--key KEY] [--launch-delay SECONDS]
Or import it: `server, url = fake_tiiny.start()`; `server.state` holds the models, tasks and request log.
Every request is recorded (minus the Authorization header): GET /__requests, POST /__reset (no auth).
POST /__flags {..} switches on test behaviour until the next reset: "fail" {path: [status, message]}, "delay" {path: seconds},
"html" [paths] (answer 200 with a web page instead of JSON, like a login portal or proxy in the way),
"closed_port", "no_music_gateway", "speech_text", "task_polls" N, "task_hold", "fail_stage" name, "rich_texture", "song_tracks",
"disk_free_gb" N (free storage in /api/v1/sys/storage; plenty by default), "no_disk" (sys/storage without its keys),
"old_os" (TiinyOS before 0.1.60: no /upgrade/api/v2, power off at /api/v1/sys/shutdown/, GLM-OCR only on its own port), "allowed_actions" [..] (what
GET /upgrade/api/v2/device lists; power off needs "shutdown"),
"no_language_hint" (speech-to-text refuses a language other than "auto", like Parakeet on 0.1.60),
"locked" (every request answers nginx's 502 page, like a Tiiny after a restart until TiinyOS unlocks it).
"task_flaky" N / "artifact_flaky" N (the next N 3D task polls / artifact fetches answer 502), "ignore_cancel" (a 3D task that
never stops), "image_warmup" N (the next N image requests fail like Qwen-Image just after loading), "cutout_png" (images
come back as RGBA cut-outs), "video_flaky" N / "content_flaky" N (the next N video polls answer 502 / downloads 503),
"video_hold" (a clip renders until it's cancelled), "video_no_room" (clips fail with the NPU's "Weight installation failed"),
"video_grid" (the video model package of 2026-12: ten sizes, each with its own frame counts; any other length fails),
"song_answer_lost" N (a plain-gateway song finishes on the device but its answer never arrives; the request hangs N seconds).
"gateway_garbles" (speech through the gateway comes back a sentence short, like five voice models on 0.1.39; a voice
model's own port, keyless /v1/models and /v1/audio/speech under its own name, is always whole).
Model store and downloads: every CATALOG model starts installed; STORE_ONLY ones are in the store only. A download advances
with time: "download_rate" N (% per second, 50 by default), "download_hold" (stays at 10%), "download_fail" (stops with
status "error" at 30%, like a Tiiny without internet), "offline" (downloads fail at once and every need_update reads false,
as on the real device), "updates" [ids] (these read need_update until downloaded again). As on 0.1.39 (probed 2026-11-21):
pause_download leaves status "download_stop" (a second pause answers 200 "is not currently downloading."), download again resumes
from there, interrupt only stops chats. DELETE of a downloading or paused download drops it, row and all, at once (tested on 0.1.39).
The disk counts what a download has fetched so far.
Like the device (0.1.39), a model has to be loaded to answer: chat, images, speech, transcriptions, OCR and embeddings answer 404
"<id> is not loaded." for a named model that isn't running, and 503 "No suitable model is currently running." for `default`
(or no name) when no model of that kind runs. Loading works for every model in the store once it is downloaded; while one loads,
the including_downloading list shows it as "loading" (tested 2026-11-22).
More: "odd_status" {id: status} lists that model in both model lists with a status the studio doesn't know (not
installed); "update_size" {id: bytes} makes the store's download bigger than the installed build; "delete_lost" makes a
DELETE happen but answer 504, like an answer lost on the way back.
GET /__release (no auth) stands in for GitHub's releases/latest: it answers the "release" flag (a release JSON; 404 when unset), or
"release_fail" N (that status instead), and logs each call: GET /__release_hits (User-Agent and Accept of every call).
POST /__seed {"videos": [{"id", "status", "age", "seconds"}], "sessions": [{"session_id", "model_id", "route", "status", "age"}]} plants results the studio never
saw (a finished clip, music sessions made `age` seconds ago), like ones left on the device by a restart or another studio.
Everything except GET / and /__* needs `Authorization: Bearer <key>`, like the device. stdlib only."""
import argparse
import base64
import hashlib
import io
import json
import re
import struct
import sys
import threading
import time
import wave
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse


def tiny_png():
    raw = b"\x00\xff\x80\x20"  # one RGB pixel, filter byte 0
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def tiny_wav(seconds=0.25, rate=24000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(seconds * rate))
    return buf.getvalue()


def rgba_png(w, h, pixels, filt=4):
    """An 8-bit RGBA PNG, rows filtered with `filt` (Paeth by default, as image models write them)."""
    stride, rows, prev = w * 4, b"", bytes(w * 4)
    for y in range(h):
        line = pixels[y * stride:(y + 1) * stride]
        out = bytearray()
        for i in range(stride):
            a = line[i - 4] if i >= 4 else 0
            b, c = prev[i], (prev[i - 4] if i >= 4 else 0)
            p = a + b - c
            pred = a if abs(p - a) <= abs(p - b) and abs(p - a) <= abs(p - c) else b if abs(p - b) <= abs(p - c) else c
            out.append((line[i] - {0: 0, 1: a, 2: b, 3: (a + b) // 2, 4: pred}[filt]) & 255)
        rows += bytes([filt]) + bytes(out)
        prev = line

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


PNG, WAV = tiny_png(), tiny_wav()
# what the gateway sends for the voice models it garbles (TiinyOS 0.1.39): a valid WAV that lacks its last sentence
GARBLED_WAV = tiny_wav(0.125)


def own_name(mid):
    """The name a voice model's container knows itself by on its own port (Supertonic-3: model_config.id)."""
    return mid.split("/")[-1]
# 3x2: a red subject (opaque, half-transparent edge) on purple background noise with alpha 1-2
CUTOUT_PNG = rgba_png(3, 2, bytes([169, 57, 212, 1, 200, 30, 30, 255, 125, 78, 201, 2,
                                   10, 20, 30, 0, 200, 30, 30, 128, 90, 90, 90, 31]))
GLB = b"glTF" + struct.pack("<II", 2, 12)  # header only: enough to be recognisable, not to be loaded
MP3 = b"ID3" + bytes(2000)
MP4 = struct.pack(">I", 24) + b"ftypisom" + bytes(12) + bytes(3000)  # an ftyp box and padding: recognisable, not playable
VIDEO = "lightx2v/MiniMax-H3-Turbo"
# /v1/video/info as probed on 0.1.38 (trimmed)
VIDEO_MAX_SECONDS = 7  # 0.1.38: 8 s and longer fail with "no exported bucket fits"


def rendered_length(secs, frames=None):
    """A finished clip reports the length it really has: 0.1.38 rendered 2 s as 56 frames, "2.29167" seconds."""
    frames = frames or secs * 24 + 8
    return {"seconds": str(round((frames - 1) / 24, 5)), "frames": frames}


VIDEO_INFO = {"family": "minimax_h3", "id": "MiniMax-H3-Turbo", "fps": 24, "default_steps": 7, "step_options": [4, 5, 6, 7, 8], "max_keyframes": 2,
              "audio": {"channels": 2, "sample_rate": 32000},
              "canvases": [{"height": 768, "width": 1344}, {"height": 1344, "width": 768}, {"height": 480, "width": 832}, {"height": 832, "width": 480}]}


def frame_counts(most):
    return {"default": 124, "max": most, "min": 124, "step": 17}


# /v1/video/info of the model package 20261208, probed on 0.1.62 (trimmed): each size renders only its own frame counts
VIDEO_GRID_INFO = {"family": "minimax_h3", "id": "MiniMax-H3-Lightx2v", "fps": 24, "default_steps": 4, "step_options": [4], "max_keyframes": 2,
                   "audio": {"channels": 2, "sample_rate": 32000}, "frames": frame_counts(362),
                   "canvases": [{"height": h, "width": w, "frames": frame_counts(362 if min(w, h) == 768 else 192)} for w, h in
                                ((1344, 768), (768, 1344), (1024, 768), (768, 1024), (768, 768), (832, 480), (480, 832), (640, 480), (480, 640), (480, 480))]}


def grid_clip(body):
    """What that package makes of a request: `frames` as they are (seconds and fps stay null until it's done), else
    seconds * 24 + 1; a codec it doesn't know (av1 unless asked) or a length it has no export for at this size fails the clip."""
    asked = body.get("frames")
    clip = {"seconds": None, "frames": asked, "fps": None} if asked else \
        {"seconds": str(body.get("seconds") or 4), "frames": int(float(body.get("seconds") or 4) * 24) + 1, "fps": 24}
    if body.get("codec", "av1") not in ("av1", "vp9", "h264"):
        return clip, "codec must be av1, vp9 or h264"
    counts = next((c["frames"] for c in VIDEO_GRID_INFO["canvases"] if f"{c['width']}x{c['height']}" == body.get("size")), None)
    if counts and clip["frames"] not in range(counts["min"], counts["max"] + 1, counts["step"]):
        return clip, f"MiniMax package supports {counts['min']}..{counts['max']} frames in increments of {counts['step']} for {body['size']}"
    return clip, None


CHAT_MODEL = "Qwen/Qwen3-4B-Instruct"


# the catalog's "thinking" object (TiinyOS 0.1.36+), one per kind of chat model seen on 0.1.38
NO_THINKING = {"supported": False, "toggleable": False, "enabled_by_default": False, "levels": [], "default_level": None}
SWITCH = {"supported": True, "toggleable": True, "enabled_by_default": True, "levels": [], "default_level": None}  # Qwen3.5/3.6
ALWAYS = {"supported": True, "toggleable": False, "enabled_by_default": True, "levels": ["low", "medium", "high"], "default_level": "medium"}  # gpt-oss
CAPS = {"Text Generation": ["main"], "Text-to-Image": ["image"], "Text-to-Speech": ["voice"], "ASR": ["audio"], "Music Generation": ["music"],
        "Image-to-3D": ["Image", "3d"], "OCR": ["ocr"], "Embedding": ["embedding"]}


# /v1/music/info as probed on 0.1.38 (trimmed): the service tells the families apart; Foundation-1 has no config schema
COMMON_SONG_KEYS = ["seconds_total", "steps", "llm_cfg_scale", "seed", "lyrics", "caption", "generation_type", "reference_audio_base64",
                    "temperature", "top_k", "top_p", "record_tokens", "record_window", "preview_seconds"]


def song_info(service, steps, temperature, top_k, top_p, duration, max_steps, sources=()):
    return {"service_name": service, "config_schema": {"common": COMMON_SONG_KEYS},
            "default_config": {"generation_type": "mixed", "steps": steps, "temperature": temperature, "top_k": top_k, "top_p": top_p},
            "model_info": {"model": {"codec_llm_duration": duration, "max_decoder_steps": max_steps, "supported_prompt_sources": list(sources)}}}


MUSIC_INFO = {"Fake/SongGeneration-v2": song_info("SongGenerationTTMService", 10, 1.0, 250, 0.0, 270, 512, ["reference_audio_base64"]),
              "ACE-Step/AceStep-Fake": song_info("AceStepTTMService", 8, 0.85, 0, 0.9, 480, 20, ["reference_audio_base64", "source_audio_base64"]),
              "Fake/YuE2": song_info("YuE2TTMService", 32, 1.0, 100, 0.95, 0, 512),
              "Fake/Foundation-1": {"service_name": "FoundationTTMService", "model_info": {"audio": {"sample_rate": 44100}}}}
PLAIN_SONG = ("ACE-Step/AceStep-Fake", "Fake/YuE2")  # only the gateway's plain /generate: no preview or resume


# /v1/capabilities of the voice models as probed on 0.1.38 (trimmed): clone, built-in speakers, a voice from words
def tts_caps(clone=False, speakers=(), design=False, instruct=False):
    return {"support_voice_clone": clone, "support_custom_voice": bool(speakers), "support_voice_design": design,
            "support_instruct": instruct, "supported_speakers": list(speakers) or ["aiden", "vivian"], "sample_rate": 24000,
            "supported_languages": ["en", "zh", "german", "beijing_dialect"], "service": "tts"}


TTS_CAPS = {"Qwen/Qwen3-TTS-Base": tts_caps(clone=True, instruct=True), "Fake/CustomVoice": tts_caps(speakers=("ryan", "ono_anna"), instruct=True),
            "Fake/VoiceDesign": tts_caps(design=True, instruct=True), "Fake/Broken-TTS": tts_caps(speakers=("F1", "M1"))}


# the model type each inference route needs loaded
ROUTE_KIND = {"/v1/chat/completions": "Text Generation", "/v1/images/generations": "Text-to-Image", "/v1/audio/speech": "Text-to-Speech",
              "/v1/audio/transcriptions": "ASR", "/v1/ocr": "OCR", "/v1/embeddings": "Embedding"}


def model(mid, name, mtype, npu, supported=(), inp="text", out="text", thinking=NO_THINKING):
    return {"id": mid, "display_name": name, "params": "4B", "type": mtype, "input": inp, "output": out, "supported": list(supported),
            "desc": f"Fake {name}", "npu_usage": npu, "load_time": 20, "costMemory": npu * 100, "size": 1 << 30, "version": 1,  # the device sends numbers
            "thinking": thinking, "reasoning_levels": thinking["levels"], "capabilities": CAPS.get(mtype, [])}


CATALOG = [
    model(CHAT_MODEL, "Qwen3 4B", "Text Generation", 30, ["Tool Use"], thinking=SWITCH),
    model("Fake/Always-Thinks", "Always Thinks", "Text Generation", 25, ["Reasoning", "Tool Use"], thinking=ALWAYS),
    model("Fake/No-Thinking", "No Thinking", "Text Generation", 20, ["Tool Use"]),
    # like Qwen-Image-2.1-PE-T2I (TiinyOS 1.0.3): reports it can't think, yet reasons until max_tokens unless enable_thinking=false
    model("Fake/Quiet-Thinker", "Quiet Thinker", "Text Generation", 20, []),
    model("Qwen/Qwen-Image-2.1", "Qwen Image", "Text-to-Image", 60, ["Image Editing"], "text", "image"),
    model("Qwen/Qwen3-TTS-Base", "Qwen3 TTS", "Text-to-Speech", 15, [], "text", "audio"),
    model("Fake/CustomVoice", "CustomVoice", "Text-to-Speech", 7, [], "text", "audio"),
    model("Fake/VoiceDesign", "VoiceDesign", "Text-to-Speech", 5, [], "text", "audio"),
    model("Fake/Broken-TTS", "Broken TTS", "Text-to-Speech", 0, [], "text", "audio"),
    model("Fake/Whisper-ASR", "Whisper ASR", "ASR", 10, [], "audio", "text"),
    model("Fake/Foundation-1", "Foundation-1", "Music Generation", 25, [], "text", "audio"),
    model("Fake/SongGeneration-v2", "SongGeneration", "Music Generation", 45, [], "text", "audio"),
    model("ACE-Step/AceStep-Fake", "AceStep", "Music Generation", 40, [], "text", "audio"),
    model("Fake/YuE2", "YuE2 Song", "Music Generation", 14, [], "text,audio", "audio"),
    model("Tencent/Hunyuan3D-2.1", "Hunyuan3D", "Image-to-3D", 50, [], "image", "3d"),
    model("microsoft/TRELLIS.2-4B", "TRELLIS.2", "Image-to-3D", 6, [], "image", "3d"),
    model(VIDEO, "MiniMax-H3-Turbo", "Text-to-Video", 49, [], "text,image", "video"),
    model("Fake/PP-OCRv6", "PP-OCRv6", "OCR", 5, [], "image", "text"),
    model("Fake/GLM-OCR", "GLM-OCR", "OCR", 8, [], "image", "text"),
    model("Qwen/Qwen3-Embedding-0.6B", "Qwen3 Embedding", "Embedding", 1),
]
# in the Model Store but not installed when the fake starts
STORE_ONLY = [
    {**model("Fake/Store-Small", "Store Small", "Text-to-Speech", 4, [], "text", "audio"), "size": 300_000_000},
    {**model("Fake/Store-Big", "Store Big", "Text Generation", 47, ["Reasoning", "Tool Use"], thinking=SWITCH), "size": 18_300_000_000,
     "params": "35B", "context_window": 262144},
    {**model("Fake/Store-Image", "Store Image", "Text-to-Image", 30, ["Image Editing"], "text", "image"), "size": 6_200_000_000,
     "image_size": "1024x1024(recommended);768x1344", "steps": 8, "guidance_scale": 1.0},
]
ALL_MODELS = {m["id"]: m for m in CATALOG + STORE_ONLY}


def store_row(m, rank):
    """One online_models entry, shaped like 0.1.39's (trimmed): the store's facts plus a single tag with the size."""
    keep = {k: v for k, v in m.items() if k not in ("id", "display_name", "costMemory", "size", "version")}
    tag = {"tag_name": "v1", "manifest": m["id"].split("/")[-1].lower(), "size": m["size"], "id": m["id"], "version": 20261106,
           "update_title": f"{m['display_name']} faster", "update_desc": "Fake update notes.", "model_id": m["id"]}
    return {**keep, "model_id": m["id"], "fullname": m["id"], "name": m["display_name"], "recommend_rank": rank, "mode": "production",
            "version_label": "20261118", "downloads": 100 + rank, "likes": rank, "udpate_time": 1793267564, "created_time": 1776902400,
            "icon_url": f"/api/v1/models/online_models/{m['id']}/icon", "tags": [tag]}


class State:
    def __init__(self, key, launch_delay, running):
        self.key, self.launch_delay, self.initial = key, launch_delay, tuple(running)
        self.lock = threading.Lock()
        self.unrouted = []  # "METHOD path" of every request no route answered (kept over reset(); contract tests assert it's empty)
        self.port = 0
        self.reset()

    def reset(self):
        with self.lock:
            self.requests, self.shutdowns, self.release_hits = [], 0, []
            self.running = {mid: self._instance(mid) for mid in self.initial}
            self.pending, self.tasks, self.sessions, self.videos = set(), {}, {}, {}
            self.plain_songs = 0
            self.session_meta = {}  # session id -> model_id, route, created_at (what GET /v1/music/sessions adds)
            self.flags = {}
            self.installed = {m["id"] for m in CATALOG}
            self.downloads = {}  # id -> {"done": % at the last (re)start, "since": time, "status": downloading/paused/error}
            self.fresh = set()  # downloaded since the reset: no update waiting any more

    PAUSED = "download_stop"  # what 0.1.39 calls a paused download

    def tick(self):
        """Move the downloads on; a finished one becomes installed. Call with the lock held."""
        now, flags = time.time(), self.flags
        for mid, d in list(self.downloads.items()):
            if d["status"] != "downloading":
                continue
            if flags.get("offline"):
                d.update(status="error", done=0.0)
                continue
            p = 10.0 if flags.get("download_hold") else d["done"] + float(flags.get("download_rate", 50)) * (now - d["since"])
            if flags.get("download_fail") and p >= 30:
                d.update(status="error", done=30.0)
            elif p >= 100:
                del self.downloads[mid]
                self.installed.add(mid)
                self.fresh.add(mid)
            else:
                d["progress"] = round(p, 1)

    def progress(self, mid):
        d = self.downloads.get(mid)
        if not d:
            return None
        return d.get("progress", d["done"]) if d["status"] == "downloading" else d["done"]

    def need_update(self, mid):
        return mid in self.installed and mid in (self.flags.get("updates") or []) and mid not in self.fresh and not self.flags.get("offline")

    def store_status(self, mid):
        if mid in self.downloads:
            return self.downloads[mid]["status"]
        return "downloaded" if mid in self.installed else "not_downloaded"

    def _instance(self, mid):
        m = ALL_MODELS[mid]
        return {"model_id": mid, "port": self.port, "npu_usage": m["npu_usage"], "active_request_count": 0}

    def used(self):
        return sum(r["npu_usage"] for r in self.running.values())

    def launch(self, mid):
        with self.lock:
            if mid in self.running or mid in self.pending:
                return
            self.pending.add(mid)

        def done():
            with self.lock:
                if mid in self.pending:
                    self.pending.discard(mid)
                    self.running[mid] = self._instance(mid)
        threading.Timer(self.launch_delay, done).start()

    def stop(self, mid):
        with self.lock:
            self.running.pop(mid, None)
            self.pending.discard(mid)


def parse_multipart(ctype, body):
    """{'fields': {name: text}, 'files': {name: filename}, 'sums': {name: sha1 of the file}, 'sizes': {name: bytes}}."""
    m = re.search(r"boundary=([^;]+)", ctype or "")
    out = {"fields": {}, "files": {}, "sums": {}, "sizes": {}}
    if not m:
        return out
    for part in body.split(b"--" + m.group(1).strip('"').encode())[1:-1]:
        head, _, data = part.partition(b"\r\n\r\n")
        h = head.decode("utf-8", "replace")
        name = re.search(r'name="([^"]*)"', h)
        fn = re.search(r'filename="([^"]*)"', h)
        if name and fn:
            out["files"][name.group(1)] = fn.group(1)
            out["sums"][name.group(1)] = hashlib.sha1(data[:-2]).hexdigest()
            out["sizes"][name.group(1)] = len(data) - 2
        elif name:
            out["fields"][name.group(1)] = data.rstrip(b"\r\n").decode("utf-8", "replace")
    return out


def last_user_text(body):
    msgs = body.get("messages") or []
    if not msgs or msgs[-1].get("role") != "user":
        return ""
    c = msgs[-1].get("content")
    if isinstance(c, list):
        c = " ".join(p.get("text", "") for p in c if isinstance(p, dict))
    return c or ""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    # ---------- plumbing ----------
    def speech_wav(self):
        """gateway_garbles: the gateway's answer lacks a sentence (five voice models on 0.1.39); the own port's is whole."""
        return GARBLED_WAV if self.st.flags.get("gateway_garbles") and not self.own_port else WAV

    def take(self, flag):
        """True (and one less) while the counter flag is above 0; under the lock, so parallel requests can't skip a count."""
        with self.st.lock:
            if self.st.flags.get(flag, 0) > 0:
                self.st.flags[flag] -= 1
                return True
        return False

    def disk(self):
        flags = self.st.flags
        if flags.get("no_disk"):
            return {}
        total = 921123848192
        with self.st.lock:  # what was downloaded takes space, what was deleted frees it
            moved = sum(ALL_MODELS[m]["size"] for m in self.st.installed - {c["id"] for c in CATALOG})
            moved -= sum(c["size"] for c in CATALOG if c["id"] not in self.st.installed)
            moved += sum(ALL_MODELS[m]["size"] * (self.st.progress(m) or 0) / 100 for m in self.st.downloads)
        return {"total_bytes": total, "used_bytes": total - int(flags.get("disk_free_gb", 400) * 1e9) + moved}

    @property
    def st(self):
        return self.server.state

    def send_bytes(self, code, data, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, code, obj):
        self.send_bytes(code, json.dumps(obj).encode(), "application/json")

    def err(self, code, msg):
        self.send_json(code, {"error": {"message": msg}})

    def handle_any(self, method):
        u = urlparse(self.path)
        path = u.path
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        ctype = self.headers.get("Content-Type") or ""
        body, extra = None, {}
        if "json" in ctype and raw:
            try:
                body = json.loads(raw)
            except ValueError:
                pass
        elif ctype.startswith("multipart/"):
            extra = {"multipart": parse_multipart(ctype, raw)}
        if path.startswith("/__"):
            return self.control(method, path, body)
        with self.st.lock:
            self.st.requests.append({"method": method, "path": path, "query": parse_qs(u.query), "body": body, **extra})
        open_paths = method == "GET" and (path == "/" or path.endswith("/icon"))  # the device serves model icons without a key
        # a model container's own port (what Studio reaches directly over Wi-Fi/LAN) takes no key
        open_paths = open_paths or path in ("/v1/generate", "/v1/generate/wav") or path.startswith("/v1/sessions")
        # a voice model's own port (no key): only while a voice model is loaded, so the gateway still refuses keyless calls
        voices = [m for m in self.st.running if ALL_MODELS.get(m, {}).get("type") == "Text-to-Speech"]
        tts_port = path in ("/v1/models", "/v1/audio/speech") and not self.headers.get("Authorization") and bool(voices)
        # GLM-OCR's own port (no key) up to 0.1.39
        ocr_port = path in ("/v1/models", "/v1/chat/completions") and not self.headers.get("Authorization") \
            and "Fake/GLM-OCR" in self.st.running and bool(self.st.flags.get("old_os"))
        self.own_port, self.ocr_port = False, ocr_port
        open_paths = open_paths or tts_port or ocr_port
        flags = self.st.flags
        if flags.get("locked"):  # after a power cycle, until TiinyOS unlocks it: the web server answers, nothing behind it
            return self.send_bytes(502, b"<html><head><title>502 Bad Gateway</title></head><body>nginx</body></html>", "text/html")
        if not open_paths:
            if self.headers.get("Authorization") != f"Bearer {self.st.key}":
                return self.err(401, "Unauthorized")
        self.body, self.multi, self.query = body if isinstance(body, dict) else {}, extra.get("multipart"), parse_qs(u.query)
        if path in flags.get("delay", {}):  # a slow model; the live session lets progress polling see something
            self.st.sessions["live"] = "running"
            time.sleep(flags["delay"][path])
            self.st.sessions.pop("live", None)
        if path in flags.get("fail", {}):
            return self.err(*flags["fail"][path])
        if path in flags.get("html", ()):
            return self.send_bytes(200, b"<html><body>Please log in</body></html>", "text/html")
        if tts_port:  # the voice model's container: it knows itself by its own name only (like Supertonic-3's)
            if method == "GET":
                return self.send_json(200, {"model_config": {"id": own_name(voices[0])}})
            mid = next((m for m in voices if own_name(m) == self.body.get("model")), None)
            if not mid:
                return self.send_json(400, {"error": {"message": f"Model '{self.body.get('model')}' not found"}})
            self.body, self.own_port = {**self.body, "model": mid}, True  # then as the gateway, minus its failures
        if not self.route(method, unquote(path)):
            with self.st.lock:
                self.st.unrouted.append(f"{method} {path}")
            self.err(404, "endpoint not found")

    def control(self, method, path, body=None):
        if method == "GET" and path == "/__requests":
            with self.st.lock:
                return self.send_json(200, list(self.st.requests))
        if method == "POST" and path == "/__reset":
            self.st.reset()
            return self.send_json(200, {"ok": True})
        if method == "POST" and path == "/__reset_log":  # clear the request log only (models stay loaded)
            with self.st.lock:
                self.st.requests = []
            return self.send_json(200, {"ok": True})
        if method == "GET" and path == "/__release":
            with self.st.lock:
                self.st.release_hits.append({"user_agent": self.headers.get("User-Agent"), "accept": self.headers.get("Accept")})
            if self.st.flags.get("release_fail"):
                return self.err(self.st.flags["release_fail"], "API rate limit exceeded")
            if "release" not in self.st.flags:
                return self.err(404, "Not Found")
            return self.send_json(200, self.st.flags["release"])
        if method == "GET" and path == "/__release_hits":
            with self.st.lock:
                return self.send_json(200, list(self.st.release_hits))
        if method == "POST" and path == "/__seed":
            return self.seed(body or {})
        if method == "POST" and path == "/__flags":
            self.st.flags.update(body or {})
            return self.send_json(200, {"ok": True})
        self.err(404, "not found")

    def seed(self, b):
        st, now = self.st, time.time()
        for v in b.get("videos", []):
            vid = v.get("id") or f"video_{len(st.videos) + 1:032x}"
            secs = int(v.get("seconds") or 2)
            st.videos[vid] = {"id": vid, "object": "video", "model": v.get("model") or VIDEO, "status": v.get("status") or "completed", "progress": 100,
                              "size": "832x480", **rendered_length(secs), "fps": 24, "error": None, "looks": 0, "created_at": int(now - v.get("age", 60))}
        for s in b.get("sessions", []):
            sid = s.get("session_id") or f"sess-{len(st.sessions) + 1}"
            st.sessions[sid] = s.get("status") or "completed"
            st.session_meta[sid] = {"model_id": s.get("model_id") or "Fake/SongGeneration-v2", "route": s.get("route") or "preview", "created_at": now - s.get("age", 60)}
        self.send_json(200, {"ok": True})

    do_GET = lambda self: self.handle_any("GET")
    do_POST = lambda self: self.handle_any("POST")
    do_DELETE = lambda self: self.handle_any("DELETE")
    do_PATCH = lambda self: self.handle_any("PATCH")
    do_PUT = lambda self: self.handle_any("PUT")

    # ---------- routes ----------
    def loaded(self, kind, named):
        """True when a model can answer; else sends the device's refusal (0.1.39, tested) and returns False. A named model has to
        be running (404 otherwise, even an installed one); `default` or no name takes whichever of the kind runs (503 if none)."""
        st = self.st
        with st.lock:
            if named and named != "default":
                if named in st.running:
                    return True
                self.send_json(404, {"error": {"message": f"\"{named}\" is not loaded.", "type": "model_not_found", "code": 404}})
                return False
            if any(ALL_MODELS[mid]["type"] == kind for mid in st.running):
                return True
        self.send_json(503, {"error": {"message": "No suitable model is currently running.", "type": "service_unavailable"}})
        return False

    def route(self, method, p):
        st = self.st
        if method == "POST" and p in ROUTE_KIND:
            named = self.body.get("model") or (self.multi or {}).get("fields", {}).get("model") or (self.query.get("model") or [None])[0]
            if not self.loaded(ROUTE_KIND[p], named):
                return True
        if method == "GET" and p == "/":
            self.send_bytes(200, b"<html><body>Fake Tiiny status page</body></html>", "text/html; charset=utf-8")
        elif method == "GET" and p == "/api/v1/models/":
            with st.lock:
                st.tick()
                rows = [{**m, "status": "running" if m["id"] in st.running else "stopped", "need_update": st.need_update(m["id"])}
                        for m in ALL_MODELS.values() if m["id"] in st.installed]
                if self.query.get("including_downloading", [""])[0] == "true":
                    # as on 0.1.39 (tested 2026-11-22): a loaded model says running, one being loaded says loading (with
                    # its load progress), the others downloaded; downloads add their status and progress
                    rows = [{**r, "status": "running", "progress": 100.0} if r["id"] in st.running
                            else {**r, "status": "loading", "progress": 0.0} if r["id"] in st.pending
                            else {**r, "status": "downloaded", "progress": 100.0} for r in rows]
                    rows += [{**ALL_MODELS[mid], "status": d["status"], "progress": st.progress(mid), "need_update": False}
                             for mid, d in st.downloads.items()]
                # a state the studio doesn't know, in both lists (the =false one too: never trust it to hide downloads)
                rows += [{**ALL_MODELS[mid], "status": status, "progress": 50.0, "need_update": False}
                         for mid, status in (st.flags.get("odd_status") or {}).items()]
            self.send_json(200, {"data": rows})
        elif method == "GET" and p == "/api/v1/models/online_models":
            # the device answers a bare list here, keyed by model_id, with each model's live download state
            with st.lock:
                st.tick()
                sizes = st.flags.get("update_size") or {}
                rows = [{**store_row({**m, "size": sizes.get(m["id"], m["size"])}, i), "status": st.store_status(m["id"]),
                         "progress": st.progress(m["id"]) or (100.0 if m["id"] in st.installed else 0.0),
                         "need_update": st.need_update(m["id"])} for i, m in enumerate(ALL_MODELS.values(), 1)]
            self.send_json(200, rows)
        elif method == "POST" and (m := re.fullmatch(r"/api/v1/models/(.+)/download", p)):
            self.download(m.group(1))
        elif method == "POST" and (m := re.fullmatch(r"/api/v1/models/(.+)/pause_download", p)):
            with st.lock:
                d = st.downloads.get(m.group(1))
                paused_now = bool(d and d["status"] == "downloading")
                if paused_now:
                    d.update(status=st.PAUSED, done=st.progress(m.group(1)) or 0.0)
            if not d or d["status"] != st.PAUSED:
                return self.err(400, f"{m.group(1)} is not downloading") or True
            # a second pause is no error on 0.1.39: 200, with the same status
            what = "download paused successfully." if paused_now else "is not currently downloading."
            self.send_json(200, {"message": f"Model {m.group(1)} {what}", "status": st.PAUSED,
                                 "progress": d["done"], "pause_in_progress": False, "process_id": "fake"})
        elif method == "DELETE" and (m := re.fullmatch(r"/api/v1/models/(.+)", p)):
            mid = m.group(1)
            with st.lock:
                busy = mid in st.running or mid in st.pending  # a guess at the device: catches a studio that forgets to check
                missing = mid not in st.installed and mid not in st.downloads
                if not busy and not missing:
                    st.installed.discard(mid)
                    st.downloads.pop(mid, None)
                    st.fresh.discard(mid)
            if busy:
                return self.err(409, f"Model {mid} is running; stop it first") or True
            if missing:
                return self.err(404, f"Model {mid} not found") or True
            if st.flags.get("delete_lost"):  # it happened, but the answer never made it back
                return self.err(504, "Gateway Time-out") or True
            self.send_json(200, {"message": f"Model {mid} deleted finish."})
        elif method == "GET" and re.fullmatch(r"/api/v1/models/online_models/.+/icon", p):
            if p.split("/online_models/", 1)[1].rsplit("/", 1)[0] == VIDEO:  # 0.1.38 has no icon for MiniMax-H3-Turbo
                return self.send_json(404, {"error": {"code": "NOT_FOUND", "message": "Icon not found."}, "detail": "Icon not found."}) or True
            self.send_bytes(200, PNG, "image/png")
        elif method == "GET" and p == "/api/v1/models/running":
            with st.lock:
                running = [{**r, "port": 1} if st.flags.get("closed_port") else r for r in st.running.values()]  # a link that only exposes the gateway
                self.send_json(200, {"instances": {"running": running, "pending": [{"model_id": m} for m in st.pending]},
                                     "pending": []})
        elif method == "GET" and p == "/api/v1/models/types":
            self.send_json(200, {"data": sorted({m["type"] for m in CATALOG})})
        elif method == "GET" and (m := re.fullmatch(r"/api/v1/models/(.+)/unload_candidate", p)):
            self.unload_candidate(m.group(1))
        elif method == "POST" and p == "/api/v1/models/unload_all":
            with st.lock:
                st.running.clear()
                st.pending.clear()
            self.send_json(200, {"status": "ok"})
        elif method == "POST" and (m := re.fullmatch(r"/api/v1/models/(.+)/(launch|stop)", p)):
            if m.group(1) not in st.installed:
                return self.err(404, f"model {m.group(1)} not found") or True
            (st.launch if m.group(2) == "launch" else st.stop)(m.group(1))
            self.send_json(200, {"status": "ok", "message": m.group(2) + " accepted"})
        elif method == "POST" and (m := re.fullmatch(r"/api/v1/models/(.+)/interrupt", p)):
            # like 0.1.36: only stops an in-flight chat completion
            self.send_json(200, {"success": False, "interrupted": 0, "models": [],
                                 "error_reason": f"No in-flight chat completion found for '{m.group(1)}'."})
        elif method == "GET" and p == "/v1/models":
            self.send_json(200, {"object": "list", "data": [
                {"id": mid, "object": "model", "aliases": ["default"] if mid == CHAT_MODEL else [], "supports_vision": False,
                 "supports_chat": mid == CHAT_MODEL, "context_window": 32768,
                 # an object since the 2026-10 TiinyOS update (was a bool)
                 "thinking": ALL_MODELS[mid]["thinking"]} for mid in (["Fake/GLM-OCR"] if self.ocr_port else list(st.running))]})
        elif method == "GET" and p == "/api/tags":
            self.send_json(200, {"models": [{"name": m["id"]} for m in CATALOG]})
        elif method == "GET" and p == "/v1/capabilities":
            named = (self.query.get("model") or [None])[0]
            if not named:
                return self.send_json(200, {"capabilities": ["chat"]}) or True
            row = ALL_MODELS.get(named)
            if not row or named not in st.running:  # like the device: only a loaded model answers
                return self.send_json(503, {"error": {"message": "No suitable model is currently running."}}) or True
            if row["type"] == "Text Generation":
                self.send_json(200, {"object": "capabilities", "service": "chat", "model": named, "supports_chat": True,
                                     "supported": row["supported"], "thinking": row["thinking"]})
            elif row["type"] == "Text-to-Speech":
                self.send_json(200, {**(TTS_CAPS.get(named) or tts_caps()), "model": named})
            else:
                self.send_json(400, {"error": {"message": f"Model '{named}' does not support tts.", "type": "invalid_request_error"}})
        elif method == "POST" and p == "/api/v1/sys/shutdown/":  # 0.1.37-0.1.39; removed in 0.1.60
            if not st.flags.get("old_os"):
                return self.send_json(404, {"detail": "Not Found"}) or True
            with st.lock:
                st.shutdowns += 1
            self.send_json(200, {"status": "ok", "message": "System shutdown will be initiated in seconds via D-Bus"})
        elif p.startswith("/upgrade/api/v2/") and st.flags.get("old_os"):  # no upgrade service v2 before 0.1.60
            self.send_json(404, {"detail": "Not Found"})
        elif method == "GET" and p == "/upgrade/api/v2/device":  # 0.1.60
            self.send_json(200, {"data": {"versions": {"current": "0.1.60"}, "activity": {"status": "idle"}, "reboot_pending": False,
                                          "allowed_actions": st.flags.get("allowed_actions", ["download", "install", "clear_cache", "switch_env", "reboot", "shutdown"])}})
        elif method == "POST" and p in ("/upgrade/api/v2/device/shutdown", "/upgrade/api/v2/device/reboot"):  # spec: 202, or 503
            if p.rsplit("/", 1)[1] not in st.flags.get("allowed_actions", ["reboot", "shutdown"]):
                return self.send_json(503, {"detail": "Action not allowed now"}) or True
            with st.lock:
                st.shutdowns += p.endswith("shutdown")
            self.send_json(202, {"status": "accepted"})
        elif method == "GET" and p == "/api/v1/sys/status":  # removed in TiinyOS 0.1.60
            self.send_json(404, {"detail": "Not Found"})
        elif method == "GET" and p == "/api/v1/sys/storage":  # 0.1.39 and 0.1.60
            d = self.disk()
            if "total_bytes" in d:
                d = {**d, "remaining_bytes": d["total_bytes"] - d["used_bytes"], "details": []}
            self.send_json(200, {"status": "success", "data": d, "warns": []})  # the totals under data (0.1.60)
        elif method == "GET" and p == "/api/v1/sys/device_info":
            self.send_json(200, {"device_model_name": "Tiiny Pocket"})  # 0.1.60: device_name and version are gone
        elif method == "GET" and p == "/api/v1/sys/ac_power/":
            self.send_json(200, {"status": "ok", "ac_power": False})
        elif method == "GET" and p == "/api/v1/npu/status":
            self.send_json(200, {"devices": [{"util_percent": 7, "mem_used_mb": st.used() * 100, "mem_total_mb": 10000, "temp_c": 41.5,
                                              "power_w": 9.5}], "cpu": {"total_percent": 12.5}, "memory": {"usage_percent": 40.0},
                                 "npu": {"status": "ok"}})
        elif method == "POST" and p == "/v1/chat/completions":
            self.chat()
        elif method == "POST" and p == "/v1/images/generations":  # edits go through here too: /images/edits and /variations don't exist
            if (self.body.get("n") or 1) != 1:  # docs/DEVICE-API.md: "n" > 1 fails
                return self.send_json(500, {"error": {"message": "n must be 1: one image per request"}}) or True
            if self.take("image_warmup"):  # like Qwen-Image just after it reports "running"
                return self.send_json(500, {"error": {"message": "xh2a backend fail"}}) or True
            img = CUTOUT_PNG if st.flags.get("cutout_png") else PNG  # an image model's cut-out: RGBA with faint noise
            self.send_json(200, {"created": int(time.time()), "data": [{"b64_json": base64.b64encode(img).decode()}]})
        elif method == "POST" and p == "/v1/audio/speech" and self.body.get("model") in ("Fake/CustomVoice", "Fake/VoiceDesign", "Fake/Broken-TTS"):
            # how the real ones answered on 0.1.38: CustomVoice wants a known "voice" and refuses "instruct"; VoiceDesign
            # needs "instruct" (the description); Supertonic-3 failed whatever it was sent
            b, mid = self.body, self.body.get("model")
            if mid == "Fake/Broken-TTS" and not self.own_port:
                self.send_json(500, {"error": {"message": "The upstream TTS model failed.", "type": "model_error"}})
            elif mid == "Fake/CustomVoice" and b.get("instruct"):
                self.send_json(500, {"error": {"message": "voice_design is not supported by this model", "type": "unsupported_capability"}})
            elif mid == "Fake/CustomVoice" and b.get("voice") not in (None, "ryan", "ono_anna"):
                self.send_json(500, {"error": {"message": f"Unsupported speaker: {b.get('voice')}", "type": "invalid_request"}})
            elif mid == "Fake/VoiceDesign" and not b.get("instruct"):
                self.send_json(500, {"error": {"message": "custom_voice is not supported by this model", "type": "unsupported_capability"}})
            else:
                self.send_bytes(200, self.speech_wav(), "audio/wav")
        elif method == "POST" and p == "/v1/audio/speech":
            if self.body.get("model") == "Qwen/Qwen3-TTS-Base" and not (self.body.get("ref_audio") and self.body.get("ref_text")):
                # docs/DEVICE-API.md: the Base model only clones, and wants both
                return self.send_json(400, {"error": {"message": "ref_audio and ref_text are both required", "type": "invalid_request"}}) or True
            if st.flags.get("speech_text"):
                self.send_bytes(200, b"not audio at all", "text/plain")
            else:
                self.send_bytes(200, self.speech_wav(), "audio/wav")
        elif method == "POST" and p == "/v1/audio/transcriptions":
            # like the real one (TiinyOS 1.0.3, Parakeet): a WAV much over 90 s fails
            if st.flags.get("no_language_hint") and (self.multi or {}).get("fields", {}).get("language") not in (None, "", "auto"):
                # Parakeet on TiinyOS 0.1.60
                self.send_json(400, {"error": {"message": "Language hints are not supported by the selected ASR model; use language=auto",
                                               "type": "invalid_request_error"}})
            elif (self.multi or {}).get("sizes", {}).get("file", 0) > 44 + 100 * 32000 and (self.multi or {}).get("files", {}).get("file", "").endswith(".wav"):
                self.send_json(500, {"error": {"message": "Transcription failed: received 1000 (OK); then sent 1000 (OK)", "type": "model_error"}})
            else:
                self.send_json(200, {"text": "fake transcript"})
        elif method == "POST" and p == "/v1/ocr" and "GLM-OCR" in (self.query.get("model") or [""])[0]:
            # GLM-OCR only reads through chat: 0.1.60's gateway says so; 0.1.39's had no route for it
            if st.flags.get("old_os"):
                self.err(404, "endpoint not found")
            else:
                self.send_json(400, {"error": {"message": "Model 'Fake/GLM-OCR' does not support /v1/ocr. Use /v1/chat/completions with an image.",
                                               "type": "invalid_request_error", "code": 400}})
        elif method == "POST" and p == "/v1/ocr":
            self.send_json(200, {"data": [{"text": "FAKE OCR", "lines": [{"text": "FAKE OCR", "score": 0.99}]}]})
        elif method == "POST" and p == "/v1/embeddings":
            inputs = self.body.get("input")
            inputs = inputs if isinstance(inputs, list) else [inputs]
            self.send_json(200, {"object": "list", "model": self.body.get("model"), "usage": {"prompt_tokens": 1, "total_tokens": 1},
                                 "data": [{"object": "embedding", "index": i, "embedding": [round((len(str(t)) + j) % 7 / 7, 4) for j in range(8)]}
                                          for i, t in enumerate(inputs)]})
        elif p.startswith(("/v1/music/", "/v1/generate", "/v1/sessions")):
            self.music(method, p)
        elif p.startswith(("/v1/video", "/v1/videos")):
            self.videos(method, p)
        elif p.startswith(("/v1/3d/", "/v1/tasks")):
            self.tasks3d(method, p)
        else:
            return False
        return True

    def download(self, mid):
        st = self.st
        if mid not in ALL_MODELS:
            return self.err(404, f"Model {mid} not found in the store")
        with st.lock:
            st.tick()
            d = st.downloads.get(mid)
            if mid in st.installed:
                answer = {"message": f"{mid} already downloaded", "progress": 100.0}
            elif d and d["status"] == "downloading":
                answer = {"message": f"{mid} is downloading", "progress": st.progress(mid)}
            else:
                done = d["done"] if d and d["status"] == st.PAUSED else 0.0  # download again = resume a paused one
                st.downloads[mid] = {"done": done, "since": time.time(), "status": "downloading"}
                answer = {"message": f"start download {mid}", "progress": done}
        self.send_json(200, answer)

    def unload_candidate(self, mid):
        m = ALL_MODELS.get(mid)  # the store's models too, once they're downloaded
        if not m or mid not in self.st.installed:
            return self.err(404, f"model {mid} not found")
        with self.st.lock:
            victims, free = [], 100 - self.st.used()
            for rid, r in self.st.running.items():
                if free >= m["npu_usage"] or rid == mid:
                    break
                victims.append(rid)
                free += r["npu_usage"]
            self.send_json(200, {"unload_required": bool(victims), "model_id": victims, "npu_required": m["npu_usage"],
                                 "npu_available": 100 - self.st.used()})

    def chat(self):
        b = self.body
        text = last_user_text(b)
        tools = b.get("tools") or []
        if not b.get("stream"):
            # chat_reply: a fixed answer, e.g. Qwen-Image-2.1-PE-I2I's JSON object for an edit request
            msg, finish = {"role": "assistant", "content": self.st.flags.get("chat_reply") or "Fake reply."}, "stop"
            if b.get("model") == "Fake/GLM-OCR":
                msg = {"role": "assistant", "content": "FAKE GLM OCR\n\nsecond line"}
            if b.get("model") == "Fake/Quiet-Thinker" and (b.get("chat_template_kwargs") or {}).get("enable_thinking", True) is not False:
                msg, finish = {"role": "assistant", "content": "", "reasoning_content": "First I consider the subject..."}, "length"
            return self.send_json(200, {"id": "chatcmpl-fake", "object": "chat.completion", "created": int(time.time()), "model": b.get("model"),
                                        "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
                                        "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8}})
        chunks = []
        if (b.get("chat_template_kwargs") or {}).get("enable_thinking", True) is not False and b.get("reasoning_effort") != "none":
            chunks += [{"reasoning_content": "Thinking"}, {"reasoning_content": " it over."}]
        finish = "stop"
        if "FAKE_TOOL" in text and tools:
            name = tools[0]["function"]["name"]
            chunks += [{"tool_calls": [{"index": 0, "id": "call_fake", "type": "function", "function": {"name": name, "arguments": ""}}]},
                       {"tool_calls": [{"index": 0, "function": {"arguments": "{}"}}]}]
            finish = "tool_calls"
        elif "FAKE_NO_ANSWER" in text:  # reasoned until max_tokens, never answered (gpt-oss-20b once on 0.1.38)
            chunks += [{"reasoning_content": " And on and on."}]
            finish = "length"
        else:
            chunks += [{"content": "Fake "}, {"content": "reply."}]
        out = b""
        for d in chunks:
            out += b"data: " + json.dumps({"id": "chatcmpl-fake", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": d, "finish_reason": None}]}).encode() + b"\n\n"
        out += b"data: " + json.dumps({"id": "chatcmpl-fake", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]}).encode() + b"\n\n"
        # several writes, each event cut in two, like a live stream: a parser sees partial lines, not one body
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        for ev in [e + b"\n\n" for e in out.split(b"\n\n") if e] + [b"data: [DONE]\n\n"]:
            cut = len(ev) // 2
            for part in (ev[:cut], ev[cut:]):
                self.wfile.write(part)
                self.wfile.flush()
                time.sleep(0.002)

    def song(self, sid):
        out = {"success": True, "audio_data": base64.b64encode(WAV).decode(), "session_id": sid, "duration": 0.25}
        if self.st.flags.get("song_tracks"):  # stems: "Mixed" duplicates the song, short ones are ignored
            stem = base64.b64encode(WAV + bytes(1000)).decode()
            out["audio_outputs"] = {"Vocals": stem, "Mixed": stem, "Bass Line": stem, "Tiny": "abc"}
        return out

    def videos(self, method, p):
        """The gateway's OpenAI-style video API (0.1.38): POST /v1/videos queues a clip, GET /v1/videos/{id} reports on it
        (done on the second look), /content is the MP4; a size the model wasn't exported for fails the clip, not the POST."""
        st, parts = self.st, p.strip("/").split("/")
        grid = st.flags.get("video_grid")
        info = VIDEO_GRID_INFO if grid else VIDEO_INFO
        if p == "/v1/video/info":
            if (self.query.get("model") or [None])[0] != VIDEO or VIDEO not in st.running:
                return self.send_json(503, {"error": {"message": "No suitable model is currently running."}})
            return self.send_json(200, info)
        if method == "GET" and p == "/v1/videos":
            return self.send_json(200, {"object": "list", "data": [{k: x for k, x in v.items() if k != "looks"} for v in st.videos.values()]})
        if method == "POST" and p == "/v1/videos":
            b = self.body
            if not str(b.get("prompt") or "").strip():
                return self.send_json(400, {"error": {"message": "prompt must be a non-empty string", "type": "invalid_request_error", "param": "prompt"}})
            if b.get("model") not in st.running:
                return self.send_json(503, {"error": {"message": "No suitable model is currently running."}})
            vid = f"video_{len(st.videos) + 1:032x}"
            sizes = [f"{c['width']}x{c['height']}" for c in info["canvases"]]
            err = None if b.get("size") in sizes else {"code": "invalid_request", "message": f"this model was exported for [{', '.join(sizes)}], got {b.get('size')}"}
            if grid:
                clip, why = grid_clip(b)
                if not err and why:
                    err = {"code": "invalid_request", "message": why}
            else:
                secs = int(b.get("seconds") or 4)
                clip = {"seconds": str(secs), "frames": secs * 24 + 1, "fps": 24}
                if not err and secs > VIDEO_MAX_SECONDS:  # accepted, then failed within seconds
                    err = {"code": "invalid_request", "message": f"no exported bucket fits a request needing [audio={secs * 81}, cond_video=0, target_video={secs * 2808}]"}
            if not err and st.flags.get("video_no_room"):  # the NPU had no room for the weights (#90)
                err = {"code": "internal_error", "message": "Weight installation failed at 0x7f3a2c000000: status=UNINITIALIZED(1)"}
            st.videos[vid] = {"id": vid, "object": "video", "model": b["model"], "status": "queued", "progress": 0, "size": b.get("size"),
                              **clip, "error": err, "looks": 0, "created_at": int(time.time())}
            return self.send_json(200, {k: v for k, v in st.videos[vid].items() if k != "looks"})
        v = st.videos.get(parts[2]) if len(parts) > 2 else None
        if not v:
            return self.send_json(404, {"error": {"message": "video not found", "type": "not_found"}})
        if method == "DELETE" and len(parts) == 3:
            del st.videos[v["id"]]
            return self.send_json(200, {"id": v["id"], "object": "video.deleted", "deleted": True})
        if method == "GET" and self.take("video_flaky"):  # the link drops for a few requests
            return self.send_json(502, {"error": {"message": "Bad gateway"}})
        if method == "GET" and len(parts) == 3:
            v["looks"] += 1
            if v["status"] != "cancelled" and not st.flags.get("video_hold"):  # video_hold: renders until cancelled
                v["status"], v["progress"] = ("failed", 0) if v["error"] else ("completed", 100) if v["looks"] > 1 else ("in_progress", 50)
                if v["status"] == "completed":
                    v.update(rendered_length(0, v["frames"]) if grid else rendered_length(int(v["seconds"])), fps=24)
            return self.send_json(200, {k: x for k, x in v.items() if k != "looks"})
        if method == "GET" and parts[3:] == ["content"]:
            if self.take("content_flaky"):
                return self.send_json(503, {"error": {"message": "Service unavailable"}})
            if v["status"] != "completed":
                return self.send_json(409, {"error": {"message": "video is not ready"}})
            return self.send_bytes(200, MP4, "video/mp4")
        return self.send_json(404, {"error": {"message": f"Unknown video path: /{'/'.join(parts[2:])}", "type": "not_found"}})

    def music(self, method, p):
        st = self.st
        if method == "GET" and p in ("/v1/music/info", "/v1/music/sessions", "/v1/sessions"):
            if p == "/v1/music/info":
                named = (self.query.get("model") or [None])[0]
                if not named:
                    return self.send_json(200, {"models": [m["id"] for m in CATALOG if m["type"] == "Music Generation"]})
                if named not in st.running:
                    return self.send_json(503, {"error": {"message": "No suitable model is currently running."}})
                if named not in MUSIC_INFO:
                    return self.send_json(400, {"error": {"message": f"Model '{named}' does not support music."}})
                return self.send_json(200, {**MUSIC_INFO[named], "model": named})
            return self.send_json(200, {"sessions": [{"session_id": s, "status": v, "progress": 1.0, "metadata": {}, **{"model_id": None, "route": None, "created_at": time.time()}, **st.session_meta.get(s, {})}
                                                     for s, v in st.sessions.items()]})
        if method == "GET" and (m := re.fullmatch(r"/v1/music/sessions/([\w-]+)/download", p)):
            return self.send_bytes(200, MP3, "audio/mpeg")
        if method == "DELETE" and (m := re.fullmatch(r"/v1/music/sessions/([\w-]+)", p)):
            st.sessions.pop(m.group(1), None)
            return self.send_json(200, {"message": f"Session {m.group(1)} deleted"})
        if method == "DELETE" and (m := re.fullmatch(r"/v1/sessions/([\w-]+)", p)):
            st.sessions.pop(m.group(1), None)
            return self.send_json(200, {"success": True})
        if method == "POST" and p == "/v1/music/generate/wav" and st.flags.get("no_music_gateway"):
            return self.send_json(404, {"detail": "Not Found"})
        if method == "POST" and p in ("/v1/music/generate/wav", "/v1/generate/wav"):
            if p == "/v1/music/generate/wav":  # the gateway keeps a session for each loop
                sid = self.new_session("completed")
                st.session_meta[sid] = {"model_id": self.body.get("model"), "route": "generate_wav", "created_at": time.time()}
            return self.send_bytes(200, WAV, "audio/wav")
        if method == "POST" and p.startswith("/v1/music/generate/") and self.body.get("model") == "Fake/YuE2":
            return self.send_json(400, {"error": {"code": "unsupported_feature", "message": "YuE2 preview generation is not implemented"}})  # 0.1.38
        if method == "POST" and p.startswith("/v1/music/generate/") and str(self.body.get("model", "")).startswith("ACE-Step/"):
            return self.send_json(500, {"success": False, "audio_data": None, "error": "AceStep preview generation is not implemented"})  # TiinyOS 0.1.36
        if method == "POST" and p == "/v1/music/generate" and self.body.get("model") in PLAIN_SONG:
            # like the real ones: only the common keys at the top of config; AceStep's own go nested in config.ace_step
            config = self.body.get("config") or {}
            extra = [k for k in config if k not in COMMON_SONG_KEYS and not (k == "ace_step" and self.body["model"].startswith("ACE-Step/"))]
            if extra:
                return self.send_json(400, {"success": False, "audio_data": None, "error": f"Extra inputs are not permitted in config: {extra[0]}", "error_code": "INVALID_REQUEST"})
            if self.body["model"] == "Fake/YuE2" and config.get("generation_type", "mixed") != "mixed":  # 0.1.38
                return self.send_json(400, {"success": False, "audio_data": None, "error": "YuE2 produces one stereo mix; generation_type must be mixed", "error_code": "INVALID_REQUEST"})
            if not isinstance((config.get("ace_step") or {}).get("bpm", 0), (int, float)):
                return self.send_json(400, {"success": False, "audio_data": None, "error": "type must be number, but is string", "error_code": "INVALID_REQUEST"})
        if method == "POST" and p == "/v1/music/generate" and self.body.get("model") in PLAIN_SONG and st.flags.get("song_answer_lost"):
            # the song finishes on the device, but its answer never reaches the studio (a dropped connection, #91)
            sid = self.new_session("completed")
            st.session_meta[sid] = {"model_id": self.body.get("model"), "route": "generate", "created_at": time.time()}
            time.sleep(float(st.flags["song_answer_lost"]))
            self.close_connection = True
            return
        if method == "POST" and p == "/v1/music/generate" and "SongGeneration" in str(self.body.get("model")):
            # docs/DEVICE-API.md: plain /generate fails for SongGeneration (it wants /generate/preview and /resume)
            return self.send_json(404, {"detail": "Session not found"})
        if method == "POST" and p in ("/v1/music/generate", "/v1/music/generate/preview", "/v1/music/generate/resume", "/v1/generate"):
            cfg = self.body.get("config") if isinstance(self.body.get("config"), dict) else self.body
            if cfg.get("reference_audio_base64") and self.body.get("model") == "Fake/SongGeneration-v2":
                with wave.open(io.BytesIO(base64.b64decode(cfg["reference_audio_base64"]))) as ref:  # SongGeneration: 10 s at least
                    if ref.getnframes() / ref.getframerate() < 10:
                        return self.send_json(500, {"success": False, "audio_data": None, "error": "Request failed"})
            if p == "/v1/music/generate" and self.body.get("model") in PLAIN_SONG:
                # a plain-gateway song's session is listed only while it's completed, and gone once the answer was sent
                st.plain_songs += 1
                return self.send_json(200, self.song(f"plain-{st.plain_songs}"))
            sid = self.body.get("session_id") or self.new_session("completed")
            st.sessions[sid] = "completed"
            st.session_meta.setdefault(sid, {"model_id": self.body.get("model"), "route": p.rsplit("/", 1)[-1] if p != "/v1/music/generate" else "generate", "created_at": time.time()})
            return self.send_json(200, self.song(sid))
        self.err(404, "endpoint not found")

    def new_session(self, status):
        n = len(self.st.sessions) + 1
        while f"sess-{n}" in self.st.sessions:
            n += 1
        self.st.sessions[f"sess-{n}"] = status
        return f"sess-{n}"

    def tasks3d(self, method, p):
        st = self.st
        named = (self.query.get("model") or [None])[0]  # the gateway picks the 3D model by ?model=
        trellis = named == TRELLIS if named else TRELLIS in st.running
        if method == "GET" and p == "/v1/3d/capabilities":
            return self.send_json(200, {"status": "success", "data": TRELLIS_CAPS if trellis else HUNYUAN_CAPS})
        if method == "POST" and p in ("/v1/3d/tasks", "/v1/tasks"):
            multi = self.multi or {}
            stage = multi.get("fields", {}).get("stage") or "shape"
            if trellis:  # like the real one: refuse a missing input, and params the stage doesn't list
                spec = TRELLIS_CAPS["stage_specs"].get(stage, {})
                refs = json.loads(multi.get("fields", {}).get("input_refs") or "{}")
                for name, r in refs.items():
                    if not (isinstance(r, dict) and r.get("task_id") in st.tasks and r.get("artifact_id")):
                        return self.send_json(400, {"error": f"Input reference {name} requires task_id and artifact_id", "error_code": "INVALID_REQUEST"})
                for name in spec.get("required_inputs", []):
                    if name not in refs and FORM_FIELD.get(name, name) not in multi.get("files", {}):
                        return self.send_json(400, {"error": f"Missing stage input '{name}'", "error_code": "INVALID_REQUEST"})
                extra = set(json.loads(multi.get("fields", {}).get("params") or "{}")) - set(spec.get("params", {})) - set(spec.get("controls", []))
                if extra:
                    return self.send_json(400, {"error": f"Unknown params for {stage}: {sorted(extra)}", "error_code": "INVALID_REQUEST"})
            tid = f"task-{len(st.tasks) + 1}"
            st.tasks[tid] = {"stage": stage, "polls": 0, "cancelled": False, "trellis": trellis}
            return self.send_json(200, {"data": {"task_id": tid, "status": "queued"}})
        m = re.fullmatch(r"/v1/(?:3d/)?tasks/([\w-]+)/artifacts/([\w:.-]+)", p)
        if method == "GET" and m:
            if self.take("artifact_flaky"):  # the next n artifact fetches get a 502
                return self.err(502, "bad gateway")
            t = st.tasks.get(m.group(1))
            art = next((a for i, a in enumerate(TRELLIS_OUT.get(t["stage"], []) if t else []) if f"{m.group(1)}-{i}" == unquote(m.group(2))), None)
            return self.send_bytes(200, art[2], "application/octet-stream") if art else self.err(404, "artifact not found")
        m = re.fullmatch(r"/v1/(?:3d/)?tasks/([\w-]+)(/cancel)?", p)
        t = st.tasks.get(m.group(1)) if m else None
        if not t:
            return self.err(404, "task not found")
        if method == "POST" and m.group(2):
            t["cancelled"] = not st.flags.get("ignore_cancel")  # ignore_cancel: a device that never stops the task
            return self.send_json(200, {"data": {"task_id": m.group(1), "status": "cancelled"}})
        if method == "GET" and not m.group(2):
            if self.take("task_flaky"):  # a dropped link: the next n polls get a 502 and don't count
                return self.err(502, "bad gateway")
            t["polls"] += 1  # queued -> running -> completed on successive polls
            status = "cancelled" if t["cancelled"] else "running" if t["polls"] < st.flags.get("task_polls", 2) or st.flags.get("task_hold") else "completed"
            if status == "completed" and st.flags.get("fail_stage") == t["stage"]:
                return self.send_json(200, {"data": {"task_id": m.group(1), "status": "failed", "error": "out of memory"}})
            d = {"task_id": m.group(1), "status": status, "progress": 100 if status == "completed" else 40, "message": status}
            if status == "completed" and t.get("trellis"):  # artifacts listed by id, fetched separately
                d["result"] = {"output": {"artifacts": [{"artifact_id": f"{m.group(1)}-{i}", "artifact_type": kind, "filename": name,
                                                         "mime_type": "model/gltf-binary" if name.endswith(".glb") else "application/zip",
                                                         "payload_key": "glb" if kind == "mesh_glb" else "preview_glb" if kind.endswith("_preview") else "artifact"}
                                                        for i, (kind, name, _) in enumerate(TRELLIS_OUT[t["stage"]])],
                                          "metadata": {"stage": t["stage"]}}}
            elif status == "completed" and t["stage"] == "texture" and st.flags.get("rich_texture"):
                d["result"] = {"output": {"artifacts": [{"artifact_type": "material_pbr", "filename": "mat.png", "mime_type": "image/png", "payload_key": "material"},
                                                         {"artifact_type": "mesh_glb", "filename": "textured.glb", "mime_type": "model/gltf-binary", "payload_key": "glb"}],
                                          "material": base64.b64encode(PNG).decode(), "glb": base64.b64encode(GLB + b"tex").decode(), "metadata": {"stage": "texture"}}}
            elif status == "completed":
                d["result"] = {"output": {"artifact_type": "mesh_glb", "filename": f"{t['stage']}.glb", "mime_type": "model/gltf-binary",
                                          "glb": base64.b64encode(GLB).decode(), "metadata": {"stage": t["stage"]}}}
            return self.send_json(200, {"data": d})
        self.err(404, "endpoint not found")


# /v1/3d/capabilities as the real models report them (TiinyOS 0.1.37), trimmed to what the studio reads.
HUNYUAN_CAPS = {"model": "hunyuan3d", "stages": ["background", "shape", "simplify", "texture", "export"],
                "inputs": {"background": ["image"], "shape": ["image"], "simplify": ["mesh"], "texture": ["image", "mesh"],
                           "export": ["material_artifact", "mesh_glb"]},
                "api_schema": "image-to-3d/v2"}
TRELLIS = "microsoft/TRELLIS.2-4B"
TRELLIS_CAPS = {"model": "trellis2", "stages": ["background", "shape", "simplify", "texture", "export"],
                "inputs": {"background": ["image"], "shape": ["image"], "simplify": ["shape_artifact"], "texture": ["shape_artifact"],
                           "export": ["geometry_artifact", "material_artifact", "mesh_glb", "shape_artifact"]},
                "stage_specs": {"background": {"required_inputs": ["image"], "params": {"return_mask": {}}, "controls": []},
                                "shape": {"required_inputs": ["image"], "params": {"pipeline_type": {}}, "controls": ["seed", "output_precision", "inference_quality"]},
                                "simplify": {"required_inputs": ["shape_artifact"], "params": {"simplify": {}, "target_faces": {}}, "controls": ["asset_quality"]},
                                "texture": {"required_inputs": ["shape_artifact"], "params": {"seed": {}, "inference_quality": {}}, "controls": ["seed", "inference_quality"]},
                                "export": {"required_inputs": ["material_artifact", "shape_artifact"], "params": {"output_name": {}, "texture_size": {}},
                                           "controls": ["asset_quality"]}},
                "input_refs": True, "api_schema": "image-to-3d/v2"}
# What each TRELLIS stage returns (artifact type, file, bytes), fetched by id: never inline.
TRELLIS_OUT = {"shape": [("shape", "trellis2_shape.zip", b"PK\x03\x04shape"), ("shape_preview", "trellis2_shape_preview.glb", GLB + b"shape")],
               "simplify": [("geometry", "trellis2_geometry.zip", b"PK\x03\x04geometry"), ("geometry_preview", "trellis2_geometry_preview.glb", GLB + b"geometry")],
               "texture": [("material", "trellis2_texture.zip", b"PK\x03\x04material")],
               "export": [("mesh_glb", "trellis2.glb", GLB + b"trellis")]}
FORM_FIELD = {"material_artifact": "material", "mesh_glb": "mesh"}  # the task form's own names for these inputs


class Server(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], ConnectionError):  # the client hung up (a cancelled or timed-out request)
            return
        super().handle_error(request, client_address)


def make_server(port=0, key="fake-key", launch_delay=0.2, running=(CHAT_MODEL,), host="127.0.0.1"):
    srv = Server((host, port), Handler)
    srv.daemon_threads = True
    srv.state = State(key, launch_delay, running)
    srv.state.port = srv.server_address[1]  # model "containers" answer on the fake's own port
    srv.state.reset()
    return srv


def start(port=0, **kw):
    """Run a fake Tiiny in a thread. Returns (server, base_url); stop it with server.shutdown(); server.server_close()."""
    srv = make_server(port, **kw)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"  # (a Docker container reaches it as host.docker.internal)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--key", default="fake-key")
    ap.add_argument("--launch-delay", type=float, default=0.2)
    a = ap.parse_args()
    srv = make_server(a.port, a.key, a.launch_delay)
    print(f"fake Tiiny on http://127.0.0.1:{srv.server_address[1]} (key {a.key!r})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)

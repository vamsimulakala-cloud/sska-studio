"""SSKA Studio - Created by Mulakaala Veeranjaneya Swamy
Original standalone backend: subtitles (faster-whisper), dubbing (translate+TTS),
mix / convert / burn / extract / mute (ffmpeg), caption templates.
Free deploy: Render free web service (Docker). Honest limits in README.
"""
import os, re, json, shutil, subprocess, tempfile, uuid
from flask import Flask, request, jsonify, send_file
from flask_cors import CORS

app = Flask(__name__)
CORS(app)
MAX_MB = int(os.environ.get("MAX_UPLOAD_MB", "200"))
app.config["MAX_CONTENT_LENGTH"] = MAX_MB * 1024 * 1024
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "tiny")  # tiny=fast/free-tier; small=better
_model = None

def model():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        _model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
    return _model

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])
    return r

def save_upload(f, d):
    ext = os.path.splitext(f.filename or "file")[1][:8] or ".bin"
    p = os.path.join(d, uuid.uuid4().hex + ext)
    f.save(p); return p

def ts(s):
    h, s = divmod(s, 3600); m, s = divmod(s, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}".replace(".", ",")

def to_srt(cues):
    return "\n\n".join(f"{i+1}\n{ts(c['start'])} --> {ts(c['end'])}\n{c['text'].strip()}"
                       for i, c in enumerate(cues)) + "\n"

def transcribe(path, language=None):
    kw = {"beam_size": 1, "vad_filter": True}
    if language and language != "auto":
        kw["language"] = language
    segs, info = model().transcribe(path, **kw)
    cues = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()}
            for s in segs if s.text.strip()]
    return cues, info.language

# ---------- translation (Argos Translate, offline, free) ----------
def translate_text(text, src, dst):
    if not text.strip() or src == dst:
        return text
    try:  # light free translation chain (Render free RAM ki argos/torch heavy)
        from deep_translator import GoogleTranslator
        out = GoogleTranslator(source=src, target=dst).translate(text[:4500])
        if out and "MYMEMORY WARNING" not in out:
            return out
    except Exception:
        pass
    try:
        import requests
        r = requests.get("https://api.mymemory.translated.net/get",
                         params={"q": text[:500], "langpair": f"{src}|{dst}"}, timeout=20)
        out = r.json()["responseData"]["translatedText"]
        if out and "MYMEMORY WARNING" not in out:
            return out
    except Exception:
        pass
    try:
        import argostranslate.package, argostranslate.translate
        installed = argostranslate.translate.get_installed_languages()
        have = {(l.code) for l in installed}
        if src not in have or dst not in have:
            argostranslate.package.update_package_index()
            for pkg in argostranslate.package.get_available_packages():
                if pkg.from_code == src and pkg.to_code == dst:
                    argostranslate.package.install_from_path(pkg.download()); break
            else:  # pivot via English
                if src != "en" and dst != "en":
                    return translate_text(translate_text(text, src, "en"), "en", dst)
                return text
        return argostranslate.translate.translate(text, src, dst)
    except Exception:
        return text  # honest fallback: original text, never fake

# ---------- TTS (Piper voices if present, else espeak-ng) ----------
PIPER_VOICES = {"en": "en_US-lessac-medium", "hi": "hi_IN-priyamvada-medium",
                "te": None}  # no official Piper Telugu voice; espeak-ng te fallback
def tts(text, lang, out_wav):
    voice = PIPER_VOICES.get(lang)
    if voice and shutil.which("piper"):
        vdir = os.environ.get("PIPER_VOICE_DIR", "/app/voices")
        onnx = os.path.join(vdir, voice + ".onnx")
        if os.path.exists(onnx):
            subprocess.run(["piper", "--model", onnx, "--output_file", out_wav],
                           input=text.encode(), check=True, timeout=600)
            return "piper:" + voice
    if shutil.which("espeak-ng"):
        subprocess.run(["espeak-ng", "-v", lang, "-s", "150", "-w", out_wav, text],
                       check=True, timeout=600)
        return "espeak-ng:" + lang
    raise RuntimeError("No TTS engine installed (piper/espeak-ng). See README.")

@app.get("/health")
def health():
    return jsonify(ok=True, app="SSKA Studio",
                   credit="Created by Mulakaala Veeranjaneya Swamy",
                   whisper=WHISPER_MODEL, ffmpeg=bool(shutil.which("ffmpeg")),
                   tts={"piper": bool(shutil.which("piper")),
                        "espeak-ng": bool(shutil.which("espeak-ng"))})

@app.post("/api/subtitles")
def subtitles():
    f = request.files.get("file")
    if not f: return jsonify(error="file kavali"), 400
    lang = request.form.get("language", "auto")
    out_lang = request.form.get("output_language", "")
    with tempfile.TemporaryDirectory() as d:
        p = save_upload(f, d)
        wav = os.path.join(d, "a.wav")
        run(["ffmpeg", "-y", "-i", p, "-vn", "-ac", "1", "-ar", "16000", wav])
        cues, detected = transcribe(wav, lang)
        if out_lang and out_lang != detected:
            for c in cues:
                c["text"] = translate_text(c["text"], detected, out_lang)
        return jsonify(language=detected, cues=cues, srt=to_srt(cues))

@app.post("/api/translate")
def translate():
    j = request.get_json(force=True)
    return jsonify(text=translate_text(j.get("text", ""), j.get("from", "en"), j.get("to", "te")))

@app.post("/api/dub")
def dub():
    """text OR file -> translated voice MP3. form: text/file, from, to"""
    to = request.form.get("to", "en"); src = request.form.get("from", "auto")
    text = request.form.get("text", "").strip()
    with tempfile.TemporaryDirectory() as d:
        if not text and request.files.get("file"):
            p = save_upload(request.files["file"], d)
            wav = os.path.join(d, "a.wav")
            run(["ffmpeg", "-y", "-i", p, "-vn", "-ac", "1", "-ar", "16000", wav])
            cues, detected = transcribe(wav, src if src != "auto" else None)
            src = detected; text = " ".join(c["text"] for c in cues)
        if not text: return jsonify(error="text leda file kavali"), 400
        if src == "auto": src = "en"
        translated = translate_text(text, src, to)
        wav = os.path.join(d, "dub.wav"); engine = tts(translated, to, wav)
        mp3 = os.path.join(d, "dub.mp3")
        run(["ffmpeg", "-y", "-i", wav, "-codec:a", "libmp3lame", "-q:a", "2", mp3])
        resp = send_file(mp3, mimetype="audio/mpeg", as_attachment=True,
                         download_name="sska-dubbing.mp3")
        resp.headers["X-SSKA-Engine"] = engine
        resp.headers["X-SSKA-Text"] = translated[:200].encode("utf-8", "ignore").decode("latin1", "ignore")
        return resp

@app.post("/api/mix")
def mix():
    v, a = request.files.get("video"), request.files.get("audio")
    if not v or not a: return jsonify(error="video + audio rendu kavali"), 400
    mode = request.form.get("mode", "replace")  # replace | mix
    vv = float(request.form.get("video_volume", "0.4"))
    av = float(request.form.get("audio_volume", "1.0"))
    with tempfile.TemporaryDirectory() as d:
        vp, ap = save_upload(v, d), save_upload(a, d)
        out = os.path.join(d, "out.mp4")
        if mode == "mix":
            fc = (f"[0:a]volume={vv}[va];[1:a]volume={av}[aa];"
                  f"[va][aa]amix=inputs=2:duration=first:dropout_transition=0[aout]")
            cmd = ["ffmpeg", "-y", "-i", vp, "-i", ap, "-filter_complex", fc,
                   "-map", "0:v", "-map", "[aout]", "-c:v", "libx264", "-preset", "veryfast",
                   "-c:a", "aac", "-shortest", "-movflags", "+faststart", out]
        else:
            cmd = ["ffmpeg", "-y", "-i", vp, "-i", ap, "-map", "0:v", "-map", "1:a",
                   "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac",
                   "-shortest", "-movflags", "+faststart", out]
        run(cmd)
        return send_file(out, mimetype="video/mp4", as_attachment=True,
                         download_name="sska-mixed-video.mp4")

@app.post("/api/convert")  # webm/any -> MP4 H.264/AAC (gallery-visible)
def convert():
    f = request.files.get("file")
    if not f: return jsonify(error="file kavali"), 400
    with tempfile.TemporaryDirectory() as d:
        p = save_upload(f, d); out = os.path.join(d, "out.mp4")
        run(["ffmpeg", "-y", "-i", p, "-c:v", "libx264", "-preset", "veryfast",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", out])
        return send_file(out, mimetype="video/mp4", as_attachment=True,
                         download_name="sska-video.mp4")

@app.post("/api/burn-subtitles")
def burn():
    v = request.files.get("video"); srt_text = request.form.get("srt", "")
    if not v or not srt_text: return jsonify(error="video + srt kavali"), 400
    with tempfile.TemporaryDirectory() as d:
        vp = save_upload(v, d); sp = os.path.join(d, "subs.srt")
        open(sp, "w", encoding="utf-8").write(srt_text)
        out = os.path.join(d, "out.mp4")
        style = "FontSize=18,PrimaryColour=&HFFFFFF,OutlineColour=&H000000,BorderStyle=3,BackColour=&H80000000"
        run(["ffmpeg", "-y", "-i", vp, "-vf", f"subtitles={sp}:force_style='{style}'",
             "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac",
             "-movflags", "+faststart", out])
        return send_file(out, mimetype="video/mp4", as_attachment=True,
                         download_name="sska-subtitled-video.mp4")

@app.post("/api/extract-audio")
def extract_audio():
    f = request.files.get("file")
    if not f: return jsonify(error="file kavali"), 400
    with tempfile.TemporaryDirectory() as d:
        p = save_upload(f, d); out = os.path.join(d, "audio.mp3")
        run(["ffmpeg", "-y", "-i", p, "-vn", "-codec:a", "libmp3lame", "-q:a", "2", out])
        return send_file(out, mimetype="audio/mpeg", as_attachment=True,
                         download_name="sska-audio.mp3")

@app.post("/api/mute")
def mute():
    f = request.files.get("file")
    if not f: return jsonify(error="file kavali"), 400
    with tempfile.TemporaryDirectory() as d:
        p = save_upload(f, d); out = os.path.join(d, "mute.mp4")
        run(["ffmpeg", "-y", "-i", p, "-an", "-c:v", "libx264", "-preset", "veryfast",
             "-movflags", "+faststart", out])
        return send_file(out, mimetype="video/mp4", as_attachment=True,
                         download_name="sska-mute-video.mp4")

@app.post("/api/caption")
def caption():
    j = request.get_json(force=True); topic = (j.get("topic") or "My Video").strip()
    lang = j.get("language", "en")
    tags = "#" + re.sub(r"[^A-Za-z0-9 ]", "", topic).replace(" ", " #")
    text = (f"{topic} 🔥\nLike 👍 Follow ✅ Share 🔁 cheyandi!\n"
            f"#SSKAStudio {tags} #viral #trending #shorts\n"
            f"Created with SSKA Studio - Created by Mulakaala Veeranjaneya Swamy")
    if lang != "en":
        text = translate_text(text, "en", lang)
    return jsonify(caption=text)

@app.errorhandler(Exception)
def err(e):
    return jsonify(error=str(e)[:500]), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))

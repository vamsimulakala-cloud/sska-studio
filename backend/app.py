"""SSKA Studio - Created by Mulakaala Veeranjaneya Swamy
Original standalone backend: subtitles (faster-whisper), dubbing (translate+TTS),
mix / convert / burn / extract / mute (ffmpeg), caption templates.
Free deploy: Render free web service (Docker). Honest limits in README.
"""
import os, re, json, shutil, subprocess, tempfile, uuid, threading, gc, time
from flask import Flask, request, jsonify, send_file
from flask_cors import CORS

app = Flask(__name__)
CORS(app)
MAX_MB = int(os.environ.get("MAX_UPLOAD_MB", "200"))
app.config["MAX_CONTENT_LENGTH"] = MAX_MB * 1024 * 1024
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "tiny")  # tiny=fast/free-tier; small=better
_model = None
_model_lock = threading.Lock()  # 512MB free tier: never load/run whisper in parallel (OOM -> 502)

def model():  # caller must hold _model_lock
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        _model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8",
                              cpu_threads=1, num_workers=1)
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
    with _model_lock:  # one transcription at a time on free tier
        segs, info = model().transcribe(path, **kw)
        cues = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()}
                for s in segs if s.text.strip()]
    gc.collect()
    return cues, info.language

# ---------- translation (free chain, all languages) ----------
SCRIPT_RANGES={"te":(0x0C00,0x0C7F),"hi":(0x0900,0x097F),"mr":(0x0900,0x097F),
 "ta":(0x0B80,0x0BFF),"kn":(0x0C80,0x0CFF),"ml":(0x0D00,0x0D7F),
 "bn":(0x0980,0x09FF),"gu":(0x0A80,0x0AFF),"pa":(0x0A00,0x0A7F),
 "ur":(0x0600,0x06FF),"ar":(0x0600,0x06FF),"ru":(0x0400,0x04FF),
 "ja":(0x3040,0x30FF),"ko":(0xAC00,0xD7AF),"zh":(0x4E00,0x9FFF)}
def _ok(out,text,dst):
    if not out or not out.strip() or "MYMEMORY WARNING" in out: return False
    if dst in SCRIPT_RANGES:
        lo,hi=SCRIPT_RANGES[dst]
        return any(lo<=ord(c)<=hi for c in out)
    return out.strip().lower()!=text.strip().lower() or dst=="en"
def _gtx(text,src,dst):
    import requests
    r=requests.get("https://translate.googleapis.com/translate_a/single",
        params={"client":"gtx","sl":src,"tl":dst,"dt":"t","q":text[:4500]},
        headers={"User-Agent":"Mozilla/5.0"},timeout=25)
    r.raise_for_status()
    return "".join(seg[0] for seg in r.json()[0] if seg and seg[0])
def translate_text(text, src, dst):
    if not text.strip() or src == dst:
        return text
    src = "auto" if src in ("auto","") else src
    for attempt in range(2):
        try:
            out=_gtx(text,src,dst)
            if _ok(out,text,dst): return out
        except Exception: pass
    try:
        from deep_translator import GoogleTranslator
        out = GoogleTranslator(source=src, target=dst).translate(text[:4500])
        if _ok(out,text,dst): return out
    except Exception: pass
    try:
        import requests
        r = requests.get("https://api.mymemory.translated.net/get",
                         params={"q": text[:500], "langpair": f"{src}|{dst}"}, timeout=20)
        out = r.json()["responseData"]["translatedText"]
        if _ok(out,text,dst): return out
    except Exception: pass
    return text  # honest fallback: original, caller flags translated=False
def translate_cues(cues,src,dst):
    """Batch translate preserving cue count; returns (cues, success_bool)."""
    if not cues or src==dst: return cues, True
    joined="\n".join(c["text"] for c in cues)
    out=translate_text(joined,src,dst)
    lines=[l.strip() for l in out.split("\n")]
    if len(lines)==len(cues) and _ok(out,joined,dst):
        for c,l in zip(cues,lines): c["text"]=l or c["text"]
        return cues, True
    ok=0
    for c in cues:
        t=translate_text(c["text"],src,dst)
        if _ok(t,c["text"],dst): c["text"]=t; ok+=1
    return cues, ok>0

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

@app.get("/")
def root():
    return jsonify(ok=True, app="SSKA Studio",
                   credit="Created by Mulakaala Veeranjaneya Swamy",
                   health="/health")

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
        cues, detected = transcribe(wav, None)  # always auto-detect source
        translated=True
        if out_lang and out_lang != "auto" and out_lang != detected:
            cues, translated = translate_cues(cues, detected, out_lang)
        return jsonify(language=detected, output_language=out_lang or detected,
                       translated=translated, cues=cues, srt=to_srt(cues))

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


# ---------- Video -> 3 Shorts (9:16) ----------
_SHORTS={}  # token -> (dir, expiry)
def _probe_duration(path):
    r=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",path],capture_output=True,text=True,timeout=60)
    return float(r.stdout.strip() or 0)
def _esc_draw(t):
    return t.replace("\\","\\\\").replace(":","\\:").replace("'","\\'").replace("%","\\%").replace("\n"," ")
@app.post("/api/shorts")
def shorts():
    """video -> 3 vertical 9:16 Shorts MP4s with hook caption.
    form: video/file, hook (text), seconds (per short, default 30, 5-60)"""
    v=request.files.get("video") or request.files.get("file")
    if not v: return jsonify(error="video kavali"),400
    hook=(request.form.get("hook") or "WATCH THIS!").strip()[:60]
    try: secs=max(5,min(60,float(request.form.get("seconds","30"))))
    except Exception: secs=30
    token=uuid.uuid4().hex[:16]
    d=tempfile.mkdtemp(prefix="sska-shorts-")
    try:
        vp=save_upload(v,d); dur=_probe_duration(vp)
        if dur<3: return jsonify(error="video chala chinna dhi"),400
        seg=min(secs,dur/3) if dur>=15 else dur/3
        starts=[0,max(0,(dur-seg)/2),max(0,dur-seg)]
        font="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if not os.path.exists(font): font=""
        items=[]
        for i,st in enumerate(starts,1):
            out=os.path.join(d,f"short-{i}.mp4")
            vf=("scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1")
            if hook:
                vf+=f",drawtext={'fontfile='+font+':' if font else ''}text='{_esc_draw(hook)}':fontsize=54:fontcolor=yellow:borderw=4:bordercolor=black:x=(w-text_w)/2:y=60"
            run(["ffmpeg","-y","-ss",str(round(st,2)),"-i",vp,"-t",str(round(seg,2)),
                 "-vf",vf,"-c:v","libx264","-preset","veryfast","-pix_fmt","yuv420p",
                 "-c:a","aac","-movflags","+faststart",out])
            items.append({"n":i,"start":round(st,1),"seconds":round(seg,1),
                          "url":f"/api/shorts/{token}/{i}.mp4","name":f"sska-short-{i}.mp4"})
        _SHORTS[token]=(d,time.time()+3600)
        for k,(dd,exp) in list(_SHORTS.items()):
            if exp<time.time(): shutil.rmtree(dd,ignore_errors=True); _SHORTS.pop(k,None)
        return jsonify(ok=True,hook=hook,shorts=items,
                       credit="Created by Mulakaala Veeranjaneya Swamy")
    except Exception as e:
        shutil.rmtree(d,ignore_errors=True); raise
@app.get("/api/shorts/<token>/<int:n>.mp4")
def short_file(token,n):
    ent=_SHORTS.get(token)
    if not ent or ent[1]<time.time() or n not in (1,2,3):
        return jsonify(error="Short expire ayindi, malli generate cheyandi"),404
    return send_file(os.path.join(ent[0],f"short-{n}.mp4"),mimetype="video/mp4",
                     as_attachment=True,download_name=f"sska-short-{n}.mp4")

@app.errorhandler(Exception)
def err(e):
    return jsonify(error=str(e)[:500]), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))

# SSKA Studio - Created by Mulakaala Veeranjaneya Swamy
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg espeak-ng curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Piper English + Hindi voices (free, rhasspy/piper-voices)
RUN mkdir -p /app/voices && cd /app/voices \
 && curl -sL -O https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx \
 && curl -sL -O https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json \
 && curl -sL -O https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium.onnx \
 && curl -sL -O https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium.onnx.json
COPY app.py .
ENV WHISPER_MODEL=tiny PIPER_VOICE_DIR=/app/voices
CMD ["sh","-c","gunicorn --workers 1 --threads 4 -b 0.0.0.0:$PORT --timeout 1800 app:app"]

# SSKA Studio - Created by Mulakaala Veeranjaneya Swamy
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg espeak-ng curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Bake Whisper tiny into image: runtime download on 512MB free tier caused slow start/OOM 502
ENV HF_HOME=/app/hf WHISPER_MODEL=tiny PIPER_VOICE_DIR=/app/voices \
    OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false \
    PYTHONUNBUFFERED=1 MALLOC_TRIM_THRESHOLD_=65536
RUN python -c "from faster_whisper import WhisperModel; WhisperModel('tiny', device='cpu', compute_type='int8', cpu_threads=1, num_workers=1); print('whisper tiny baked')"
# Piper English + Hindi voices (free, rhasspy/piper-voices)
RUN mkdir -p /app/voices && cd /app/voices \
 && curl -fsSL -O https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx \
 && curl -fsSL -O https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json \
 && curl -fsSL -O https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium.onnx \
 && curl -fsSL -O https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium.onnx.json
COPY app.py .
# 1 worker, 2 threads: health stays alive while one heavy job runs; more threads OOM on free tier
CMD ["sh","-c","gunicorn --workers 1 --threads 2 -b 0.0.0.0:$PORT --timeout 1800 --graceful-timeout 30 app:app"]

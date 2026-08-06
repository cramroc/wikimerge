FROM python:3.12-slim

# unbuffered stdout so container logs stream in real time; no pip cache in the layer
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/opt/hf

WORKDIR /app

# CPU-only torch, installed FIRST and pinned. requirements.txt does not list torch --
# it arrives via sentence-transformers, and the default index would pull the ~2.5 GB
# CUDA build on Linux. Installing the CPU wheel up front means pip later sees the
# requirement as already satisfied. Keep this version in sync with requirements.txt's
# note if sentence-transformers is ever bumped.
RUN pip install torch==2.12.1 --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .
RUN pip install -r requirements.txt

# Bake both model checkpoints into the image so boot is a disk read, not a download,
# and a HuggingFace outage can't break a deploy. Model ids are duplicated from
# src/similarity.py (EMBED_MODEL) and src/nli.py (NLI_MODEL) on purpose: copying src/
# before this layer would make every code edit re-download ~150 MB.
RUN python -c "\
from sentence_transformers import SentenceTransformer, CrossEncoder; \
SentenceTransformer('all-MiniLM-L6-v2'); \
CrossEncoder('cross-encoder/nli-deberta-v3-xsmall')"

# from here on the cache is complete, so never reach for the network at runtime
ENV HF_HUB_OFFLINE=1

COPY . .

# non-root runtime user. /app must stay writable: DeepLTranslator writes its
# translation cache to /app/cache/translations.json (ephemeral, resets each deploy).
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/cache \
    && chown -R appuser:appuser /app /opt/hf
USER appuser

EXPOSE 8000

# shell form so $PORT (injected by Render) expands; 8000 is the local fallback.
# One worker on purpose -- each would hold its own copy of both models in RAM, and
# the in-process rate limiter in app.py only counts correctly with a single process.
# --forwarded-allow-ips='*' makes uvicorn trust the host proxy's X-Forwarded-For, so
# per-IP rate limiting sees real client IPs instead of one shared proxy address.
CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]

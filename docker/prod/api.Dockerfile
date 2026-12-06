# CiteHop API image (card #35): FastAPI + the pinned BGE model baked in, non-root, no network
# needed at run time. Build from the repository root:
#   docker build -f docker/prod/api.Dockerfile -t citehop-api .
FROM python:3.11.14-slim-bookworm AS build
RUN apt-get update && apt-get install -y --no-install-recommends gcc libmariadb-dev pkg-config \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY requirements.txt requirements-ml.txt scripts/cpu_requirements.py ./
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --require-hashes -r requirements.txt \
    && python cpu_requirements.py requirements-ml.txt > requirements-cpu.txt \
    && /opt/venv/bin/pip install --no-cache-dir --require-hashes --no-deps -r requirements-cpu.txt \
    && /opt/venv/bin/pip install --no-cache-dir --no-deps \
         --index-url https://download.pytorch.org/whl/cpu torch==2.15.0
# The model at the exact revision citehop/embed.py pins; checked again at run time.
ENV HF_HOME=/opt/hf
RUN /opt/venv/bin/python -c "from huggingface_hub import snapshot_download; \
snapshot_download('BAAI/bge-base-en-v1.5', revision='a5beb1e3e68b9ab74eb54cfd186867f64f240e1a')"
# The config R cross-encoder at the revision citehop/rerank.py pins (safetensors and tokenizer).
RUN /opt/venv/bin/python -c "from huggingface_hub import snapshot_download; \
snapshot_download('BAAI/bge-reranker-base', revision='2cfc18c9415c912f9d8155881c133215df768a70', \
allow_patterns=['config.json', 'model.safetensors', 'sentencepiece.bpe.model', \
'special_tokens_map.json', 'tokenizer.json', 'tokenizer_config.json'])"

FROM python:3.11.14-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends libmariadb3 curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --home /app citehop
COPY --from=build /opt/venv /opt/venv
COPY --from=build --chown=citehop:citehop /opt/hf /opt/hf
WORKDIR /app
COPY --chown=citehop:citehop citehop ./citehop
COPY --chown=citehop:citehop sql ./sql
COPY --chown=citehop:citehop results ./results
ENV PATH=/opt/venv/bin:$PATH HF_HOME=/opt/hf HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CITEHOP_LOG_FORMAT=json
USER citehop
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=5 \
  CMD curl -fsS http://127.0.0.1:8000/api/v1/health || exit 1
CMD ["uvicorn", "citehop.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--no-server-header"]

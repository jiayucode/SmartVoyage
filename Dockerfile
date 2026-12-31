ARG PYTHON_IMAGE=python:3.12-slim-bookworm
FROM ${PYTHON_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
ENV PIP_INDEX_URL=${PIP_INDEX_URL}

WORKDIR /app

# Install dependencies first so source-only changes reuse the cached layer.
COPY requirements.txt ./
RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements.txt \
    && groupadd --system smartvoyage \
    && useradd --system --gid smartvoyage --create-home smartvoyage

COPY --chown=smartvoyage:smartvoyage . .
RUN mkdir -p /app/logs && chown smartvoyage:smartvoyage /app/logs

USER smartvoyage

EXPOSE 8080

HEALTHCHECK --interval=15s --timeout=5s --start-period=150s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/', timeout=3)"]

# One container supervises the seven existing localhost services; only 8080 is published.
CMD ["python", "start_all.py"]

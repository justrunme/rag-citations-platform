FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RAG_CORPUS_DIR=/app/corpus \
    RAG_BACKEND=bm25 \
    PORT=8080

WORKDIR /app

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin appuser

COPY requirements.txt pyproject.toml setup.py README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir .

COPY corpus ./corpus

RUN chown -R appuser:appuser /app
USER 10001

EXPOSE 8080

CMD ["uvicorn", "rag_platform.api:app", "--host", "0.0.0.0", "--port", "8080"]

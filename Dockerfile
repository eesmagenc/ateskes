# AteşKes backend — Ay 6 · Hafta 22 (Esma)
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1 ORTAM=canli LOG_JSON=true
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
# Backend + Sultan'ın çalışma zamanında gereken modülleri, model ve pilot verisi
COPY backend/ backend/
COPY data-processing/*.py data-processing/
COPY data-processing/modeller/ data-processing/modeller/
COPY data-processing/veri/pilot_marmaris/ data-processing/veri/pilot_marmaris/
COPY data-processing/veri/senaryolar/ data-processing/veri/senaryolar/
COPY data-processing/veri/model/hucreler.csv data-processing/veri/model/hucreler.csv
WORKDIR /app/backend
RUN useradd -m ateskes && chown -R ateskes /app
USER ateskes
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",8000)}/saglik')"
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]

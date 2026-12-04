FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    QC_DB=/app/data/qconcursos.sqlite

WORKDIR /app

COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY qc_dataset.py ./
COPY src ./src
COPY samples ./samples

RUN mkdir -p /app/data /app/capturas /app/exports

ENTRYPOINT ["python", "qc_dataset.py"]
CMD ["--help"]

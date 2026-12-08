FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/srv/gpdb/backend
WORKDIR /srv/gpdb
COPY backend/requirements.txt backend/requirements.txt
COPY etl/requirements.txt etl/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt -r etl/requirements.txt
COPY backend/app/ backend/app/
COPY backend/wsgi.py backend/gunicorn.conf.py backend/
COPY docs/api/openapi.yaml docs/api/openapi.yaml
COPY db/ db/
COPY etl/ etl/
COPY data/snapshot/ data/snapshot/
EXPOSE 8000
CMD ["gunicorn", "-c", "backend/gunicorn.conf.py", "wsgi:app"]

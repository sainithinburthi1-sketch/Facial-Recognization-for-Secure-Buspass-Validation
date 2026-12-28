FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 BUSPASS_DB=/var/lib/buspass/buspass.sqlite3
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 tzdata && rm -rf /var/lib/apt/lists/* && useradd --system --create-home --uid 10001 buspass && mkdir -p /var/lib/buspass /app/instance && chown buspass:buspass /var/lib/buspass /app/instance
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY portals.py setup_face_models.py app.py browser_models.py postgres.py database.py face_engine.py seed_data.py demo_data.py public_demo.py ./
COPY templates ./templates
COPY static ./static
RUN python browser_models.py && chmod -R a+rX static/face-v1
USER buspass
EXPOSE 8000
VOLUME ["/var/lib/buspass"]
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"
CMD ["gunicorn","--bind","0.0.0.0:8000","--workers","1","--threads","4","--timeout","60","app:create_app()"]

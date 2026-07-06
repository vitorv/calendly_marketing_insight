# Streamlit dashboard image (for ECS Fargate — wired up in Phase 6).
FROM python:3.11-slim

WORKDIR /app

# No AWS credentials in the image — the ECS task role (or local creds) supplies them.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8501/_stcore/health').status==200 else 1)" || exit 1

ENTRYPOINT ["streamlit", "run", "app.py", \
  "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]

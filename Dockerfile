FROM python:3.11-slim

WORKDIR /app
COPY pyproject.toml README.md ./
COPY *.py ./
COPY data ./data
COPY web ./web
COPY n8n/capture-linkedin-job.js ./n8n/capture-linkedin-job.js
RUN pip install --no-cache-dir "numpy>=2.4.6" "pypdf>=6.11.0" "psycopg[binary]>=3.2"

EXPOSE 8001
CMD ["python", "application_api.py"]
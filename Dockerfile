FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8 TZ=Asia/Seoul
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY napum ./napum
COPY mcp_server.py server.py run.py ./
COPY samples ./samples
COPY web ./web
EXPOSE 8000
CMD ["sh", "-c", "python -m uvicorn server:app --host 0.0.0.0 --port ${PORT:-8000}"]

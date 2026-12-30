# 빌더에 호스팅하는 MCP 서버 전용 이미지.
# 웹 화면(server.py)은 Render가 render.yaml로 따로 배포하므로 여기서는 띄우지 않는다.
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8 TZ=Asia/Seoul
COPY requirements-mcp.txt .
RUN pip install --no-cache-dir -r requirements-mcp.txt
COPY napum ./napum
# 에이전트를 부르는 웹 전용 모듈(사진 판독·상담)은 이미지에 넣지 않는다
RUN rm -f napum/agent.py napum/ocr.py napum/chat.py
COPY mcp_server.py mcp_app.py ./
EXPOSE 8000
CMD ["sh", "-c", "python -m uvicorn mcp_app:app --host 0.0.0.0 --port ${PORT:-8000}"]

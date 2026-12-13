FROM node:22-slim AS ui
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY scout/ ./scout/
COPY samples/ ./samples/
COPY WRITEUP.md .
COPY --from=ui /app/frontend/dist ./frontend/dist
USER 10001
EXPOSE 8000
CMD ["python","-m","uvicorn","scout.api:app","--host","0.0.0.0","--port","8000"]

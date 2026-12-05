FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
WORKDIR /app/backend
ENV PYTHONUNBUFFERED=1
CMD exec python -m uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080}
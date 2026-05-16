FROM python:3.11-slim
WORKDIR /app
RUN pip install flask --no-cache-dir
COPY app.py .
ENV DB_PATH=/data/signals.db
CMD ["python", "-u", "app.py"]

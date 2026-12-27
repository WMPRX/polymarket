FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1
HEALTHCHECK --interval=2m --timeout=15s --start-period=2m CMD ["python", "-m", "polybot", "health"]
CMD ["python", "-m", "polybot", "live"]

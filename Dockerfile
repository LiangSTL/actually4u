FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV HOST=0.0.0.0
EXPOSE 8765
CMD ["python", "-m", "app.cli", "serve"]

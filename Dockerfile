FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8 HOST=0.0.0.0
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY common ./common
COPY lab1_a2a ./lab1_a2a
COPY lab2_cicd ./lab2_cicd
COPY lab3_memory ./lab3_memory
CMD ["python", "-m", "lab1_a2a.servers", "ops"]

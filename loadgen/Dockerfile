FROM python:3.11-alpine

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 仅使用 Python 标准库，无第三方依赖
COPY loadgen.py /app/loadgen.py
RUN chmod +x /app/loadgen.py

ENTRYPOINT ["python", "-u", "/app/loadgen.py"]

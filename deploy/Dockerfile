# 构建阶段
FROM python:3.11-slim AS builder
WORKDIR /app
COPY requirements.txt .
RUN pip wheel --no-cache-dir --no-deps --wheel-dir /app/wheels -r requirements.txt

# 运行阶段
FROM python:3.11-slim
WORKDIR /app

# 安装系统依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    tzdata \
    && rm -rf /var/lib/apt/lists/*

# 时区配置
ENV TZ=Asia/Shanghai

# 非root用户运行
RUN groupadd -r appuser && useradd -r -g appuser appuser

# 复制依赖与代码
COPY --from=builder /app/wheels /wheels
RUN pip install --no-cache /wheels/*
COPY . .

# 数据目录权限
RUN mkdir -p /app/data /app/logs && chown -R appuser:appuser /app
USER appuser

# 健康检查
HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
    CMD python -c "from app.utils.health_check import health_check; import sys; sys.exit(0 if health_check() else 1)"

# 程序入口
CMD ["python", "app/main.py"]

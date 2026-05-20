# ==========================================
# JKG 战队数据平台 · Docker 镜像
# 基于 python:3.11-slim
# ==========================================
FROM python:3.11-slim

WORKDIR /app

# 安装系统依赖（用于 supabase 等库的编译）
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# 安装 Python 依赖
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制后端代码
COPY backend/ ./backend/

# 复制前端静态文件
COPY frontend/ ./frontend/

# 暴露端口
EXPOSE 8000

# 启动 uvicorn，同时 serve API 和静态文件
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]

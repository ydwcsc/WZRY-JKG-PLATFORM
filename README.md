# 🏆 JKG 战队数据平台

> Hangzhou JK Gaming — 王者荣耀战队数据管理与分析平台

![JKG 首页截图](frontend/logo.jpeg)

## 功能一览

- **战报自动录入** — 上传对局截图，OCR 自动识别 KDA 页和详细数据页，提取全部 10 名玩家数据
- **战队总览** — 总场次、胜率、成员出勤率、近期战绩一目了然
- **成员详情** — 单人 KDA、胜率、场均伤害、英雄使用分布、评分趋势
- **数据中心** — 多成员对比雷达图、多指标筛选、时间范围过滤
- **数据管理** — 查看、修改、删除已保存的场次数据
- **多账号支持** — 同一成员可绑定多个游戏昵称，分别查看各账号数据

## 技术栈

| 层级 | 技术 | 说明 |
|------|------|------|
| **后端** | [FastAPI](https://fastapi.tiangolo.com/) (Python 3.11) | RESTful API |
| **数据库** | [Supabase](https://supabase.com/) (PostgreSQL) | 云数据库，开箱即用 |
| **OCR 识别** | GPT-4o / 通义千问 Qwen-VL-Plus | 截图内容提取 |
| **前端** | 原生 HTML + JavaScript | 零依赖，Chart.js 可视化 |
| **图表** | [Chart.js](https://www.chartjs.org/) | 雷达图、趋势图、饼图 |
| **部署** | Docker / Railway | 一键部署，云原生 |

## 项目目录结构

```
code/
├── Dockerfile              # Docker 镜像构建文件
├── docker-compose.yml      # Docker Compose 配置
├── railway.json            # Railway 部署配置
├── README.md               # 本文件
│
├── backend/                # 后端 API 服务
│   ├── main.py             # FastAPI 入口（含静态文件挂载）
│   ├── config.py           # 配置（pydantic-settings）
│   ├── database.py         # Supabase 数据库连接
│   ├── auth.py             # 密码验证
│   ├── requirements.txt    # Python 依赖
│   ├── .env                # 环境变量（敏感信息，不入库）
│   ├── .env.example        # 环境变量模版
│   ├── routers/
│   │   ├── upload.py       # 战报上传与 OCR 识别
│   │   └── stats.py        # 数据统计 API（战队/成员/雷达图/趋势）
│   └── services/
│       ├── vision.py       # OCR 视觉识别服务（GPT-4o / Qwen-VL）
│       └── hero_positions.py  # 英雄位置映射
│
├── frontend/               # 前端静态页面
│   ├── index.html          # 战队总览首页
│   ├── datacenter.html     # 数据中心（雷达图对比）
│   ├── member.html         # 成员详情页
│   ├── manage.html         # 数据管理页
│   ├── upload.html         # 战报批量上传页
│   ├── logo.jpeg           # 战队标志
│   ├── chart.umd.min.js    # Chart.js 库
│   └── avatars/            # 成员头像
│       └── original/       # 头像原图备份
│
└── supabase/
    └── schema.sql          # 数据库建表 SQL
```

## 本地部署

### 前置要求

- Python 3.11+
- 一个 [Supabase](https://supabase.com/) 项目（免费 tier 即可）
- 一个 OpenAI API Key 或 Dashscope API Key（用于 OCR 识别）

### 1. 克隆项目

```bash
git clone https://github.com/your-username/jkg-platform.git
cd jkg-platform/code
```

### 2. 初始化数据库

打开 Supabase 项目的 SQL Editor，执行 `supabase/schema.sql` 中的建表语句。

### 3. 配置环境变量

```bash
cp backend/.env.example backend/.env
```

编辑 `backend/.env`，填入你的配置：

```
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=你的 Supabase 服务端密钥（service_role key）
OPENAI_API_KEY=sk-...          # GPT-4o 用于 OCR
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o
DASHSCOPE_API_KEY=sk-...       # 通义千问（备选 OCR）
UPLOAD_PASSWORD=jkgnb          # 上传/管理页的密码
```

### 4. 启动（一键）

```bash
cd backend
python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

打开浏览器访问 `http://localhost:8000` 即可使用。

> 默认后端 serve 前端页面：`localhost:8000` 同时提供 API 和前端。
> 本地开发时可单独 serve 前端（如 `npx serve ../frontend` 端口 3000），API 会自动请求 `localhost:8000`。

## Docker 部署

### 构建并启动

```bash
cd code
docker-compose up -d
```

访问 `http://localhost:8000`。

### 仅构建镜像

```bash
docker build -t jkg-platform .
docker run -d -p 8000:8000 --env-file backend/.env jkg-platform
```

## 云端部署

### Railway（推荐）

[![Deploy on Railway](https://railway.app/button.svg)](https://railway.app/template/your-template)

1. Fork 本项目到你的 GitHub
2. 在 Railway 中点击 **New Project → Deploy from GitHub repo**
3. 选择你的 fork，Railway 会自动检测 `Dockerfile` 并构建
4. 在 Railway Dashboard 中设置环境变量（对应 `backend/.env` 的全部字段）
5. 部署完成！Railway 会分配一个 `*.railway.app` 域名

### Render

1. 在 Render 中新建 **Web Service**
2. 选择你的 GitHub repo
3. **Runtime**: Docker
4. **Start Command**: `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`
5. **Health Check Path**: `/health`
6. 添加环境变量（同上）
7. 部署

### 其他平台

本项目使用 Dockerfile 部署，任何支持 Docker 的云平台（Fly.io、Google Cloud Run、AWS ECS 等）均可一键部署。

## OCR 服务配置

系统支持两种 OCR 引擎，通过环境变量自动切换：

### GPT-4o（推荐）

```env
OPENAI_API_KEY=sk-...
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o
```

`OPENAI_BASE_URL` 可配置为任意兼容 OpenAI API 的代理地址，例如：

```env
OPENAI_BASE_URL=https://right.codes/codex-pro/v1
```

### 通义千问 Qwen-VL（备选）

当 `OPENAI_API_KEY` 为空时，自动回退到 Dashscope Qwen-VL-Plus：

```env
DASHSCOPE_API_KEY=sk-...
```

### 配置生效顺序

1. 如果 `OPENAI_API_KEY` 非空 — 使用 OpenAI 协议（GPT-4o 或自定义模型）
2. 如果 `OPENAI_API_KEY` 为空且 `DASHSCOPE_API_KEY` 非空 — 使用通义千问 Qwen-VL-Plus
3. 两者都为空 — OCR 功能不可用

## 开发指南

### API 健康检查

```bash
curl http://localhost:8000/health
# {"status": "ok"}
```

### 主要 API 端点

| 路径 | 说明 |
|------|------|
| `GET /health` | 健康检查 |
| `GET /api/stats/team` | 战队整体数据 |
| `GET /api/stats/members` | 全员数据汇总 |
| `GET /api/stats/member/{id}` | 单人基础数据 |
| `GET /api/stats/member/{id}/detailed` | 单人综合数据（含位置/账号分解） |
| `GET /api/stats/member/{id}/trend` | 单人指标趋势 |
| `GET /api/stats/radar` | 多人雷达图对比 |
| `GET /api/stats/metrics` | 可用指标列表 |
| `POST /api/upload/batch` | 批量识别战报截图 |
| `POST /api/upload/batch_save` | 保存识别结果 |
| `GET /api/upload/sessions` | 已保存场次列表 |

## 开源协议

MIT License

---

**JKG 战队数据平台** — 用 AI 让战队数据管理更简单。

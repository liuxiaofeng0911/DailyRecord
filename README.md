# 每日记录 DailyRecord

自托管的个人生活日记：每天一条记录，写下文字、心情、标签与照片，随时回看。

当前版本：`1.0.0`（以仓库根目录 `VERSION` 为准）。

## 功能特性

- **每日记录**：文字、心情、标签、照片/视频；支持粘贴截图与移动端拍照；正文可一键让 AI 生成草稿（不自动入库）
- **照片管理**：优先存 Immich，未配置或失败时自动落本地目录；软删除进回收站，保留天数可在系统设置修改（默认 30 天）
- **回顾统计**：时间线筛选、年度热力图、连续记录天数、标签统计；周/月/年回顾按周期生成并缓存
- **人物视图**：复用 Immich 已有人脸，按人回看照片与当天正文，人名可改
- **地图视图**：按坐标打点直达当天，支持「按范围找照片」；瓦片由后端同源代理
- **事件聚合**：相邻日期按城市/距离聚类，AI 归纳事件名，卡片串联多天
- **组织共享**：成员双向确认后互相可见，组织可整体暂停
- **多用户与权限**：注册模式（关闭/开放/邀请码）、角色菜单、会话管理与在线撤销
- **AI 注释（可选）**：接入本地 Ollama 后，照片/视频自动生成配图说明与关键词，可按日期范围批量补注释；结果只写照片，不追加到正文
- **独立搜索**：正文 / 照片说明 / 关键词检索，可选「语义检索」（pgvector 天级向量 + 关键词融合）
- **历史回填**：批量导入旧照片，按 EXIF 自动归日，读不到时间的进入「待归日」批量指派
- **数据导出**：JSON / Markdown；照片库资产 ID 默认不导出，照片说明可关闭
- **PWA**：可添加到手机主屏幕，全屏打开；有新版本时先提示再刷新

## 技术栈

| 模块 | 技术 | 职责 |
| --- | --- | --- |
| `frontend` | Vue 3 · Vuex · Vue Router · antdv-next · ECharts · Leaflet · Vite · vite-plugin-pwa | 页面、组件、状态、地图与 PWA |
| `backend` | FastAPI · SQLAlchemy 2.0 · Alembic · PostgreSQL 16（+pgvector） · Redis | 认证、记录、照片、共享、检索、统计、导出 |
| 可选能力 | Immich 照片库 · Ollama（视觉/文本/向量模型） | 照片库、AI 注释、草稿、事件命名、语义索引 |
| `deploy` / `docker-compose.yml` | Nginx · Docker Compose（postgres / redis / immich-* / api / web） | 网关反代、静态资源、服务编排 |
| `scripts` | Shell / Python | 构建、更新、备份恢复、版本号、密钥、PWA 图标与 Immich 初始化 |

## 快速开始

1. 安装 Docker 与 Docker Compose
2. 准备配置：`cp .env.example .env`，至少填写 `POSTGRES_PASSWORD`、`IMMICH_DB_PASSWORD`、`JWT_SECRET`，并用 `python scripts/gen_keys.py` 生成 RSA 密钥
   - 需要自动开通 Immich 账号时，还要填 `IMMICH_ADMIN_API_KEY` 与 32 字节 Base64 的 `CREDENTIAL_ENCRYPTION_KEY`
   - 备份需要口令：`export BACKUP_PASSPHRASE='至少12位'`（或 `export BACKUP_PASSPHRASE_FILE=/path/to/pass`）
3. 一键构建启动：`sh scripts/build.sh 1.0.0`
4. 浏览器访问 `http://localhost:8080`（对外端口取 `.env` 的 `WEB_PORT`，默认 8080）；HTTPS 入口请走 Cloudflare 隧道，PWA 安装也只在 HTTPS 下可用

本地开发与调试（可与 docker 部署同时运行，端口不冲突）：

| 端 | 默认端口 | 说明 |
| --- | --- | --- |
| docker web | `WEB_PORT`（8080） | 容器内 Nginx + 打包产物 |
| docker api | `API_PORT`（8000） | 仅容器网络内使用，默认不映射到宿主 |
| 本地后端 | `API_PORT`（8000） | `uvicorn --reload`，前端 `/api` 代理到这里 |
| 本地前端 | `VITE_DEV_PORT`（5173） | Vite dev server |

以上端口都可在根目录 `.env` 覆盖，仓库与文档不写死具体部署端口。

后端（IDEA 一键 Debug）：

1. 安装依赖：`cd backend && pip install -r requirements.txt`
2. 新建 Python 运行配置：module name 填 `uvicorn`，parameters 填 `app.main:app --reload --port <与 .env 的 API_PORT 一致>`（默认 8000），working directory 指向 `backend`
3. 直接 Debug 启动。后端会读取**仓库根目录的 `.env`**（`config.py` 里的 `ROOT_ENV`），因此本地调试与 docker 共用同一份配置、同一个数据库
4. 若删掉了根 `.env`，则退回默认值：SQLite `backend/data/diary.db`（首次启动自动建表并写入种子数据），RSA 未配置会自动生成临时密钥

前端：

```bash
cd frontend
npm install
npm run dev    # http://localhost:5173（端口由 .env 的 VITE_DEV_PORT 决定）
```

说明：`.env` 中的地址按**本地宿主视角**填写，数据库端口对应 `PG_HOST_PORT`，Immich / Ollama 默认 `2283` / `11434`；容器内由 `docker-compose.yml` 的 `environment` 覆盖成 `postgres:5432`、`redis:6379`、`immich-server:2283`、`host.docker.internal:11434`。本地调试与 docker 版本读写**同一个数据库**；未接 Immich 时的上传文件分别落在宿主的 `backend/data` 与容器的 `apidata` 卷，不会自动同步。

## 安全与隐私

- 登录态只放在 `HttpOnly` Cookie `dr_token`，前端不持有 Token；`Secure` 跟随请求协议（隧道 HTTPS 带、局域网明文不带）
- 写请求由后端校验 `Origin` 与 `Host` 同源，配合 `SameSite=Lax` 防 CSRF；密码 RSA 加密传输、Argon2id 入库
- 公网只经 Cloudflare 隧道；Web 端口按 `WEB_BIND_ADDR` 显式绑定 IPv4，避免 IPv6 绕过隧道
- 备份整包口令加密（openssl aes-256-cbc + pbkdf2），归档权限 600，口令与备份分开存放
- 导出默认不包含照片库资产 ID；照片 AI 说明可自行关闭
- AI 全部走本地 Ollama，不出网

## 数据库与表结构

数据库脚本只保留**一份初始化建表脚本** `backend/alembic/versions/init_schema.py`，它按 `backend/app/models` 一次性创建全部表并写入种子数据，**不使用增量迁移**。

- 新库：容器启动时执行 `alembic upgrade head`，即跑这一份脚本。
- 改表结构：直接改模型文件，然后重建库；已有库不会被自动加列，需要保留旧数据时请自行迁移。
- 旧库残留的历史版本号会被 `alembic/env.py` 自动清理，再重新执行建表脚本（表已存在时为空操作）。
- 语义检索的 `entry_embedding` 只在 PostgreSQL 且成功创建 `vector` 扩展时建表，其余环境自动降级。

## 目录结构

```text
DailyRecord/
├── backend/     # FastAPI：app/{routers,services,models,schemas}、alembic 建表脚本（仅一份初始化）
├── frontend/    # Vue 3：src/{views,components,api,store,router,layout}、public/icons（PWA 图标）
├── deploy/      # Nginx 配置模板
├── scripts/     # 构建、更新、备份、版本、密钥、PWA 图标与 Immich 初始化
├── docs/        # 本地保留的设计文档（不进版本库）
├── VERSION      # 版本号
└── docker-compose.yml
```

## 常用脚本

| 命令 | 说明 |
| --- | --- |
| `sh scripts/build.sh [版本号] [--check]` | 构建并启动；不指定版本号时递增补丁号 |
| `sh scripts/update.sh [版本号]` | 拉取代码、重建并滚动更新 |
| `sh scripts/backup.sh` | 备份（需 `BACKUP_PASSPHRASE`），产物 `backups/dailyrecord-<时间戳>.tar.gz.enc` |
| `docker compose up -d backup` | 启用 compose 内置每日自动备份（默认 03:40，保留 7 份，口令放 `secrets/backup.pass`） |
| `sh scripts/restore.sh <归档>` | 校验 `.sha256` 后解密恢复数据库与 `apidata` 卷；兼容旧版目录备份 |
| `sh scripts/version.sh [--next｜--set X.Y.Z]` | 查看 / 计算 / 写入版本号 |
| `python scripts/gen_keys.py` | 生成 RSA 密钥对 |
| `python scripts/gen_icons.py` | 由 `scripts/assets/app-icon.png` 生成 PWA 图标 |
| `python scripts/init_immich.py` | 初始化 Immich 管理员与 API Key |

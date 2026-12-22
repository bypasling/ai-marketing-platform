# AI 智能营销与获客系统

个人开源项目。目标是把多来源线索发现、AI 问答、客户识别、CRM、内容生产、营销旅程、广告、GEO、设备协同和归因分析放进同一套可配置平台。

## 当前状态

仓库正在初始化。现阶段已经纳入全功能架构正文、18 个模块和 201 个功能开关目录、示例开关配置、离线开关面板，以及 Python 后端的模块化骨架。

真实平台登录、真实抓取、公开发布、私信发送、广告投放和移动设备操作都必须通过连接器、权限、用途、预算、开关和动作网关复核。本仓库的离线示例不会访问真实平台，也不会自动产生营销动作。

## 商业模式

本项目采用 Open Core 结构。公开仓库提供核心平台、扩展协议、通用适配器、部署模板和测试工具。托管连接器、企业管理、行业知识包、设备云、计费和 SLA 服务放在独立的商业扩展仓库或托管服务中。

扩展边界和许可证建议记录在 [docs/OPEN_CORE.md](docs/OPEN_CORE.md)。商业扩展通过 `ExtensionManifest` 和网络或事件合同接入，核心不直接导入商业扩展的私有 Python 模块。

## 技术组合

- Python 3.13
- FastAPI、Pydantic、SQLAlchemy AsyncIO、Alembic
- PostgreSQL、pgvector、Redis、S3/MinIO
- Temporal 工作流和可重试 Activity
- Vue 3、TypeScript、Vue Flow
- OpenTelemetry、结构化日志和审计事件

## 仓库结构

```text
backend/                 Python API、领域模块、工作流和动作网关
contracts/               OpenAPI、事件契约和功能开关目录
config/                  示例配置和预设
docs/architecture/       架构正文和离线功能开关面板
deploy/                  本地依赖服务和部署模板
scripts/                 本地开发与校验脚本
```

## 本地启动

需要 Python 3.13、PostgreSQL 和可选的 Redis、Temporal、MinIO。

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m uvicorn marketing_platform.main:app --reload
```

健康检查地址为 `http://127.0.0.1:8000/health`。

## 验证

```powershell
python -m compileall backend/src
python -m unittest discover -s backend/tests -p "test_*.py"
```

## 开源说明

仓库发布到 GitHub `bypasling` 账户。开源许可证待维护者单独选择后补入 `LICENSE` 文件。第三方项目仅作为设计参考，使用其代码前必须单独核对许可证、维护状态和商业使用条件。

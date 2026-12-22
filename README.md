# AI 智能营销与获客系统

个人项目，按 Open Core 模式组织。核心可在本机独立运行。可选扩展通过版本化 HTTP 接口提供服务，核心安装、启动和测试都不要求商业仓库或订阅。

**正式许可证暂缓。** 本仓库保留[许可状态说明](LICENSE.pending.md)。当前的代码可见性和接口示例不代表已发布开源许可。

## 现在能做什么

- 用本机唯一账号登录 Vue 控制台，创建、重命名与切换工作区，查看本人角色，修改密码和退出。没有公网注册和邀请入口。
- 管理 18 组、201 个功能开关。支持范围继承、依赖预览、按版本保存、紧急暂停和还原。设置和历史保存在 PostgreSQL 中。开关目录涵盖后续业务规划，开启配置不会直接执行采集、发布或扣费。
- 离线校验扩展清单及其版本、能力和前置功能。校验不会注册扩展、写入授权、连接平台或提交动作。
- 在 Python 中使用扩展注册表、工作区授权和动作网关。HTTP 适配器支持能力探测、提交和回执查询。在线计费、真实平台连接、持久化授权和客户数据处理尚未接入。
- 第三阶段加入个人 AI 获客工作台。它支持产品画像、授权资料导入、可解释线索评分、人工复核、销售跟进和来源漏斗。完整边界与本地验证命令见 [获客工作台说明](docs/ACQUISITION.md)。

## Windows 个人控制台

环境已准备好时，双击根目录的 **[start.cmd](start.cmd)**。首次启动按提示设置个人账号、工作区和至少 12 个字符的密码。密码输入时不显示，不要把密码发送给他人。之后浏览器打开 [本机控制台](http://127.0.0.1:8787/)。使用结束后回到启动窗口按回车或 `Ctrl+C`，等待网页服务和数据库停止。数据留在本机。见[操作和排错说明](docs/PERSONAL_CONSOLE.md)。

从源码重新安装需要 Python 3.13、Node.js 24 和 PostgreSQL 17 二进制工具。指定 `PG_BIN` 为含有 `initdb` 与 `pg_ctl` 的目录即可，无需注册系统服务。检测到本机便携版或已加入 PATH 的工具时可省略。

```powershell
py -3.13 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -e "./backend[dev]"
npm.cmd --prefix apps/web ci --ignore-scripts --no-audit
npm.cmd --prefix apps/web run build
.\start.cmd
```

## 只运行无状态接口

未配置数据库时，健康检查、开关模拟、扩展清单校验仍可独立运行。需要登录的接口会返回 503。以上操作均无需商业仓库、Redis、Temporal 或对象存储。

```powershell
.\backend\.venv\Scripts\python.exe -m uvicorn marketing_platform.main:app --host 127.0.0.1 --port 8000
```

打开 [交互文档](http://127.0.0.1:8000/docs) 或在另一个 PowerShell 窗口验证。

```powershell
$api = 'http://127.0.0.1:8000'
Invoke-RestMethod "$api/health"
Invoke-RestMethod "$api/api/v1/extensions/validate" -Method Post -ContentType 'application/json' -InFile 'extensions/v1/example.json'
$body = '{"key":"publish.schedule","overrides":{"workspace":{"publish.schedule":true,"publish.post":false}}}'
Invoke-RestMethod "$api/api/v1/features/evaluate" -Method Post -ContentType 'application/json' -Body $body
```

示例清单预期返回 `compatible=true`。定时发布会返回 `waiting`，指出缺少前置功能 `publish.post`。开关配置不会改变扩展授权。

## 开发与验证

```powershell
.\scripts\check.ps1
```

该脚本使用项目的 Python 3.13 环境，依次检查暂存区、依赖、编译、Ruff、mypy 和单元测试。完整回归使用 `.\scripts\check.ps1 -Full`，额外构建界面，在新的临时 PostgreSQL 数据库内验证接口、首次启动、重启持久性和 Chromium 交互。先按[前端说明](apps/web/README.md)安装浏览器。其他系统可参考 [CI](.github/workflows/ci.yml) 中的命令。

新增或修改目录依赖时执行 `python scripts/sync_catalog.py`。修改扩展清单模型时执行 `python scripts/export_manifest_schema.py`。请在已安装后端包的 Python 环境中执行，提交生成结果，测试会将生成物与来源进行比对。

## 项目导航

| 入口 | 内容 |
| --- | --- |
| [核心与商业扩展分工](docs/OPEN_CORE.md) | 代码隔离、交付方式、误提交检查和当前限制 |
| [扩展开发协议](extensions/README.md) | 清单、接口、权限、回执和错误处理 |
| [完整架构](docs/architecture/ARCHITECTURE.md) | 从发现、分析、CRM、内容创作到营销旅程、GEO 和归因的全功能设计 |
| [实现说明](docs/architecture/IMPLEMENTATION.md) | Python 进程和下一阶段的建设顺序 |
| [功能清单](contracts/feature-catalog.json) · [离线面板](docs/architecture/feature-studio.html) | 模拟配置，面板下载后可直接打开 |
| [个人控制台](docs/PERSONAL_CONSOLE.md) | 使用步骤、数据位置、权限、HTTP 接口与故障处理 |
| [产品说明](PRODUCT.md) · [界面规范](DESIGN.md) | 个人模式的使用场景、控制台布局、开关状态和交互反馈 |
| [后端](backend/) · [前端](apps/web/) · [部署模板](deploy/) | Python 3.13、FastAPI、Vue 3 与 PostgreSQL。Temporal Worker 和平台连接器仍在规划中 |

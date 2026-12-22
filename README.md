# AI 智能营销与获客系统

个人项目，按 Open Core 模式组织。核心可在本机独立运行。可选扩展通过版本化 HTTP 接口提供服务，核心安装、启动和测试都不要求商业仓库或订阅。

**正式许可证暂缓。** 本仓库保留[许可状态说明](LICENSE.pending.md)。当前的代码可见性和接口示例不代表已发布开源许可。

## 现在能做什么

- 运行 FastAPI，访问健康检查和本地接口文档。
- 预览 18 组、201 个功能开关的继承与静态依赖。目录表示产品设计，业务模块仍在开发中。
- 离线校验扩展清单及其版本、能力和前置功能。校验不会注册扩展、写入授权、连接平台或提交动作。
- 在 Python 中使用扩展注册表、工作区授权和动作网关。HTTP 适配器支持能力探测、提交和回执查询。在线计费、真实平台连接、持久化授权和客户数据处理尚未接入。

## Windows 快速启动

在仓库根目录运行。当前 API 的这些功能无需启动数据库、Redis、Temporal 或对象存储。

```powershell
py -3.13 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -e "./backend[dev]"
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

该脚本使用项目的 Python 3.13 环境，依次检查暂存区、依赖、编译、Ruff、mypy 和测试。任何一步失败都会退出。其他系统安装开发依赖后，可按 [CI](.github/workflows/ci.yml) 中的命令运行。

新增或修改目录依赖时执行 `python scripts/sync_catalog.py`。修改扩展清单模型时执行 `python scripts/export_manifest_schema.py`。请在已安装后端包的 Python 环境中执行，提交生成结果，测试会将生成物与来源进行比对。

## 项目导航

| 入口 | 内容 |
| --- | --- |
| [核心与商业扩展分工](docs/OPEN_CORE.md) | 代码隔离、交付方式、误提交检查和当前限制 |
| [扩展开发协议](extensions/README.md) | 清单、接口、权限、回执和错误处理 |
| [完整架构](docs/architecture/ARCHITECTURE.md) | 从发现、分析、CRM、内容创作到营销旅程、GEO 和归因的全功能设计 |
| [实现说明](docs/architecture/IMPLEMENTATION.md) | Python 进程和下一阶段的建设顺序 |
| [功能清单](contracts/feature-catalog.json) · [离线面板](docs/architecture/feature-studio.html) | 模拟配置，面板下载后可直接打开 |
| [后端](backend/) · [前端](apps/web/) · [部署模板](deploy/) | 后端使用 Python 3.13 和 FastAPI。Vue 控制台、Temporal Worker 和平台连接器处于规划或骨架阶段 |

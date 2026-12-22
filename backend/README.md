# AI 智能营销与获客系统后端

Python 3.13、FastAPI、SQLAlchemy 异步连接、asyncpg 和 Alembic。数据库迁移与静态开关依赖随后端包交付。前端构建文件和本机数据库在包外。

在仓库根目录执行。

```powershell
py -3.13 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -e "./backend[dev]"
.\scripts\check.ps1
```

完整个人模式通过 [start.cmd](../start.cmd) 启动。它会迁移自己的 PostgreSQL 数据库，首次运行在终端创建唯一的本人账号。后端包没有创建账号或授予商业权限的公开 HTTP 接口。

开发期若只需要无状态模拟和扩展清单校验，可运行以下命令。

```powershell
.\backend\.venv\Scripts\python.exe -m uvicorn marketing_platform.main:app --host 127.0.0.1 --port 8000
```

接口说明、会话、角色与数据位置见 [个人控制台](../docs/PERSONAL_CONSOLE.md)。数据库测试用 `scripts/verify_postgres.py`，它创建新的临时数据库并在结束后停止，禁止把个人库用于回归测试。

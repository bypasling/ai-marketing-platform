# 个人控制台前端

Vue 3、TypeScript 和 Vite。界面包括登录、功能开关、变更记录、工作区管理与账号安全。模块名称和说明取自 [功能目录](../../contracts/feature-catalog.json)。实际状态依赖后端会话与当前工作区的 PostgreSQL 配置。

## 本机运行

在仓库根目录执行以下命令。完成构建后，启动器在同一地址提供静态页面和 API。

```powershell
npm.cmd --prefix apps/web ci --ignore-scripts --no-audit
npm.cmd --prefix apps/web run build
.\start.cmd
```

开发服务器可用 `npm.cmd --prefix apps/web run dev`，仅监听回环地址并将 `/api` 代理到本机 8000 端口。需先另行启动已配置的开发 API。日常个人使用直接打开根目录的启动器即可。

## 浏览器测试

在新的电脑上安装 Chromium，或将 `AMP_CHROME` 指向本机兼容的 Chromium 可执行文件。Windows 测试脚本也会检查用户目录中已安装的 Playwright Chromium。

```powershell
.\apps\web\node_modules\.bin\playwright.cmd install chromium
npm.cmd --prefix apps/web run format:check
npm.cmd --prefix apps/web run build
.\backend\.venv\Scripts\python.exe -B -X utf8 scripts/verify_web.py
```

测试工具生成临时凭据和独立数据库，使用随机回环端口。禁止把实际登录密码写入测试参数。测试浏览器使用异地时区，页面统一显示北京时间。

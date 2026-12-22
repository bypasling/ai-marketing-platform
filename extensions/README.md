# 扩展 HTTP 协议 v1

[清单 JSON Schema](v1/manifest.schema.json) 和[最小示例](v1/example.json)可以独立读取。正式许可见[许可状态](../LICENSE.pending.md)。商业实现由服务提供方独立维护。开发核心与运行单元测试均无需商业服务。

## 校验清单

向本机核心的 `POST /api/v1/extensions/validate` 提交示例。该接口只在内存中校验，成功返回扩展标识、协议版本和 `compatible`。无效请求返回 HTTP 422。不会安装扩展、注册服务、请求外部网址或授予访问权限。

清单的 `version` 和 `core_version` 分别按 Python 包版本和版本约束解释。协议版本为整数 1。能力和前置开关各自唯一，前置开关必须出现在核心目录中。清单中的 `license_name` 是提供方填写的描述。JSON Schema 只能校验结构，完整的版本和开关校验由核心执行。

## 服务端接口

| 请求 | 输入 | 成功响应 |
| --- | --- | --- |
| `GET /health` | 无 | `{"status":"ok"}` |
| `GET /manifest` | 无 | 与配置的扩展身份一致的清单 |
| `POST /capabilities/probe` | 工作区、扩展、能力和功能键 | `{"available":true}` |
| `POST /actions/submit` | 探测字段加上目标、幂等键和业务数据 | 回执 |
| `POST /receipts/reconcile` | 工作区、扩展和原幂等键 | 同一幂等键的回执 |

下方为合成请求。各字段由可信后端确定，工作区身份和目标授权还需服务端独立核实。

```json
{
  "workspace_id": "sample-team",
  "extension_id": "example.enrichment",
  "capability": "lead.enrich",
  "feature_key": "lead.enrich",
  "target": "sample-1",
  "idempotency_key": "operation-001",
  "payload": {}
}
```

```json
{
  "idempotency_key": "operation-001",
  "status": "simulated",
  "external_id": "sample-receipt-001"
}
```

模拟结果只用于开发。协议还接受 `submitted`、`completed`、`failed`、`blocked` 和 `unknown`。相同键和参数应返回同一回执，参数变化应返回 409。响应超时、缺失、重定向、非法状态或幂等键不符时，适配器返回 `unknown`，调用方使用原键查询回执。提交接口不会自动重发。

## 在受信任后端中集成

1. 通过服务配置提供独立的 `httpx.AsyncClient`，显式指定服务地址、认证与超时。使用 HTTPS，本机联调可用 HTTP 回环地址。禁止从清单接收服务地址、凭据或执行脚本。
2. 使用 `HttpExtensionAdapter` 绑定扩展和工作区，调用 `manifest()` 后将兼容清单交给 `ExtensionRegistry.register()`。可通过 `health()` 和 `probe()` 检查状态。
3. 根据可信的工作区配置，使用 `ExtensionAccess.grant()` 登记能力、功能键和带时区的到期时刻。缺少授权时默认拒绝。调用 `revoke()` 后下一次提交立即重新检查。
4. 接入工作区的任务将 `ActionGateway` 交给 `WorkspaceGateway`，通过后者的 `submit()` 传入已认证的用户、工作区及可信的目标上下文。工作区层从数据库核对成员权限、最新开关和暂停状态。下层网关再检查扩展授权、`bridge.plugin`、动作功能和全部前置条件。离线协议测试可以直接使用下层网关。保留同一动作的幂等键。
5. 查询已有回执使用 `HttpExtensionAdapter.reconcile()`。服务端仍需验证身份和工作区，只读核对不会重新提交动作。

公开的 `/api/v1/features/evaluate` 只接受开关预览和额外依赖，不能删除内置依赖。接口不接受授权或实际动作请求。生产部署仍需实现相应的账号权限、用途、审计、持久化和预算校验。

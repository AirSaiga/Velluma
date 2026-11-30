# services 分层约束

## 目录职责

- `transport`：底层请求能力与基础地址解析。
- `stream`：SSE/流式协议读取与事件分发。
- `domain`：面向业务语义的 API 适配与组合。

## 依赖方向

- `domain -> stream`
- `domain -> transport`
- `stream -> transport`
- 业务请求优先经 `domain`；`presentation` 禁止直接调用 `transport` 与 `stream`。
- 基础设施 composable 如确需基础地址，可直接依赖 `transport`（现有 `useMapEdit` 先例），不得把 transport 当成业务状态机的新入口。

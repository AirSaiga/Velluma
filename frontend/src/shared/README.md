# shared 约束

## 目录职责

- `types`：跨 feature 复用的稳定类型；`shared/types`（`index.ts`）仍是共享类型的统一入口。
- `utils`：纯函数工具，不依赖运行时业务状态；**按文件深路径引用**（如 `shared/utils/errorText`），不设统一 barrel（原 `shared/index.ts`、`shared/utils/index.ts` 已删除，禁止重建）。

## 使用约束

- shared 不依赖 features。
- shared 不直接依赖 services/domain 业务动作。

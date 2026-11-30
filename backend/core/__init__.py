# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""核心基础设施包。

本文件不提供统一 re-export；请直接导入子模块：
- config.py: 运行时配置（端口持久化、数据/日志目录）
- model_config.py: model_config.json 读写与槽位配置
- dependencies.py: FastAPI 依赖注入（数据库会话与仓储）
- exceptions.py: 业务异常类型
- request_observability.py: 请求级日志与异常处理
"""

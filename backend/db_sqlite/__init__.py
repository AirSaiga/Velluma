# -*- coding: utf-8 -*-
# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""
Velluma - AI Novel Writing Assistant
Copyright (C) 2026 Velluma Project Contributors

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU Affero General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

"""
SQLite 默认数据库路径实现（显式 DATABASE_URL 时仍走 PostgreSQL）。

定位：
- 不设 DATABASE_URL 时，backend/database.py 默认使用 data/velluma.db（SQLite），
  本包提供引擎/pragma、方言类型适配、建表与列迁移、跨方言查询构件。
- 显式 DATABASE_URL=postgresql+asyncpg://… 时走 PG 原路径（pgvector 向量记忆/
  连接池/向量维度迁移全部保留），本包不参与该路径。
- models.py 不做修改：PG 方言类型（UUID/JSONB/Vector）靠 type_compat 的方言编译
  注册在 SQLite 侧等效渲染。

模块地图：
- engine.py        引擎与会话工厂（WAL / busy_timeout / foreign_keys 连接级 pragma）
- type_compat.py   JSONB/Vector → SQLite 的方言编译注册（幂等，import 即生效）
- schema.py        init_db_sqlite：建表 + SQLite 版列迁移 + 数据迁移 + 种子化
- compat_queries.py canon_repository 4 处 PG 专有 JSONB 查询的 SQLite 等价构件
"""

from backend.db_sqlite.engine import build_sqlite_engine, build_sqlite_sessionmaker
from backend.db_sqlite.schema import init_db_sqlite

__all__ = ["build_sqlite_engine", "build_sqlite_sessionmaker", "init_db_sqlite"]

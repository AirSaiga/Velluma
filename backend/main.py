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
StoryWeaver-Core 后端入口模块。

职责：提供 FastAPI 应用实例、路由注册、中间件配置、SPA 静态文件服务。

业务场景：
- 作为 StoryWeaver 长篇小说 AI 写作平台的后端服务器
- 提供 RESTful API 接口供前端调用
- 托管打包后的前端静态资源（SPA 模式）

主要功能：
- 书籍、章节、角色、关系、记忆的 CRUD 接口
- 章节生成工作流（规划→起草→统稿→审阅→精修）
- 向量记忆 RAG 检索
- 实时流式输出（SSE）

依赖项：
- FastAPI: Web 框架
- SQLAlchemy: ORM
- PostgreSQL + pgvector: 数据库
- Uvicorn: ASGI 服务器

使用方式：
- 开发模式: python backend/main.py
- 生产模式: uvicorn backend.main:app --host 0.0.0.0 --port 8000
"""

import asyncio
import logging
import os
import sys
from contextlib import asynccontextmanager
from dotenv import load_dotenv

# 项目根入 sys.path：直启 `python backend/main.py` 时 sys.path[0] 是 backend/
# 目录，backend.* 包不可见（会 ModuleNotFoundError）；launcher 的
# `-m uvicorn backend.main:app` / `-m backend.main` 路径自带项目根不受影响
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

# =============================================================================
# 启动阶段：解决终端编码问题（必须在所有日志配置之前）
# =============================================================================
# 原因：某些部署环境（Docker、WSL、Windows）的 stdout/stderr 默认编码可能不是 UTF-8，
# 这会导致中文日志输出时抛出 UnicodeEncodeError
# 方式：使用 reconfigure(encoding="utf-8") 确保流级别支持 UTF-8，
# 这比重新包装 io.TextIOWrapper 更安全，因为它保留了原始流对象。
sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')

# =============================================================================
# 日志配置（必须在所有导入之前）
# =============================================================================
# 关键：logging.basicConfig() 只在第一次调用时生效
# 如果在其他模块导入后才配置，那些模块的 logger 会使用默认的 WARNING 级别
# 这会导致 INFO 日志不输出

# .env 提前静默加载（load_dotenv 幂等不覆盖已有环境变量；下方主加载点保持
# 不变）——VELLUMA_LOG_LEVEL 写在 .env 里也要在这里生效
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))


def _resolve_log_level() -> int:
    """VELLUMA_LOG_LEVEL（默认 INFO）→ logging 级别；非法值回退 INFO。"""
    raw = (os.getenv("VELLUMA_LOG_LEVEL") or "INFO").strip().upper()
    level = logging.getLevelName(raw)
    return level if isinstance(level, int) else logging.INFO


_ENV_LOG_LEVEL = _resolve_log_level()

logging.basicConfig(
    level=_ENV_LOG_LEVEL,
    format='%(asctime)s - %(name)s - %(levelname)s - [req=%(req_id)s] %(message)s',
    force=True  # 强制重新配置，覆盖已有的配置
)
logger = logging.getLogger(__name__)

# 强制设置根 logger 级别（VELLUMA_LOG_LEVEL=DEBUG 时业务内部链路全部可见）
logging.getLogger().setLevel(_ENV_LOG_LEVEL)

# 按命名空间设置级别：
# - backend* 业务命名空间跟随 VELLUMA_LOG_LEVEL（默认 INFO；翻 DEBUG 后存量
#   logger.debug 全部复活，可看 adaptive/上下文装配内部链路）
# - uvicorn/uvicorn.error 恒 INFO（启动横幅）；uvicorn.access 恒 WARNING——
#   访问行由 [REQ] 中间件行替代（旧行无路由归因且与本行双行重复）
# - httpx/httpcore 恒 WARNING——LLM 外呼行由 client.py 的 [LLM] 行替代
for logger_name, logger_level in [
    ("uvicorn", logging.INFO),
    ("uvicorn.error", logging.INFO),
    ("uvicorn.access", logging.WARNING),
    ("httpx", logging.WARNING),
    ("httpcore", logging.WARNING),
    # DEBUG 开关只管 backend.* 业务日志——三方库的 DEBUG 洪流恒压回 INFO，
    # 否则 VELLUMA_LOG_LEVEL=DEBUG 会被 SQL/事件循环跟踪淹没（jieba 的
    # DEBUG 级别在它被 import 时自设，启动期压不住，属存量启动噪音不处理）
    ("asyncio", logging.INFO),
    ("aiosqlite", logging.INFO),
    ("sqlalchemy", logging.INFO),
    ("backend", _ENV_LOG_LEVEL),
    ("backend.services", _ENV_LOG_LEVEL),
    ("backend.routes", _ENV_LOG_LEVEL),
    ("backend.core", _ENV_LOG_LEVEL),
    ("backend.repositories", _ENV_LOG_LEVEL),
    ("backend.config", _ENV_LOG_LEVEL),
]:
    logging.getLogger(logger_name).setLevel(logger_level)

# 添加全局过滤器，确保 INFO 及以上日志都能输出
class InfoLogFilter(logging.Filter):
    def filter(self, record):
        # 只过滤 DEBUG 级别，允许 INFO 及以上级别输出
        return record.levelno >= _ENV_LOG_LEVEL

# 为根 logger 添加过滤器
root_logger = logging.getLogger()
root_logger.addFilter(InfoLogFilter())

# 请求关联过滤器：必须在任何 backend.core.* import 之前挂上 root handler——
# 过滤器住在零依赖的 backend/logging_context.py（若住在 backend.core 包内，
# import 它本身就会触发包依赖链的 import 期日志，在过滤器挂上前到达 root
# handler，导致 %(req_id)s 格式化 KeyError）。挂上后所有 backend.* 业务日志
# 自动携带 [req=...]，并发请求的日志可归因到具体请求
from backend.logging_context import RequestContextFilter  # noqa: E402

_req_filter = RequestContextFilter()
for _handler in list(root_logger.handlers):
    _handler.addFilter(_req_filter)

from backend.core.request_observability import (  # noqa: E402  (须在日志配置之后)
    RequestLoggingMiddleware,
    register_exception_handlers,
)


# =============================================================================
# Windows asyncio ProactorEventLoop 异常处理器
# =============================================================================
# 用途：静默处理 Windows 上 ProactorEventLoop 的无害连接重置错误
# 背景：Python 3.8+ 在 Windows 上默认使用 ProactorEventLoop，当 SSE 客户端断开时，
#       会在 _call_connection_lost 回调中触发 ConnectionResetError (WinError 10054)
# 影响：此错误发生在连接关闭后的清理阶段，不影响业务逻辑，仅为日志噪音
def _handle_asyncio_exception(loop, context):
    """
    自定义 asyncio 异常处理器，静默处理 Windows 上的无害连接错误。

    静默的错误类型：
    - ConnectionResetError (WinError 10054): 远程主机强迫关闭连接
    - ConnectionAbortedError (WinError 10053): 连接被本地中止
    - OSError: 管道/套接字已关闭时的操作

    其他异常仍会正常记录到日志。
    """
    exception = context.get("exception")
    message = context.get("message", "")

    # 静默处理 Windows ProactorEventLoop 的无害连接错误
    if exception is not None:
        if isinstance(exception, (ConnectionResetError, ConnectionAbortedError)):
            # WinError 10054/10053 - 客户端断开连接，无需处理
            return
        if isinstance(exception, OSError):
            # 检查是否为 Windows 特定的连接错误
            error_code = getattr(exception, "winerror", None) or getattr(exception, "errno", None)
            if error_code in (10054, 10053, 9, 32, 57):  # 常见的连接/管道错误码
                return

    # 其他异常正常记录
    if exception:
        logger.warning(f"[asyncio] 未处理的异常: {message} - {exception}")
    else:
        logger.warning(f"[asyncio] 未处理的事件: {message}")

# 加载环境变量
# 确保在导入其他模块之前加载，以便 database.py 等模块能正确获取配置
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_PATH = os.path.join(BASE_DIR, ".env")
if os.path.exists(ENV_PATH):
    logger.info(f"Loading environment variables from {ENV_PATH}")
    load_dotenv(ENV_PATH)
else:
    logger.warning(f".env file not found at {ENV_PATH}")

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from backend.core.config import save_port as _save_port, find_available_port
from backend.database import init_db
from backend.routes import (
    books_router,
        assets_router,
        chapters_router,
    chapter_entities_router,
    chapter_publishing_router,
    characters_router,
    relationships_router,
    memories_router,
    text_formatting_router,
    chapter_generation_router,
    chapter_optimization_router,
    inspiration_router,
    system_router,
    maps_router,
    style_router,  # CP2.2b 文风体系
)

# V4.0 Canon（作者脑中世界图谱）路由
from backend.routes.canon import router as canon_router
logger.info("[Main] Canon 路由已加载")

# V5.0 World 设定层（地图 + 时间线 + 事件溯源，独立于 Canon）路由
from backend.routes.world import router as world_router
logger.info("[Main] World 路由已加载")

# 辅助层「学着闭嘴」静音清单与宽恕复位（2026-08-25 战略定稿）
from backend.routes.assist import router as assist_router
logger.info("[Main] Assist 路由已加载")

# V4.2 Reader Mirror（读者状态镜像）路由
from backend.routes.reader_mirror import router as reader_mirror_router
logger.info("[Main] Reader Mirror 路由已加载")

# 正文逆向提取路由（从已有章节正文提取角色/关系/地点/资产/伏笔/向量记忆）
from backend.routes.extraction import router as extraction_router
logger.info("[Main] Extraction 路由已加载")

# deai 子项目路由（去AI味小模型：写作台手动配对收集，docs/deai-integration.md）
from backend.routes.deai import router as deai_router
logger.info("[Main] deai 路由已加载")

# 短篇一次性交付路由（ShortStoryRun：前置约定→试写→后台逐场写完）
from backend.routes.short_story import router as short_story_router
logger.info("[Main] short-story 路由已加载")

# 对话式设定工坊路由（设计稿 15：AI 共创提案→校验→预览→采纳→单事务写入）
from backend.routes.setting_chat import router as setting_chat_router
logger.info("[Main] setting-chat 路由已加载")

# 故事画布路由（设计稿 21：图/节点/边/正文候选/操作快照/建议/导出/导入/用量）
from backend.routes.story_graph import router as story_graph_router
logger.info("[Main] story-graph 路由已加载")

# =============================================================================
# 端口持久化机制
# =============================================================================
# 用途：开发时动态切换端口后，前端需要知道后端的实际端口以便连接
# 数据流：uvicorn 启动时传入端口 → save_port() 写入文件 → 前端读取文件获取端口
# 警示：此机制仅适用于本地开发，生产环境应使用固定端口或环境变量
def save_port(port: int):
    _save_port(port)


# =============================================================================
# 应用生命周期管理
# =============================================================================
# 用途：管理数据库连接的启动和关闭
# 副作用：FastAPI 在应用启动时自动执行 init_db()，在关闭时自动清理资源
@asynccontextmanager
async def lifespan(_: FastAPI):
    # 启动阶段：注册 asyncio 异常处理器（处理 Windows ProactorEventLoop 的无害错误）
    loop = asyncio.get_event_loop()
    loop.set_exception_handler(_handle_asyncio_exception)
    logger.info("[Lifespan] 已注册 asyncio 异常处理器")

    # 启动阶段：初始化数据库（创建表结构、连接池）
    await init_db()

    # 启动阶段：短篇一次性交付——writing/auditing 的 run 标记 interrupted
    # （不自动续跑；作者经 /resume 从检查点恢复），并丢弃孤儿内存任务登记
    try:
        from backend.services.workflows.short_story import runner as short_story_runner

        interrupted = await short_story_runner.mark_interrupted_runs()
        if interrupted:
            logger.info(f"[Lifespan] 短篇运行标记 interrupted: {interrupted} 条")
    except Exception as e:  # pragma: no cover - 启动防御
        logger.warning(f"[Lifespan] 短篇 interrupted 标记失败: {e}")

    # 启动阶段：故事画布——遗留 generating 的正文候选标 interrupted（不自动续跑、
    # 不产生费用；作者明确重新生成才建立新候选）
    try:
        from backend.services.story_graph.candidates import mark_interrupted_candidates

        interrupted_graph = await mark_interrupted_candidates()
        if interrupted_graph:
            logger.info(f"[Lifespan] 故事画布候选标记 interrupted: {interrupted_graph} 条")
    except Exception as e:  # pragma: no cover - 启动防御
        logger.warning(f"[Lifespan] 故事画布 interrupted 标记失败: {e}")

    yield
    # 关闭阶段：短篇后台任务取消（保留逐场检查点；重启后标 interrupted）
    try:
        from backend.services.workflows.short_story import runner as short_story_runner

        cancelled = await short_story_runner.cancel_all_tasks()
        if cancelled:
            logger.info(f"[Lifespan] 取消短篇后台任务 {cancelled} 个")
    except Exception as e:  # pragma: no cover - 停机防御
        logger.warning(f"[Lifespan] 短篇任务取消失败: {e}")

    # 关闭阶段：故事画布在飞候选任务取消（候选状态由取消路径落 cancelled；未落者重启标 interrupted）
    try:
        from backend.services.story_graph.candidates import cancel_all_tasks as cancel_graph_tasks

        cancelled_graph = await cancel_graph_tasks()
        if cancelled_graph:
            logger.info(f"[Lifespan] 取消故事画布候选任务 {cancelled_graph} 个")
    except Exception as e:  # pragma: no cover - 停机防御
        logger.warning(f"[Lifespan] 故事画布任务取消失败: {e}")

    # 关闭阶段：adaptive 用量记账停机冲账（02 候选回流修缮 P2a）——recorder
    # 内存缓冲/失败塞回的尾巴在此落库，atexit 兜底只覆盖信号路径；单章失败
    # 不阻塞其余（flush_all 内部已逐章 try/except）
    try:
        from backend.services.adaptive.observing import flush_all_adaptive_records

        flushed = await flush_all_adaptive_records()
        if flushed:
            logger.info(f"[Lifespan] 停机冲账 {flushed} 条 adaptive 用量记录")
    except Exception as e:  # pragma: no cover - 停机防御
        logger.warning(f"[Lifespan] 停机冲账失败: {e}")


# =============================================================================
# FastAPI 应用实例化
# =============================================================================
# 业务含义：StoryWeaver-Core 是一个长篇小说特化 AI 写作平台
# 生命周期：lifespan 参数确保数据库在应用启动时已就绪
app = FastAPI(
    title="StoryWeaver-Core API",
    description="长篇小说特化 AI 写作平台后端引擎",
    version="1.0.0",
    lifespan=lifespan,
)

# =============================================================================
# 中间件注册
# =============================================================================
# CORS 策略：
# - allow_origins=["*"]：允许所有域名访问（开发环境便利性）
# - allow_credentials=True：允许携带 Cookie/Authorization（需要限制 origin 时慎用）
# - 副作用：OPTIONS 预检请求会自动返回 CORS 头，无需手动处理
# 警示：生产环境应指定具体域名列表，避免公开 API 被滥用
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =============================================================================
# 请求级链路观测（backend/core/request_observability.py）
# =============================================================================
# [REQ] 请求完成行（方法/路由模板/状态/耗时/req id/handler/query）+ X-Request-ID
# 响应头 + 4xx/5xx/未捕获异常落日志。注册在 CORS 之后 = 最外层，计时含全栈。
# 业务日志的 [req=...] 关联由 root handler 上的 RequestContextFilter 提供
# （见上方日志配置区）。
app.add_middleware(RequestLoggingMiddleware)
register_exception_handlers(app)

# =============================================================================
# 路由注册
# =============================================================================
# 顺序考量：system_router 放在最前，优先处理健康检查等系统级请求
# 业务路由按模块划分：书籍 → 章节 → 角色 → 关系 → 记忆 → 生成
# 副作用：所有路由的依赖注入（如 get_db）会在请求进入时自动执行
app.include_router(system_router)
app.include_router(books_router)
app.include_router(assets_router)
app.include_router(chapters_router)
app.include_router(chapter_entities_router)
app.include_router(chapter_publishing_router)
app.include_router(characters_router)
app.include_router(relationships_router)
app.include_router(memories_router)
app.include_router(text_formatting_router)
app.include_router(chapter_generation_router)
# 章节生成路由（引擎剥离后现状）：V3.2 ADF（/generate-adf，默认引擎，SSE）
# + clarify-outline / cost-report / quality-report
# （V4.1 Refinery 已于 2026-09-12 写后检查收敛批整体拔除——docs/reports/post-writing-checks-audit.md）

app.include_router(chapter_optimization_router)
app.include_router(inspiration_router)
app.include_router(maps_router)

# CP2.2b 文风体系路由
app.include_router(style_router)

# V4.0 Canon 路由
app.include_router(canon_router)
logger.info("[Main] Canon 路由已注册: /api/books/{book_id}/canon")

# V5.0 World 设定层路由
app.include_router(world_router)
logger.info("[Main] World 路由已注册: /api/books/{book_id}/world")

# 辅助层「学着闭嘴」静音路由
app.include_router(assist_router)
logger.info("[Main] Assist 路由已注册: /api/books/{book_id}/assist-mutes")

# V4.2 Reader Mirror 路由
app.include_router(reader_mirror_router)
logger.info("[Main] Reader Mirror 路由已注册: /api/books/{book_id}/reader-mirror")
logger.info("[Main] 文风体系路由已注册: /api/books/{id}/style-card, /samples, /system/cliches")

# 正文逆向提取路由
app.include_router(extraction_router)
logger.info("[Main] Extraction 路由已注册: /api/chapters/{chapter_id}/extraction")

# deai 子项目路由（写作台手动配对收集 → data/deai_pairs.jsonl）
app.include_router(deai_router)

# 短篇一次性交付（/api/books/{id}/short-story/* + /api/short-story/runs/*）
app.include_router(short_story_router)
logger.info("[Main] short-story 路由已注册")

app.include_router(setting_chat_router)
logger.info("[Main] setting-chat 路由已注册: /api/books/{id}/setting-chat/*, /api/setting-chat/conversations/*")
logger.info("[Main] deai 路由已注册: /api/deai/pairs")

# 故事画布（/api/books/{id}/story-graph/* + /api/story-graphs/{id}/* + /api/story-nodes/{id}/* + /api/story-text-candidates/{id}/*）
app.include_router(story_graph_router)
logger.info("[Main] story-graph 路由已注册")

# =============================================================================
# V5.0 World 底图图片静态服务
# =============================================================================
# 用户上传的世界地图拼贴素材（data/world_images/）。
# 警示：必须在下方「前端静态文件服务」的 catch-all 路由之前注册——
# Starlette 按注册顺序匹配，后注册会被 /{path:path} 吞掉。
from backend.core.config import WORLD_IMAGES_DIR

os.makedirs(WORLD_IMAGES_DIR, exist_ok=True)


@app.get("/world-images/{filename:path}")
async def serve_world_image(filename: str):
    file_path = os.path.join(WORLD_IMAGES_DIR, filename)
    if not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="图片不存在")
    return FileResponse(file_path)

# =============================================================================
# 前端静态文件服务（SPA 路由处理）
# =============================================================================
# 用途：将打包后的前端资源与后端一起托管，实现前后端同源部署
# 数据流：前端构建产物位于 frontend/dist/，后端根据请求路径返回对应文件
# 关键逻辑：
#   - / → 返回 index.html（首页）
#   - /api/xxx → 返回 404（防止前端路由被误匹配为 API）
#   - /xxx → 先查找文件，不存在则返回 index.html（SPA fallback）
FRONTEND_DIST = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend", "dist")


@app.get("/")
async def serve_index():
    return FileResponse(os.path.join(FRONTEND_DIST, "index.html"))


@app.get("/{path:path}")
async def serve_static(path: str):
    # 拦截所有 /api/ 开头的路径，返回 404（这是前端的路由，不应到达后端）
    if path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API route not found")
    # 尝试直接匹配文件（如 /static/js/main.js）
    file_path = os.path.join(FRONTEND_DIST, path)
    if os.path.isfile(file_path):
        return FileResponse(file_path)
    # 文件不存在时返回 index.html（SPA 路由重定向）
    return FileResponse(os.path.join(FRONTEND_DIST, "index.html"))


# =============================================================================
# 服务启动入口
# =============================================================================
# 用途：直接运行 python main.py 启动服务（开发模式）
# 配置：动态检测可用端口（8002~8100），持久化到 data/port.txt
# 警示：生产环境应使用 uvicorn 命令行启动，以便配置 workers 数量
if __name__ == "__main__":
    import uvicorn

    port = find_available_port()
    save_port(port)
    logger.info(f"[Main] 后端启动于 http://127.0.0.1:{port}")
    
    # Uvicorn 配置：禁用 Uvicorn 自己的日志配置，使用我们已配置的 basicConfig
    # log_config=None 是关键，这会阻止 Uvicorn 覆盖我们的日志设置
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="info",
        log_config=None,  # 禁用 Uvicorn 的日志配置，使用根 logger 配置
        access_log=False,  # 关闭访问日志，减少噪音
    )
    server = uvicorn.Server(config)
    server.run()

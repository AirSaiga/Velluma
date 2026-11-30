# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""架构防回潮契约自检（标准库 only）。

只锁易漂移的少量不变量，不重算全量前后端可达图：
1. 已删除文件不得回潮
2. 活跃 backend 不得 import backend._deprecated
3. 活跃 backend 顶层字面量 __all__ 必须指向真实绑定
4. features/*/presentation 不得 import services/api/transport|stream
5. frontend/package.json 的 backend extraResources filter 必须排除归档/缓存/测试件
6. docs/architecture-current.md 必须存在

用法：python scripts/check_architecture_contract.py
失败聚合非零退出。
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND_FEATURES = ROOT / "frontend" / "src" / "features"
PACKAGE_JSON = ROOT / "frontend" / "package.json"
ARCH_DOC = ROOT / "docs" / "architecture-current.md"

FORBIDDEN_PATHS = (
    "backend/config/__init__.py",
    "backend/world_state_schemas.py",
    "backend/services/prompts/critique_prompts.py",
    "backend/services/prompts/format_prompts.py",
    # 已归档至 backend/_deprecated/services/prompts/；回到 active 路径属回潮
    "backend/services/prompts/world_state_prompts.py",
    "frontend/src/services/index.ts",
    "frontend/src/shared/index.ts",
    "frontend/src/shared/utils/index.ts",
    "frontend/src/features/chapter-editor/index.ts",
    "frontend/src/features/chapter-editor/containers/index.ts",
    "frontend/src/features/chapter-editor/presentation/index.ts",
    "frontend/src/components/ChapterEditor.vue",
    "frontend/src/features/story-graph/presentation/StorySceneBoard.vue",
    "frontend/src/features/world/composables/mapResize.ts",
)


def _rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _is_test_file(path: Path) -> bool:
    name = path.name
    return (
        name.startswith("test_")
        or name.endswith("_test.py")
        or name in {"conftest.py", "testkit.py"}
    )


def _active_backend_files():
    for path in BACKEND.rglob("*.py"):
        if "_deprecated" in path.parts or "__pycache__" in path.parts:
            continue
        if _is_test_file(path):
            continue
        yield path


def _module_parts(path: Path) -> list[str]:
    parts = list(path.relative_to(ROOT).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return parts


def check_forbidden_paths() -> list[str]:
    return [
        f"已删除文件回潮: {rel}"
        for rel in FORBIDDEN_PATHS
        if (ROOT / rel).exists()
    ]


def check_deprecated_imports() -> list[str]:
    errors: list[str] = []
    for path in _active_backend_files():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        except SyntaxError as exc:
            errors.append(f"{_rel(path)}:{exc.lineno}: 无法解析: {exc.msg}")
            continue

        package_parts = _module_parts(path)
        if not path.name == "__init__.py":
            package_parts = package_parts[:-1]

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "backend._deprecated" or alias.name.startswith(
                        "backend._deprecated."
                    ):
                        errors.append(
                            f"{_rel(path)}:{node.lineno}: import {alias.name}"
                        )
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    base = package_parts
                    if node.level > 1:
                        base = base[: -(node.level - 1)]
                    target = ".".join(base + (node.module.split(".") if node.module else []))
                else:
                    target = node.module or ""
                # from backend import _deprecated / from backend import _deprecated.x
                imported_deprecated = target == "backend" and any(
                    alias.name == "_deprecated" or alias.name.startswith("_deprecated.")
                    for alias in node.names
                )
                if (
                    target == "backend._deprecated"
                    or target.startswith("backend._deprecated.")
                    or imported_deprecated
                ):
                    errors.append(
                        f"{_rel(path)}:{node.lineno}: from {target} import ..."
                    )
    return errors


def _target_names(target: ast.AST) -> set[str]:
    if isinstance(target, ast.Name):
        return {target.id}
    if isinstance(target, (ast.Tuple, ast.List)):
        names: set[str] = set()
        for item in target.elts:
            names |= _target_names(item)
        return names
    return set()


def _collect_bindings(body: list[ast.stmt]) -> tuple[set[str], bool]:
    """收集模块级可能绑定的名字；遇到函数/类不再深入其内部。

    返回 (names, has_star_import)。条件/异常分支也收集，宁可少报不误报。
    """
    names: set[str] = set()
    has_star = False

    def visit(statements: list[ast.stmt]) -> None:
        nonlocal has_star, names
        for node in statements:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(node.name)
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    names |= _target_names(target)
            elif isinstance(node, ast.AnnAssign):
                names |= _target_names(node.target)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    names.add(alias.asname or alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.name == "*":
                        has_star = True
                    else:
                        names.add(alias.asname or alias.name)
            elif isinstance(node, (ast.If, ast.With, ast.AsyncWith, ast.For, ast.AsyncFor, ast.While)):
                visit(node.body)
                visit(getattr(node, "orelse", []))
            elif isinstance(node, ast.Try):
                visit(node.body)
                visit(node.orelse)
                visit(node.finalbody)
                for handler in node.handlers:
                    visit(handler.body)

    visit(body)
    return names, has_star


def _literal_all(value: ast.AST) -> list[str] | None:
    if not isinstance(value, (ast.List, ast.Tuple, ast.Set)):
        return None
    names: list[str] = []
    for item in value.elts:
        if not (isinstance(item, ast.Constant) and isinstance(item.value, str)):
            return None
        names.append(item.value)
    return names


def check_all_exports() -> list[str]:
    errors: list[str] = []
    for path in _active_backend_files():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        except SyntaxError:
            continue
        bindings, has_star = _collect_bindings(tree.body)
        if has_star:
            continue
        for node in tree.body:
            if not isinstance(node, ast.Assign):
                continue
            if not any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets):
                continue
            names = _literal_all(node.value)
            if names is None:
                continue
            missing = [name for name in names if name not in bindings]
            if missing:
                errors.append(
                    f"{_rel(path)}:{node.lineno}: __all__ 缺少绑定: {', '.join(missing)}"
                )
    return errors


_IMPORT_SPEC_RE = re.compile(
    r"""(?:from\s+|import\s*\(\s*|import\s+)['"]([^'"]+)['"]"""
)


def check_presentation_imports() -> list[str]:
    errors: list[str] = []
    for presentation in FRONTEND_FEATURES.glob("*/presentation"):
        if not presentation.is_dir():
            continue
        for path in presentation.rglob("*"):
            if not path.is_file() or path.suffix not in {".ts", ".tsx", ".js", ".jsx", ".vue"}:
                continue
            if any(part in {"composables", "__tests__"} for part in path.parts):
                continue
            if ".test." in path.name or ".spec." in path.name:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
            # 只剥离开头/空白后的行注释；裸 //[^\n]* 会把字符串里的 http:// 误当注释
            text = re.sub(r"(?m)(?<!:)//[^\n]*", "", text)
            for match in _IMPORT_SPEC_RE.finditer(text):
                specifier = match.group(1).replace("\\", "/")
                if "services/api/transport" in specifier or "services/api/stream" in specifier:
                    line = text.count("\n", 0, match.start()) + 1
                    errors.append(f"{_rel(path)}:{line}: {specifier}")
    return errors


def check_extra_resources_filter() -> list[str]:
    try:
        package = json.loads(PACKAGE_JSON.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - contract check should report parse failure
        return [f"无法解析 {_rel(PACKAGE_JSON)}: {exc}"]

    extra = package.get("build", {}).get("extraResources", [])
    backend_entries = [
        entry
        for entry in extra
        if isinstance(entry, dict)
        and str(entry.get("from", "")).replace("\\", "/").rstrip("/").endswith("backend")
    ]
    if not backend_entries:
        return [f"{_rel(PACKAGE_JSON)} 缺少 build.extraResources ../backend 条目"]

    required = {
        "_deprecated": ("_deprecated",),
        "__pycache__": ("__pycache__",),
        "*.pyc": (".pyc",),
        "test_*.py": ("test_*.py", "test_*"),
        "conftest.py": ("conftest.py",),
        "testkit.py": ("testkit.py",),
    }
    errors: list[str] = []
    for entry in backend_entries:
        filters = [
            str(item).replace("\\", "/")
            for item in entry.get("filter", [])
            if isinstance(item, str)
        ]
        exclusions = [item for item in filters if item.startswith("!")]
        missing = [
            label
            for label, tokens in required.items()
            if not any(any(token in item for token in tokens) for item in exclusions)
        ]
        if missing:
            errors.append(
                f"{_rel(PACKAGE_JSON)}: backend extraResources filter 缺少排除规则: "
                + ", ".join(missing)
            )
    return errors


def check_architecture_doc() -> list[str]:
    if not ARCH_DOC.is_file():
        return [f"缺少现行架构文档: {_rel(ARCH_DOC)}"]
    return []


CHECKS = (
    ("1/6 已删除文件不回潮", check_forbidden_paths),
    ("2/6 活跃 backend 不 import _deprecated", check_deprecated_imports),
    ("3/6 顶层字面量 __all__ 绑定有效", check_all_exports),
    ("4/6 presentation 不 import transport/stream", check_presentation_imports),
    ("5/6 backend extraResources 排除归档/测试/缓存", check_extra_resources_filter),
    ("6/6 现行架构文档存在", check_architecture_doc),
)


def main() -> int:
    failures = 0
    for label, check in CHECKS:
        errors = check()
        if errors:
            failures += len(errors)
            print(f"[FAIL] {label}")
            for error in errors:
                print(f"  - {error}")
        else:
            print(f"[PASS] {label}")
    print(f"\nArchitecture contract: {failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())

# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""adaptive 本地台账路径契约：默认项目根 data，环境变量优先。"""

from pathlib import Path

from backend.routes.chapter_generation.adaptive import events, opening_card


def _expected_project_root(module) -> Path:
    """两个模块都位于 backend/routes/chapter_generation/adaptive/ 下。"""
    root = Path(module.__file__).resolve().parents[4]
    assert (root / "backend" / "main.py").is_file()
    return root


def test_collab_events_default_path_is_project_data(monkeypatch):
    monkeypatch.delenv("VELLUMA_DATA_DIR", raising=False)
    assert events._collab_events_path() == (
        _expected_project_root(events) / "data" / "collab_events.jsonl"
    )


def test_opening_card_default_path_is_project_data(monkeypatch):
    monkeypatch.delenv("VELLUMA_DATA_DIR", raising=False)
    assert opening_card._metrics_path() == (
        _expected_project_root(opening_card) / "data" / "opening_card_metrics.jsonl"
    )


def test_data_dir_override_wins_for_both_ledgers(monkeypatch, tmp_path):
    isolated = tmp_path / "isolated-data"
    monkeypatch.setenv("VELLUMA_DATA_DIR", str(isolated))
    assert events._collab_events_path() == isolated / "collab_events.jsonl"
    assert opening_card._metrics_path() == isolated / "opening_card_metrics.jsonl"

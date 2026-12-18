"""Tests for the golden-trip date rolling and the policy template renderer. No AWS calls.
Run from the project root: pytest tests -q"""

import importlib.util
import shutil
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


eval_golden = _load("eval_golden", ROOT / "eval" / "eval_golden.py")
render_config = _load("render_config", ROOT / "scripts" / "render_config.py")


def test_dates_already_in_the_future_are_left_alone():
    assert eval_golden.roll_forward("Flights on 2027-01-15 please", today=date(2026, 12, 18)) == "Flights on 2027-01-15 please"


def test_past_dates_move_forward_past_the_one_week_floor():
    moved = eval_golden.roll_forward("Stay 2027-01-15 to 2027-01-18", today=date(2029, 6, 1))
    dates = [date.fromisoformat(part) for part in moved.split() if part[:2] == "20"]
    assert all(d >= date(2029, 6, 8) for d in dates)


def test_renderer_fills_every_placeholder_in_a_copy_of_the_templates(tmp_path):
    for folder in render_config.TEMPLATE_DIRS:  # copy only the templates, not node_modules or build output
        (tmp_path / folder).mkdir(parents=True, exist_ok=True)
        for template in (ROOT / folder).glob("*.tmpl"):
            shutil.copy(template, tmp_path / folder / template.name)
    values = {name: f"VALUE_{name}" for name in render_config.REQUIRED}
    written = render_config.render_all(tmp_path, values)
    assert written, "no templates were rendered"
    for path in written:
        assert "${" not in path.read_text(encoding="utf-8"), path


def test_renderer_refuses_a_template_with_an_unset_value(tmp_path):
    (tmp_path / "iam").mkdir()
    (tmp_path / "iam" / "x.json.tmpl").write_text('{"a": "${NOT_SET}"}', encoding="utf-8")
    with pytest.raises(KeyError):
        render_config.render_all(tmp_path, {name: "v" for name in render_config.REQUIRED})

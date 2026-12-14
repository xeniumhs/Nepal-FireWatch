from pathlib import Path

from streamlit.testing.v1 import AppTest


def test_app_starts_without_rendering_a_key_input(monkeypatch):
    monkeypatch.delenv("FIRMS_MAP_KEY", raising=False)
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    app = AppTest.from_file(app_path).run(timeout=20)

    assert not app.exception
    assert len(app.text_input) == 0

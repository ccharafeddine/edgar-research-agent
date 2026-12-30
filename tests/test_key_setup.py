"""Unit tests for the masked .env API key setup helpers."""

from __future__ import annotations

from pathlib import Path

import pytest

from edgar_agent.key_setup import _build_form_html, _build_saved_html, save_anthropic_api_key


def test_save_anthropic_api_key_creates_and_updates_without_clobbering(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"

    # Initial write
    fake_key_1 = "sk-ant-test-first-key-12345"
    out_path = save_anthropic_api_key(fake_key_1, env_file)
    assert out_path == env_file
    assert env_file.read_text(encoding="utf-8") == f"ANTHROPIC_API_KEY={fake_key_1}\n"

    # Add other settings and comments, then update key
    env_file.write_text(
        "# Local config\n"
        "ANTHROPIC_MODEL=claude-sonnet-4-5\n"
        f"ANTHROPIC_API_KEY={fake_key_1}\n"
        "EDGAR_USER_AGENT=Chafic Charafeddine Research ccharafeddine@protonmail.com\n",
        encoding="utf-8",
    )
    fake_key_2 = "sk-ant-test-updated-key-99999"
    save_anthropic_api_key(f"  {fake_key_2}  ", env_file)

    lines = env_file.read_text(encoding="utf-8").splitlines()
    assert lines == [
        "# Local config",
        "ANTHROPIC_MODEL=claude-sonnet-4-5",
        f"ANTHROPIC_API_KEY={fake_key_2}",
        "EDGAR_USER_AGENT=Chafic Charafeddine Research ccharafeddine@protonmail.com",
    ]


def test_save_anthropic_api_key_rejects_empty_and_multiline(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    with pytest.raises(ValueError):
        save_anthropic_api_key("   ", env_file)
    with pytest.raises(ValueError):
        save_anthropic_api_key("sk-ant-line1\nEXTRA=1", env_file)


def test_setup_web_html_uses_password_input_and_never_echoes_secret() -> None:
    form_html = _build_form_html("tok123", ".env")
    saved_html = _build_saved_html(".env")
    assert 'type="password"' in form_html
    assert "Saved! You can close this tab." in saved_html

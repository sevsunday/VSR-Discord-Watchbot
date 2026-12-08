from pathlib import Path

import pytest

from watchbot import config


def test_seed_hosts_load_from_repo_toml():
    hosts = config.load_seed_hosts(Path("watchbot.toml"))
    assert len(hosts) >= 1
    assert all(len(h.steam_id) == 17 and h.steam_id.isdigit() for h in hosts)


def test_bad_steam_id_is_rejected(tmp_path):
    bad = tmp_path / "w.toml"
    bad.write_text('[[hosts]]\nsteam_id = "123"\nname = "x"\n')
    with pytest.raises(config.ConfigError):
        config.load_seed_hosts(bad)


def test_missing_token_is_an_error(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    with pytest.raises(config.ConfigError):
        config.load_settings()


def test_dotenv_does_not_override_environment(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text('DISCORD_TOKEN="from-file"\nCHECK_INTERVAL=45\n# comment\n')
    fake_env = {"DISCORD_TOKEN": "from-env"}
    monkeypatch.setattr(config.os, "environ", fake_env)
    config.load_dotenv(env)
    assert fake_env == {"DISCORD_TOKEN": "from-env", "CHECK_INTERVAL": "45"}


def test_join_url_template_defaults_to_the_vsr_join_page(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DISCORD_TOKEN", "x")
    monkeypatch.delenv("JOIN_URL_TEMPLATE", raising=False)
    assert config.load_settings().join_url_template == "https://vsr.bz/join/?args={args}"
    monkeypatch.setenv("JOIN_URL_TEMPLATE", "")
    assert config.load_settings().join_url_template is None


def test_join_url_template_must_be_https_with_args(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DISCORD_TOKEN", "x")
    monkeypatch.setenv("JOIN_URL_TEMPLATE", "https://vsr.bz/join/?args={args}")
    assert config.load_settings().join_url_template == "https://vsr.bz/join/?args={args}"
    monkeypatch.setenv("JOIN_URL_TEMPLATE", "steam://whatever")
    with pytest.raises(config.ConfigError):
        config.load_settings()

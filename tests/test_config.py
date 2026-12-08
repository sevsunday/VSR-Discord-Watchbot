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

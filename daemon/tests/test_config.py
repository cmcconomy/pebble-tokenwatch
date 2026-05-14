from pathlib import Path

from tokenwatch.config import Config, load_config


def test_load_default_when_file_missing(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TOKENWATCH_CONFIG", str(tmp_path / "missing.toml"))
    cfg = load_config()
    assert cfg.server.bind == "127.0.0.1"
    assert cfg.server.port == 8787
    assert cfg.server.bearer_token  # auto-generated, non-empty
    assert cfg.providers.claude_code.enabled is True
    assert cfg.alerts.thresholds_pct == [50, 80, 95]


def test_load_from_toml(tmp_path: Path, monkeypatch):
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(
        """
[server]
bind = "0.0.0.0"
port = 9000
bearer_token = "secret123"

[providers.claude-code]
enabled = false
claude_dir = "/tmp/fake-claude"
plan_tier_override_tokens = 200000

[alerts]
thresholds_pct = [25, 50, 75]
burn_rate_spike_multiplier = 3.0
"""
    )
    monkeypatch.setenv("TOKENWATCH_CONFIG", str(cfg_path))
    cfg = load_config()
    assert cfg.server.bind == "0.0.0.0"
    assert cfg.server.port == 9000
    assert cfg.server.bearer_token == "secret123"
    assert cfg.providers.claude_code.enabled is False
    assert cfg.providers.claude_code.claude_dir == Path("/tmp/fake-claude")
    assert cfg.providers.claude_code.plan_tier_override_tokens == 200_000
    assert cfg.alerts.thresholds_pct == [25, 50, 75]
    assert cfg.alerts.burn_rate_spike_multiplier == 3.0


def test_env_var_overrides_token(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TOKENWATCH_CONFIG", str(tmp_path / "missing.toml"))
    monkeypatch.setenv("TOKENWATCH_BEARER_TOKEN", "env-secret")
    cfg = load_config()
    assert cfg.server.bearer_token == "env-secret"

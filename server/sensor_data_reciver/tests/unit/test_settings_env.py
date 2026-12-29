"""config.settings の環境変数による上書き (prod/stg 分離用) のテスト"""

import importlib

import pytest

import config.settings as settings_module

ENV_KEYS = [
    "FV_SERIAL_PORT",
    "FV_IMAGE_DIR",
    "INFLUXDB_ORG",
    "INFLUXDB_BUCKET",
    "FV_NORMAL_SLEEP_DURATION_S",
]


@pytest.fixture
def reload_settings(monkeypatch):
    """環境変数を設定したうえで settings を再読み込みし、テスト後に元へ戻す"""
    # .env の内容がテスト結果に影響しないよう load_dotenv を無効化する
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)

    def _reload(**env):
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        return importlib.reload(settings_module).Config()

    yield _reload

    monkeypatch.undo()
    importlib.reload(settings_module)


def test_defaults_unchanged_without_env(reload_settings):
    cfg = reload_settings()
    assert cfg.SERIAL_PORT == "/dev/ttyACM0"
    assert cfg.IMAGE_DIR == "images"
    assert cfg.INFLUXDB_ORG == "agri"
    assert cfg.INFLUXDB_BUCKET == "balcony"
    assert cfg.NORMAL_SLEEP_DURATION_S == 600


def test_env_overrides(reload_settings):
    cfg = reload_settings(
        FV_SERIAL_PORT="/dev/farmverse-dongle-stg",
        FV_IMAGE_DIR="/srv/farmverse/stg/images",
        INFLUXDB_ORG="agri-stg",
        INFLUXDB_BUCKET="balcony-stg",
        FV_NORMAL_SLEEP_DURATION_S="120",
    )
    assert cfg.SERIAL_PORT == "/dev/farmverse-dongle-stg"
    assert cfg.IMAGE_DIR == "/srv/farmverse/stg/images"
    assert cfg.INFLUXDB_ORG == "agri-stg"
    assert cfg.INFLUXDB_BUCKET == "balcony-stg"
    assert cfg.NORMAL_SLEEP_DURATION_S == 120


def test_empty_sleep_env_falls_back_to_default(reload_settings):
    cfg = reload_settings(FV_NORMAL_SLEEP_DURATION_S="")
    assert cfg.NORMAL_SLEEP_DURATION_S == 600

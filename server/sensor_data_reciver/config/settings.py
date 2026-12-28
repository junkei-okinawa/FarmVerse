"""Application configuration settings."""

import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


def _env_int(name: str, default: int) -> int:
    """環境変数を int で読む。未設定・空文字なら default を返す"""
    value = os.environ.get(name, "").strip()
    return int(value) if value else default


@dataclass
class Config:
    """アプリケーション設定"""
    # Serial communication settings
    # 環境変数で上書き可能 (prod/stg を分離するため。未設定時は従来の値)
    SERIAL_PORT: str = os.environ.get("FV_SERIAL_PORT", "/dev/ttyACM0")
    BAUD_RATE: int = 115200
    
    # Image processing settings
    IMAGE_DIR: str = os.environ.get("FV_IMAGE_DIR", "images")
    IMAGE_TIMEOUT: float = 20.0
    MAX_BUFFER_SIZE: int = 10 * 1024 * 1024  # 10MB
    MAX_DATA_LEN: int = 512
    
    # InfluxDB settings
    INFLUXDB_URL: str = os.environ.get("INFLUXDB_URL", "http://localhost:8086")
    INFLUXDB_ORG: str = os.environ.get("INFLUXDB_ORG", "agri")
    INFLUXDB_BUCKET: str = os.environ.get("INFLUXDB_BUCKET", "balcony")
    INFLUXDB_TOKEN: str = os.environ.get("INFLUXDB_TOKEN", "")
    INFLUXDB_TIMEOUT_SECONDS: int = 3
    
    # Test environment detection
    IS_TEST_ENV: bool = os.environ.get("PYTEST_CURRENT_TEST") is not None
    
    # Debug settings
    DEBUG_FRAME_PARSING: bool = os.environ.get("DEBUG_FRAME_PARSING", "true").lower() == "true"
    LOG_LEVEL: str = os.environ.get("LOG_LEVEL", "DEBUG")  # DEBUG, INFO, WARNING, ERROR, CRITICAL
    SUPPRESS_SYNC_ERRORS: bool = os.environ.get("SUPPRESS_SYNC_ERRORS", "false").lower() == "true"
    SUPPRESS_DISCARD_LOGS: bool = os.environ.get("SUPPRESS_DISCARD_LOGS", "false").lower() == "true"

    # Dry-run mode: InfluxDB 書き込み・スリープコマンド送信・画像保存をスキップしてログ出力のみ
    # Phase2 検証など DB 不要な動作確認に使用する
    DRY_RUN: bool = os.environ.get("DRY_RUN", "false").lower() == "true"
    
    # Sleep duration configuration
    DEFAULT_SLEEP_DURATION_S: int = 60  # Default sleep duration for ESP32-CAM in seconds
    
    # voltage-based sleep duration configuration
    LOW_VOLTAGE_THRESHOLD_PERCENT: int = 8  # Same as device-side threshold
    LONG_SLEEP_DURATION_S: int = 3600 * 9  # 9 hours for low voltage (12:00以降)
    MEDIUM_SLEEP_DURATION_S: int = 3600  # 1 hour for low voltage (12:00未満)
    # stg で検証サイクルを短くするため環境変数で上書き可能
    NORMAL_SLEEP_DURATION_S: int = _env_int("FV_NORMAL_SLEEP_DURATION_S", 600)  # 10 minutes for normal voltage

    # Liveness monitoring: サーバー指示のスリープを使わないデバイス（温度センサー等）の想定送信間隔
    # xiao_esp32s3_temp_sensor の measure_interval_s デフォルト値に合わせる
    SENSOR_ASSUMED_INTERVAL_S: int = 600


# Global configuration instance
config = Config()

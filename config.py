"""SmartVoyage 配置中心。

敏感信息和部署相关参数统一从环境变量或项目根目录的 ``.env`` 读取。
``.env`` 仅供本机使用，不应提交到 Git；仓库只保留 ``.env.example``。
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent

# override=False：真实环境变量优先于 .env，便于部署平台或 CI 注入配置。
load_dotenv(PROJECT_ROOT / ".env", override=False)


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    return default if value is None or not value.strip() else int(value)


class Config:
    """项目运行配置。所有敏感值只来自环境，不在源码中提供真实默认值。"""

    def __init__(self) -> None:
        # 对话大模型
        self.base_url = os.getenv("LLM_BASE_URL", "https://api.deepseek.com")
        # 兼容旧环境变量名，方便逐步迁移；新配置统一使用 LLM_API_KEY。
        self.api_key = os.getenv("LLM_API_KEY") or os.getenv("DASHSCOPE_API_KEY")
        self.model_name = os.getenv("LLM_MODEL", "deepseek-flash")
        self.temperature = float(os.getenv("LLM_TEMPERATURE", "0.1"))

        # MySQL：只提供非敏感的本地默认值，密码必须由环境提供。
        self.host = os.getenv("MYSQL_HOST", "localhost")
        self.port = _env_int("MYSQL_PORT", 3306)
        self.user = os.getenv("MYSQL_USER", "root")
        self.password = os.getenv("MYSQL_PASSWORD", "")
        self.database = os.getenv("MYSQL_DATABASE", "travel_rag")

        # MySQL 连接池
        self.db_pool_name = os.getenv("MYSQL_POOL_NAME", "smartvoyage_weather_pool")
        self.db_pool_size = _env_int("MYSQL_POOL_SIZE", 5)
        self.db_pool_reset_session = _env_bool("MYSQL_POOL_RESET_SESSION", True)
        self.db_pool_get_timeout = _env_int("MYSQL_POOL_GET_TIMEOUT", 5)

        # 日志固定在项目目录内，目录已被 .gitignore 忽略。
        self.log_file = str(PROJECT_ROOT / "logs" / "app.log")
        self.log_level = os.getenv("LOG_LEVEL", "INFO").upper()

        # 主 API 监听地址：本机运行用 127.0.0.1，容器内由环境变量改为 0.0.0.0。
        self.api_host = os.getenv("API_HOST", "127.0.0.1")
        self.api_port = _env_int("API_PORT", 8080)

        # 意图到 A2A 代理的路由
        self.intent = {
            "weather": "WeatherQueryAssistant",
            "flight": "TicketAssistant",
            "train": "TicketAssistant",
            "concert": "TicketAssistant",
            "order": "TicketAssistant",
            "car_rental": "TripAssistant",
            "tour_group": "TripAssistant",
            "insurance": "TripAssistant",
            "trip_order": "TripAssistant",
        }

        # 天气数据源："api" 使用和风天气，其他值使用 MySQL weather_data。
        self.weather_source = os.getenv("QWEATHER_SOURCE", "api").lower()
        self.weather_api_key = os.getenv("QWEATHER_API_KEY", "")
        self.weather_api_host = os.getenv(
            "QWEATHER_API_HOST", "devapi.qweather.com"
        )
        self.weather_base_url = os.getenv(
            "QWEATHER_BASE_URL",
            f"https://{self.weather_api_host}/v7/weather/30d",
        )
        self.weather_timezone = os.getenv("WEATHER_TIMEZONE", "Asia/Shanghai")
        self.weather_city_codes = {"北京": "101010100", "成都": "101270101"}
        self.weather_schedule_time = os.getenv("WEATHER_SCHEDULE_TIME", "01:00")

        # Milvus 向量数据库
        self.milvus_host = os.getenv("MILVUS_HOST", "localhost")
        self.milvus_port = _env_int("MILVUS_PORT", 19530)
        self.tour_group_collection = os.getenv("MILVUS_COLLECTION", "tour_groups")

        # Embedding：未单独配置时沿用旧的单一 Key 行为。
        self.embedding_api_key = os.getenv("EMBEDDING_API_KEY") or self.api_key
        self.embedding_url = os.getenv(
            "EMBEDDING_URL",
            "https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings",
        )
        self.embedding_dim = _env_int("EMBEDDING_DIM", 1024)
        self.embedding_model = os.getenv(
            "EMBEDDING_MODEL", "text-embedding-v3"
        )


if __name__ == "__main__":
    config = Config()
    print(f"项目目录: {PROJECT_ROOT}")
    print(f"MySQL: {config.user}@{config.host}:{config.port}/{config.database}")
    print(f"Milvus: {config.milvus_host}:{config.milvus_port}/{config.tour_group_collection}")
    print(f"LLM Key 已配置: {bool(config.api_key)}")
    print(f"Embedding Key 已配置: {bool(config.embedding_api_key)}")
    print(f"和风天气 Key 已配置: {bool(config.weather_api_key)}")

"""手动烟雾测试：用项目配置请求和风天气 API。

用法（在项目根目录）：
    python scripts/check_weather_api.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import requests


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import Config


def main() -> int:
    config = Config()
    if not config.weather_api_key:
        print("未配置 QWEATHER_API_KEY，请先在 .env 中填写。")
        return 1

    response = requests.get(
        config.weather_base_url,
        headers={"X-QW-Api-Key": config.weather_api_key},
        params={"location": "101270101"},  # 成都
        timeout=15,
    )
    response.raise_for_status()
    payload = response.json()
    print(f"HTTP {response.status_code}, QWeather code={payload.get('code')}")
    for day in payload.get("daily", [])[:3]:
        print(
            f"{day.get('fxDate')} {day.get('textDay')} "
            f"{day.get('tempMin')}~{day.get('tempMax')}℃"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

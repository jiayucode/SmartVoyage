"""A2A 智能代理的端到端测试（会调用真实大模型与外部 API）。

默认跳过。启动七个服务后按需运行：
    RUN_INTEGRATION_TESTS=1 python -m unittest tests.integration.test_a2a_servers
"""

from __future__ import annotations

import os
import unittest

from python_a2a import A2AClient


RUN_INTEGRATION_TESTS = os.getenv("RUN_INTEGRATION_TESTS") == "1"


@unittest.skipUnless(RUN_INTEGRATION_TESTS, "设置 RUN_INTEGRATION_TESTS=1 后运行")
class TestWeatherA2A(unittest.TestCase):
    def test_weather_query(self):
        result = A2AClient("http://127.0.0.1:5005", timeout=120).ask(
            "查询北京2027年1月2日的天气"
        )
        self.assertTrue(result)


@unittest.skipUnless(RUN_INTEGRATION_TESTS, "设置 RUN_INTEGRATION_TESTS=1 后运行")
class TestTicketA2A(unittest.TestCase):
    def test_ticket_query(self):
        result = A2AClient("http://127.0.0.1:5006", timeout=120).ask(
            "查询2027年1月20日北京到成都的二等座火车票"
        )
        self.assertTrue(result)


@unittest.skipUnless(RUN_INTEGRATION_TESTS, "设置 RUN_INTEGRATION_TESTS=1 后运行")
class TestTripA2A(unittest.TestCase):
    def test_car_rental_query(self):
        result = A2AClient("http://127.0.0.1:5007", timeout=120).ask(
            "查询2027年1月20日在成都取车、成都还车的SUV，只按取车日查询"
        )
        self.assertTrue(result)


if __name__ == "__main__":
    unittest.main(verbosity=2)

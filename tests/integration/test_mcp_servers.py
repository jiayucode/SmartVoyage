"""MCP 数据服务的 MySQL 集成测试。

默认跳过。准备好 .env、MySQL 和演示数据后运行：
    RUN_INTEGRATION_TESTS=1 python -m unittest tests.integration.test_mcp_servers
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

RUN_INTEGRATION_TESTS = os.getenv("RUN_INTEGRATION_TESTS") == "1"
DATE = "2027-01-20"


@unittest.skipUnless(RUN_INTEGRATION_TESTS, "设置 RUN_INTEGRATION_TESTS=1 后运行")
class TestWeatherServiceIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from mcp_server.mcp_weather_server import WeatherService

        cls.service = WeatherService()

    def test_single_day(self):
        parsed = json.loads(self.service.query_weather("北京", "2027-01-01", "2027-01-01"))
        self.assertEqual(parsed["status"], "success")
        self.assertEqual(parsed["data"][0]["city"], "北京")

    def test_date_range(self):
        parsed = json.loads(self.service.query_weather("北京", "2027-01-01", "2027-01-05"))
        self.assertEqual(parsed["status"], "success")
        self.assertEqual(len(parsed["data"]), 5)

    def test_no_data(self):
        parsed = json.loads(self.service.query_weather("火星", "2027-01-01", "2027-01-01"))
        self.assertEqual(parsed["status"], "no_data")


@unittest.skipUnless(RUN_INTEGRATION_TESTS, "设置 RUN_INTEGRATION_TESTS=1 后运行")
class TestTicketServiceIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from mcp_server.mcp_ticket_server import TicketService

        cls.service = TicketService()

    def test_train_route_and_seat(self):
        parsed = json.loads(self.service.query_train("北京", "成都", DATE, "二等座"))
        self.assertEqual(parsed["status"], "success")
        self.assertTrue(all(row["seat_type"] == "二等座" for row in parsed["data"]))

    def test_flight_first_class(self):
        parsed = json.loads(self.service.query_flight("北京", "成都", DATE, "头等舱"))
        self.assertEqual(parsed["status"], "success")
        self.assertEqual([row["flight_number"] for row in parsed["data"]], ["CA4108"])

    def test_concert(self):
        parsed = json.loads(self.service.query_concert("成都", "薛之谦", DATE))
        self.assertEqual(parsed["status"], "success")
        self.assertEqual(parsed["data"][0]["venue"], "成都东安湖体育公园主体育场")

    def test_missing_route(self):
        parsed = json.loads(self.service.query_train("北京", "上海", DATE))
        self.assertEqual(parsed["status"], "no_data")

    @classmethod
    def tearDownClass(cls):
        cls.service.conn.close()


@unittest.skipUnless(RUN_INTEGRATION_TESTS, "设置 RUN_INTEGRATION_TESTS=1 后运行")
class TestTripServiceIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from mcp_server.mcp_trip_server import TripService

        cls.service = TripService()

    def test_car_rental_suv(self):
        parsed = json.loads(self.service.query_car_rental("成都", "成都", DATE, "SUV"))
        self.assertEqual(parsed["status"], "success")
        self.assertEqual(len(parsed["data"]), 5)
        self.assertTrue(all(row["car_type"] == "SUV" for row in parsed["data"]))

    def test_car_rental_missing_city(self):
        parsed = json.loads(self.service.query_car_rental("北京", "北京", DATE))
        self.assertEqual(parsed["status"], "no_data")

    def test_insurance_type(self):
        parsed = json.loads(self.service.query_insurance("境外型"))
        self.assertEqual(parsed["status"], "success")
        self.assertTrue(all(row["insurance_type"] == "境外型" for row in parsed["data"]))

    @classmethod
    def tearDownClass(cls):
        cls.service.conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)

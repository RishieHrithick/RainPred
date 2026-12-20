import json
import math
import os
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import app  # noqa: E402


def make_rect(cx, cy, w, d, h, is_est=False):
    hw, hd = w / 2.0, d / 2.0
    pts = [
        [cx - hw, cy - hd],
        [cx + hw, cy - hd],
        [cx + hw, cy + hd],
        [cx - hw, cy + hd],
    ]
    return {"p": pts, "h": float(h), "hEst": is_est, "b": [cx - hw, cy - hd, cx + hw, cy + hd]}


class TestSolarPosition(unittest.TestCase):
    def test_delhi_winter_solstice_noon(self):
        # 2026-12-21 12:20 IST (UTC+5:30) is ~solar noon in Delhi
        dt = datetime(2026, 12, 21, 12, 20, tzinfo=timezone.utc) - timedelta(hours=5.5)
        alt, az = app.sun_pos(28.6139, 77.2090, dt)
        self.assertGreater(alt, 36.5)
        self.assertLess(alt, 39.5)
        self.assertGreater(az, 175.0)
        self.assertLess(az, 185.0)

    def test_delhi_winter_morning_and_afternoon(self):
        morning = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc) - timedelta(hours=5.5)
        afternoon = datetime(2026, 12, 21, 15, 30, tzinfo=timezone.utc) - timedelta(hours=5.5)
        alt_m, az_m = app.sun_pos(28.6139, 77.2090, morning)
        alt_a, az_a = app.sun_pos(28.6139, 77.2090, afternoon)
        self.assertGreater(alt_m, 10.0)
        self.assertLess(az_m, 160.0)  # southeast
        self.assertGreater(alt_a, 10.0)
        self.assertGreater(az_a, 200.0)  # southwest

    def test_delhi_summer_solstice_higher_than_winter(self):
        win = datetime(2026, 12, 21, 12, 20, tzinfo=timezone.utc) - timedelta(hours=5.5)
        summ = datetime(2026, 6, 21, 12, 20, tzinfo=timezone.utc) - timedelta(hours=5.5)
        alt_w, _ = app.sun_pos(28.6139, 77.2090, win)
        alt_s, _ = app.sun_pos(28.6139, 77.2090, summ)
        self.assertGreater(alt_s, alt_w + 40.0)


class TestGeometryAndHeights(unittest.TestCase):
    def test_pip_square_and_concave(self):
        sq = [[0, 0], [10, 0], [10, 10], [0, 10]]
        self.assertTrue(app.pip(5, 5, sq))
        self.assertFalse(app.pip(15, 5, sq))
        l_shape = [[0, 0], [10, 0], [10, 4], [4, 4], [4, 10], [0, 10]]
        self.assertTrue(app.pip(2, 8, l_shape))
        self.assertFalse(app.pip(8, 8, l_shape))

    def test_parse_height(self):
        self.assertEqual(app.parse_height({"height": "12 m"}), (12.0, False))
        self.assertEqual(app.parse_height({"height": "14.5m"}), (14.5, False))
        self.assertEqual(app.parse_height({"building:levels": "4"}), (12.8, False))
        self.assertEqual(app.parse_height({"building:levels": "3;4"}), (9.6, False))
        self.assertEqual(app.parse_height({}), (9.0, True))
        self.assertEqual(app.parse_height({"height": "invalid"}), (9.0, True))

    def test_contiguous_windows(self):
        self.assertEqual(app.contiguous_windows([]), [])
        self.assertEqual(app.contiguous_windows([9, 10, 11]), [[9, 12]])
        self.assertEqual(app.contiguous_windows([9, 10, 13, 14, 15]), [[9, 11], [13, 16]])

    def test_shadow_direction_winter_noon(self):
        # Tall building centered south of origin casts shadow north onto (0, 0)
        south_tower = make_rect(0, -15, 20, 10, 25)
        tan_alt = math.tan(math.radians(38))
        dx, dy = math.sin(math.radians(180)), math.cos(math.radians(180))  # due south
        self.assertTrue(app.shaded(0, 0, 0, -1, tan_alt, dx, dy, [south_tower], 80))
        # Building to the north does NOT shade (0, 0) when sun is due south
        north_tower = make_rect(0, 15, 20, 10, 25)
        self.assertFalse(app.shaded(0, 0, 0, -1, tan_alt, dx, dy, [north_tower], 80))
        # Rooftop does not shade itself
        self.assertFalse(app.shaded(0, -15, 25, 0, tan_alt, dx, dy, [south_tower], 80))


class TestAnalyse(unittest.TestCase):
    def test_no_buildings_full_sun(self):
        out = app.analyse(28.6139, 77.2090, "2026-12-21", 5.5, [])
        self.assertEqual(len(out["frames"]), 9)
        self.assertEqual(len(out["minutes"]), out["N"] * out["N"])
        self.assertEqual(out["best"]["minutes"], 540)
        self.assertEqual(out["best"]["surface"], "ground")
        self.assertEqual(out["best"]["windows"], [[8, 17]])

    def test_southern_wall_shades_north_cells_and_rooftop_wins(self):
        # Wide tall building just south of center
        wall = make_rect(0, -12, 80, 10, 30, is_est=False)
        out = app.analyse(28.6139, 77.2090, "2026-12-21", 5.5, [wall])
        # Its own rooftop gets full sun
        self.assertEqual(out["best"]["surface"], "rooftop")
        self.assertEqual(out["best"]["heightM"], 30.0)
        self.assertEqual(out["best"]["minutes"], 540)
        # Ground cell directly north of the wall receives far less sun than full day
        n = out["N"]
        north_idx = (n // 2 - 1) * n + (n // 2)
        self.assertLess(out["minutes"][north_idx], 360)

    def test_performance_with_dense_buildings(self):
        buildings = [
            make_rect((i % 10 - 5) * 28, (i // 10 - 5) * 28, 14, 14, 9 + (i % 5) * 3)
            for i in range(100)
        ]
        t0 = time.perf_counter()
        out = app.analyse(28.6139, 77.2090, "2026-12-21", 5.5, buildings)
        dt = time.perf_counter() - t0
        self.assertLess(dt, 3.0)
        self.assertEqual(len(out["buildings"]), 100)


class TestHandler(unittest.TestCase):
    def test_options_preflight(self):
        res = app.handler({"requestContext": {"http": {"method": "OPTIONS"}}}, None)
        self.assertEqual(res["statusCode"], 200)
        self.assertEqual(res["headers"]["Access-Control-Allow-Origin"], "*")

    def test_missing_and_invalid_coords(self):
        res = app.handler({"rawPath": "/sun", "queryStringParameters": {}}, None)
        self.assertEqual(res["statusCode"], 400)
        res2 = app.handler({"rawPath": "/sun", "queryStringParameters": {"lat": "999", "lon": "77"}}, None)
        self.assertEqual(res2["statusCode"], 400)

    def test_invalid_date(self):
        res = app.handler(
            {"rawPath": "/sun", "queryStringParameters": {"lat": "28.6", "lon": "77.2", "date": "21-12-2026"}},
            None,
        )
        self.assertEqual(res["statusCode"], 400)

    @patch.object(app, "cache_table")
    @patch.object(app, "fetch_buildings")
    def test_cache_miss_then_hit(self, mock_fetch, mock_table_fn):
        store = {}
        fake_table = MagicMock()
        fake_table.get_item.side_effect = lambda Key: {"Item": store[Key["pk"]]} if Key["pk"] in store else {}
        fake_table.put_item.side_effect = lambda Item: store.__setitem__(Item["pk"], Item)
        mock_table_fn.return_value = fake_table
        mock_fetch.return_value = [make_rect(10, -10, 12, 12, 10)]

        event = {"rawPath": "/sun", "queryStringParameters": {"lat": "28.614", "lon": "77.209", "date": "2026-12-21"}}
        r1 = app.handler(event, None)
        b1 = json.loads(r1["body"])
        self.assertEqual(r1["statusCode"], 200)
        self.assertFalse(b1["cached"])
        self.assertEqual(mock_fetch.call_count, 1)

        r2 = app.handler(event, None)
        b2 = json.loads(r2["body"])
        self.assertEqual(r2["statusCode"], 200)
        self.assertTrue(b2["cached"])
        self.assertEqual(mock_fetch.call_count, 1)  # served from DynamoDB cache

    @patch.object(app, "cache_table", return_value=None)
    @patch.object(app, "fetch_buildings", side_effect=RuntimeError("timeout"))
    def test_overpass_failure_returns_502(self, _mock_fetch, _mock_table):
        event = {"rawPath": "/sun", "queryStringParameters": {"lat": "28.614", "lon": "77.209", "date": "2026-12-21"}}
        res = app.handler(event, None)
        self.assertEqual(res["statusCode"], 502)

    def test_advise_invalid_json(self):
        res = app.handler({"rawPath": "/advise", "body": "{bad json"}, None)
        self.assertEqual(res["statusCode"], 400)

    def test_advise_fallback_without_model_id(self):
        with patch.dict(os.environ, {}, clear=True):
            event = {
                "rawPath": "/advise",
                "body": json.dumps(
                    {
                        "summary": {"window": "10:00–15:00", "sunMinutes": 300, "dryBy": 14, "surface": "terrace", "avgCloud": 15},
                        "question": "Where should dadi sit?",
                    }
                ),
            }
            res = app.handler(event, None)
            body = json.loads(res["body"])
            self.assertEqual(res["statusCode"], 200)
            self.assertEqual(body["source"], "fallback")
            self.assertIn("10:00–15:00", body["answer"])
            self.assertIn("14:00", body["answer"])

    def test_advise_bedrock_mock(self):
        fake_client = MagicMock()
        fake_client.converse.return_value = {
            "output": {"message": {"content": [{"text": "Dadi can sit on the terrace from 10:00 to 15:00."}]}}
        }
        fake_boto3 = MagicMock()
        fake_boto3.client.return_value = fake_client
        with patch.dict(os.environ, {"MODEL_ID": "apac.amazon.nova-lite-v1:0", "AWS_REGION": "ap-south-1"}):
            with patch.dict(sys.modules, {"boto3": fake_boto3}):
                event = {"rawPath": "/advise", "body": json.dumps({"summary": {"window": "10:00–15:00"}, "question": "When?"})}
                res = app.handler(event, None)
                body = json.loads(res["body"])
                self.assertEqual(res["statusCode"], 200)
                self.assertEqual(body["source"], "amazon-bedrock")
                self.assertIn("terrace", body["answer"])


if __name__ == "__main__":
    unittest.main()

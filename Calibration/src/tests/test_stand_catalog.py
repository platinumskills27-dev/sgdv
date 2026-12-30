"""Check template coverage and catalog publication using an isolated Redis server."""

import json
import unittest

from algorithm.redis_output import FIELD, LINE_FIELD, Conflict, line_payload
from management.stand_catalog import populate, templates
from tests import test_redis_output as integration


class CatalogTests(unittest.TestCase):
    def test_both_airports(self):
        seen = set()
        for entry in templates(["ZBAA", "ZHEC"]):
            airport, stand, _layout, rows = entry
            data = json.loads(line_payload(*entry))
            self.assertEqual(
                (data["airport"], data["stand"], data["layout_id"]), entry[:3]
            )
            self.assertNotIn((airport, stand), seen)
            seen.add((airport, stand))
            self.assertEqual(data["frame_id"], "S")
            self.assertTrue(data["missing_field_observation"])
            self.assertIsNone(data["calibration_sha256"])
            self.assertIsNone(data["observed_x_m"])
            for row, stop in zip(rows, data["stops"], strict=True):
                self.assertEqual(stop["stop_id"], row["id"])
                self.assertEqual(stop["aircraft"], row["aircraft"])
                self.assertIsNone(stop["observed_center_s_m"])
        self.assertIn(("ZBAA", "G336"), seen)
        self.assertIn(("ZHEC", "346"), seen)


class PublicationTests(integration.IsolatedRedis):
    def test_conflict_and_recalibration(self):
        key = integration.KEY
        entries = [t for t in templates(["ZHEC"]) if t[1] == "346"]
        entries.append(next(templates(["ZBAA"])))
        populate(self.client, entries)
        self.assertEqual(self.client.dbsize(), 0)
        self.client.hset(key, LINE_FIELD, "preserve")
        with self.assertRaises(Conflict):
            populate(self.client, entries, write=True)
        self.assertEqual(self.client.dbsize(), 1)
        first = integration.fixture(self.root / "auto")
        self.assertEqual(integration.receipt(first)[0], 5)
        self.client.hdel(key, LINE_FIELD)
        self.assertEqual(populate(self.client, entries, write=True)["new_fields"], 2)
        self.assertIsNone(self.client.hget(key, FIELD))
        self.assertEqual(self.client.pttl(key), -1)
        self.assertEqual(populate(self.client, entries, write=True)["new_fields"], 0)
        code, receipt = integration.receipt(first)
        self.assertEqual(code, 0)
        line = json.loads(self.client.hget(key, LINE_FIELD))
        self.assertTrue(line["missing_field_observation"])
        self.assertEqual(line["measurement_source"], "SIMULATION")
        second = integration.fixture(self.root / "manual", True)
        self.assertEqual(integration.receipt(second, receipt["sha256"])[0], 0)
        line = json.loads(self.client.hget(key, LINE_FIELD))
        self.assertFalse(line["missing_field_observation"])
        self.assertEqual(line["measurement_source"], "FIELD_UNVERIFIED")
        self.assertEqual(populate(self.client, entries, write=True)["new_fields"], 0)

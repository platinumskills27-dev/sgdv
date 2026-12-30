import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import publish
from inputs import binding, plan


class TestBatch(unittest.TestCase):
    def test_inventory(self):
        rows = json.loads(plan.read_text())
        self.assertEqual(len(rows), 603)
        self.assertEqual(sum(x["airport"] == "ZBAA" for x in rows), 401)
        for row in rows:
            self.assertEqual(set(row), {"airport", "stand", "batch", "id"})
            self.assertTrue(all(binding(row).values()))
        self.assertEqual(len({tuple(binding(r).values()) for r in rows}), 603)

    def test_selection(self):
        self.assertEqual(
            [k for k in range(1, 604) if publish.selected(k)],
            list(range(1, 11)) + list(range(30, 604, 20)),
        )

    def test_no_double_delivery(self):
        with (
            TemporaryDirectory() as temp,
            patch.object(publish, "receipts", Path(temp)),
            patch.object(publish, "send") as send,
            patch.object(publish, "Share") as conn,
        ):
            (Path(temp) / "video-1.json").write_text("{}")
            publish.deliver({"ordinal": 1})
            publish.deliver({"ordinal": 11})
            send.assert_not_called()
            conn.assert_not_called()

    def test_wrong_stand(self):
        c = json.loads(plan.read_text())[0]
        with TemporaryDirectory() as temp:
            t = Path(temp)
            (t / "case.json").write_text(json.dumps(c))
            (t / "calibration.json").write_text(json.dumps(dict(c, stand="G403")))
            with self.assertRaisesRegex(ValueError, "wrong calibration"):
                publish.validate(t, c)

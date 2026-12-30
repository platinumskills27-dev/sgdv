"""Exercise publication with sealed products and an isolated, local Redis."""

import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from algorithm import automatic
from algorithm.redis_output import (
    FIELD,
    LINE_FIELD,
    URL_ENV,
    load_result,
    publish_cli,
    store,
)
from algorithm.result import finish, save_success
from tests.test_modules import PROFILE, inputs, read, rgb_camera

SERVER = os.environ.get("REDIS_SERVER") or shutil.which("redis-server")
KEY = "vdgs:calibration:ZHEC:346"


def fixture(path, manual=False):
    path.mkdir()
    pose, model = inputs(manual)
    run = {
        "schema": "vdgs.field-run.v1" if manual else "vdgs.auto-run.v1",
        "airport": pose["airport"],
        "stand": pose["stand"],
    }
    ground = {"normal": [0, 0, 1], "height_m": 5.0, "tilt_deg": 0.0} if manual else None
    save_success(
        path,
        run,
        pose,
        model,
        read(PROFILE) if manual else rgb_camera(),
        mode="manual" if manual else "auto",
        ground=ground,
    )
    finish(path, run, 0)
    return path


def receipt(folder, replace=None):
    with (
        contextlib.redirect_stdout(io.StringIO()) as stdout,
        contextlib.redirect_stderr(io.StringIO()) as stderr,
    ):
        code = publish_cli(folder, replace)
    return code, json.loads((stderr if code else stdout).getvalue())


class ContractTests(unittest.TestCase):
    def test_reject_modified_or_mismatched_files(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch("algorithm.redis_output._publish") as writer,
        ):
            path = fixture(Path(d) / "run")
            run = read(path / "run.json")
            for change in (
                {"exit_code": 3},
                {"match_status": "match_failed"},
                {"stand": "347"},
                {"mode": "manual"},
                {"calibration_sha256": ""},
            ):
                (path / "run.json").write_text(json.dumps(run | change))
                self.assertEqual(receipt(path)[0], 2)
            (path / "run.json").write_text(json.dumps(run))
            (path / FIELD).write_bytes((path / FIELD).read_bytes() + b" ")
            self.assertEqual(receipt(path)[0], 2)
            writer.assert_not_called()

    def test_configuration_error_redacts_credentials(self):
        with tempfile.TemporaryDirectory() as d:
            path = fixture(Path(d) / "run")
            for url in (
                "",
                "redis://:secret@example.com/0?db=1",
                "unix://host/a",
                "unix://" + d + "/missing",
            ):
                with patch.dict(os.environ, {URL_ENV: url}):
                    code, info = receipt(path)
                    self.assertEqual(code, 4)
                    self.assertNotIn("secret", str(info))
                    self.assertNotIn(d, str(info))

    def test_batch_never_publishes(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(os.environ, {URL_ENV: "redis://unused"}),
            patch.object(automatic, "publish_cli") as writer,
            patch.object(automatic, "solve", return_value=0),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            fleet = Path(d) / "fleet"
            (fleet / "01").mkdir(parents=True)
            args = [
                "--fleet",
                str(fleet),
                "--stand",
                "346",
                "--airport",
                "ZHEC",
                "--output",
                str(Path(d) / "out"),
            ]
            with self.assertRaises(SystemExit):
                automatic.main(args + ["--redis"])
            self.assertEqual(automatic.main(args), 0)
            writer.assert_not_called()


@unittest.skipUnless(SERVER, "Set REDIS_SERVER to run Redis integration tests")
class IsolatedRedis(unittest.TestCase):
    def setUp(self):
        import redis

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sock = str(self.root / "r.sock")
        self.client = redis.Redis(unix_socket_path=self.sock)
        self.addCleanup(self.client.close)
        env = patch.dict(os.environ, {URL_ENV: "unix://" + self.sock})
        env.start()
        self.addCleanup(env.stop)
        self.start_server()

    def start_server(self):
        self.proc = subprocess.Popen(
            [
                SERVER,
                "--port",
                "0",
                "--unixsocket",
                self.sock,
                "--unixsocketperm",
                "700",
                "--dir",
                str(self.root),
                "--save",
                "",
                "--appendonly",
                "yes",
                "--appendfsync",
                "always",
                "--logfile",
                str(self.root / "redis.log"),
            ]
        )
        self.addCleanup(self.stop_server)
        for _ in range(250):
            if Path(self.sock).is_socket():
                return
            if self.proc.poll() is not None:
                break
            time.sleep(0.02)
        self.fail((self.root / "redis.log").read_text())

    def stop_server(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=5)


class RedisTests(IsolatedRedis):
    def test_persistent_and_idempotent(self):
        path = fixture(self.root / "one", True)
        manifest = (path / "run.json").read_bytes()
        value = (path / FIELD).read_bytes()
        code, info = receipt(path)
        self.assertEqual((code, info["result"], info["key"]), (0, "created", KEY))
        self.assertEqual(info["sha256"], hashlib.sha256(value).hexdigest())
        self.client.hset(KEY, "unrelated", "keep")
        self.stop_server()
        self.client.connection_pool.disconnect()
        self.start_server()
        fields = self.client.hgetall(KEY)
        line = json.loads(fields.pop(LINE_FIELD.encode()))
        self.assertEqual(line["calibration_sha256"], info["sha256"])
        self.assertEqual(line["stops"], json.loads(value)["stand_line"]["stops"])
        self.assertEqual(fields, {FIELD.encode(): value, b"unrelated": b"keep"})
        self.assertEqual(self.client.pttl(KEY), -1)
        self.assertEqual(receipt(path)[1]["result"], "unchanged")
        self.assertEqual((path / "run.json").read_bytes(), manifest)

    def test_guarded_recalibration(self):
        first = fixture(self.root / "first")
        second = fixture(self.root / "second", True)
        self.assertEqual(receipt(first, "0" * 64)[0], 5)
        _, info = receipt(first)
        for token in (None, "0" * 64):
            self.assertEqual(receipt(second, token)[0], 5)
            self.assertEqual(self.client.hget(KEY, FIELD), (first / FIELD).read_bytes())
        self.assertEqual(receipt(second, info["sha256"])[1]["result"], "replaced")
        self.assertEqual(receipt(second, info["sha256"])[1]["result"], "unchanged")
        self.assertEqual(self.client.hget(KEY, FIELD), (second / FIELD).read_bytes())

    def test_unsafe_keys_are_preserved(self):
        path = fixture(self.root / "one")
        self.client.set(KEY, "preserve")
        self.assertEqual(receipt(path)[0], 4)
        self.assertEqual(self.client.get(KEY), b"preserve")
        self.client.delete(KEY)
        self.client.hset(KEY, "other", "preserve")
        self.client.expire(KEY, 60)
        self.assertEqual(receipt(path)[0], 5)
        self.assertIsNone(self.client.hget(KEY, FIELD))
        self.assertGreater(self.client.ttl(KEY), 0)

    def test_no_expiry_on_supported_servers(self):
        path = fixture(self.root / "one")
        self.assertEqual(receipt(path)[0], 0)
        version = self.client.info("server")["redis_version"]
        if tuple(map(int, version.split(".")[:2])) >= (7, 4):
            self.client.execute_command("HEXPIRE", KEY, 60, "FIELDS", 1, FIELD)
            code, info = receipt(path)
            self.assertEqual((code, info["error"]), (5, "field_has_ttl"))
        else:
            self.assertEqual(receipt(path)[1]["result"], "unchanged")

    def test_concurrent_write_is_preserved(self):
        import redis

        key, value, _ = load_result(fixture(self.root / "one"))
        tx = self.client.pipeline()
        previous = tx.multi

        def race():
            self.client.hset(key, FIELD, b"other")
            previous()

        with (
            patch.object(self.client, "pipeline", return_value=tx),
            patch.object(tx, "multi", side_effect=race),
            self.assertRaises(redis.WatchError),
        ):
            store(self.client, key, value)
        self.assertEqual(self.client.hget(key, FIELD), b"other")

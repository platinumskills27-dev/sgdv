import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import pytest
import redis

from examples.make_demo import make_demo
from load_scene.config import Settings


@pytest.fixture
def cfg(tmp_path):
    make_demo(tmp_path, seconds=1)
    settings = Settings.load(tmp_path, "test")
    settings.options["shm_prefix"] = "test_" + uuid.uuid4().hex
    settings.__post_init__()
    return settings


@pytest.fixture
def db():
    binary = shutil.which("redis-server")
    if not binary:
        pytest.skip("redis-server not on PATH")
    with tempfile.TemporaryDirectory() as directory:
        sock = str(Path(directory) / "redis.sock")
        proc = subprocess.Popen(
            [
                binary,
                "--port",
                "0",
                "--unixsocket",
                sock,
                "--appendonly",
                "no",
                "--save",
                "",
                "--dir",
                directory,
            ],
            stdout=subprocess.DEVNULL,
        )
        try:
            for _ in range(100):
                if Path(sock).exists():
                    break
                time.sleep(0.01)
            with redis.Redis(
                unix_socket_path=sock, decode_responses=True, socket_timeout=2
            ) as client:
                assert client.ping()
                yield client
        finally:
            proc.terminate()
            proc.wait(timeout=5)

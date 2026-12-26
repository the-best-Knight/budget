"""The monthly restore test script, with a stand-in for docker that only writes down how it was called."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "budget-restore-test.sh"

FAKE_DOCKER = """#!/bin/sh
case "$1 $4" in
  "inspect {{.Config.Image}}") echo budget:test ;;
  "inspect {{.Config.User}}") echo "$APP_USER" ;;
  *) printf '%s\\n' "$@" ;;
esac
"""


def _run(tmp_path, app_user, *args):
    docker = tmp_path / "docker"
    docker.write_text(FAKE_DOCKER)
    docker.chmod(0o755)
    env = {"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", "APP_USER": app_user}
    return subprocess.run(["sh", str(SCRIPT), *map(str, args)], env=env, capture_output=True, text=True)


pytestmark = pytest.mark.skipif(not shutil.which("sh"), reason="needs a shell")


def test_a_folder_is_checked_as_the_user_who_owns_the_key(tmp_path):
    """The app can run as another user than the image's own (PUID and PGID), and only it can read the key."""
    folder = tmp_path / "off site"
    folder.mkdir()
    r = _run(tmp_path, "10001:10001", folder)
    called = r.stdout.splitlines()
    assert r.returncode == 0, r.stderr
    assert called[called.index("--user") + 1] == "10001:10001"
    assert f"{folder}:/check:ro" in called and "budget:ro" in called and "none" in called
    assert called[-5:] == ["budget:test", "-m", "app", "verify-backup", "latest"]


def test_without_a_user_set_the_images_own_is_kept(tmp_path):
    r = _run(tmp_path, "", tmp_path)
    assert r.returncode == 0 and "--user" not in r.stdout.splitlines()


def test_a_missing_folder_is_said_plainly(tmp_path):
    r = _run(tmp_path, "10001:10001", tmp_path / "nope")
    assert r.returncode == 2 and "No folder at" in r.stderr

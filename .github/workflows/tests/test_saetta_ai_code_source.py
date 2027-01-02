"""Ensure the binary updater publishes only complete Saetta AI Code releases."""

import io
import json
import urllib.error
from unittest.mock import patch

import pytest

import strict_http
from custom_agent_sources import saetta_ai_code
from update_versions import CUSTOM_AGENT_SOURCES, apply_update, check_agent_version


@pytest.fixture
def entry():
    return {
        "id": "saetta-ai-code",
        "version": "1.0.0",
        "distribution": {
            "binary": {
                platform: {
                    "archive": f"{saetta_ai_code.BASE}/saetta_1.0.0_{end}",
                    "sha256": "0" * 64,
                    "cmd": "./saetta",
                    "args": ["acp"],
                }
                for platform, end in saetta_ai_code.PLATFORMS.items()
            }
        },
    }


def sums(version, skip=()):
    ends = [end for platform, end in saetta_ai_code.PLATFORMS.items() if platform not in skip]
    return "".join(f"{'a' * 64}  saetta_{version}_{end}\n" for end in ends)


def serve(version="1.1.0", digests=None):
    pages = {
        saetta_ai_code.VERSION_URL: f"{version}\n",
        saetta_ai_code.SUMS_URL: sums(version) if digests is None else digests,
    }

    def open_url(url, method="GET", headers=None):
        if pages[url] is None:
            raise urllib.error.HTTPError(url, 503, "down", {}, None)
        return io.BytesIO(pages[url].encode())

    return patch.object(strict_http, "open_url", open_url)


def test_is_registered():
    source = CUSTOM_AGENT_SOURCES[("saetta-ai-code", "stable")]
    assert source is saetta_ai_code.get_stable_release


def test_update_changes_version_archives_and_digests(entry, tmp_path):
    path = tmp_path / "agent.json"
    path.write_text(json.dumps(entry))
    with serve():
        update, error = check_agent_version(path, entry, {})
    assert error is None
    assert update.latest_version == "1.1.0"
    assert apply_update(update)
    written = json.loads(path.read_text())
    assert written["version"] == "1.1.0"
    for platform, end in saetta_ai_code.PLATFORMS.items():
        target = written["distribution"]["binary"][platform]
        assert target["archive"] == f"{saetta_ai_code.BASE}/saetta_1.1.0_{end}"
        assert target["sha256"] == "a" * 64


def test_same_version_is_no_update(entry, tmp_path):
    with serve("1.0.0"):
        assert check_agent_version(tmp_path / "agent.json", entry, {}) == (None, None)


@pytest.mark.parametrize(
    ("version", "digests", "message"),
    [
        ("1.1.0", sums("1.0.0"), "lacks saetta_1.1.0"),
        ("1.1.0", sums("1.1.0", skip=("windows-x86_64",)), "windows_amd64.zip"),
        ("<html>", None, "not a version"),
        ("1.1.0-rc1", None, "not a version"),
    ],
)
def test_incomplete_or_odd_feed_is_an_error(entry, version, digests, message):
    with serve(version, digests):
        release, error = saetta_ai_code.get_stable_release(entry)
    assert release is None
    assert message in error.error


def test_unknown_platform_is_an_error(entry):
    binary = entry["distribution"]["binary"]
    binary["darwin-x86_64"] = binary["darwin-aarch64"]
    with serve():
        release, error = saetta_ai_code.get_stable_release(entry)
    assert release is None
    assert "darwin-x86_64" in error.error

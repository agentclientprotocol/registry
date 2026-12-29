"""Ensure the binary updater cannot publish partial, foreign or mismatched Rovo CLI releases."""

import hashlib
import json
from unittest.mock import patch

import pytest

from custom_agent_sources import rovo_cli
from update_versions import apply_update, check_agent_version

VERSION = "202612.18.1"
SIZE = 70_000_000


def digest(version: str, target: str) -> str:
    return hashlib.sha256(f"{version}/{target}".encode()).hexdigest()


def asset_url(version: str, target: str, sha: str | None = None) -> str:
    sha = sha or digest(version, target)
    return (
        f"{rovo_cli.ASSETS_PREFIX}staging-native/12000-{'b' * 40}/{target}/sha256/{sha}/"
        f"rovo-cli-test-{version}-{target}-ci-12000-{'b' * 12}.zip"
    )


def make_manifest(version: str) -> dict:
    return {
        "schema": rovo_cli.SCHEMA,
        "layout": rovo_cli.LAYOUT,
        "channel": "staging",
        "version": version,
        "assets": {
            target: {"url": asset_url(version, target), "sha256": digest(version, target), "size": SIZE}
            for target in rovo_cli.PLATFORMS.values()
        },
    }


def pin(entry: dict, version: str) -> None:
    entry["version"] = version
    for platform, target in entry["distribution"]["binary"].items():
        name = rovo_cli.PLATFORMS[platform]
        target["archive"] = asset_url(version, name)
        target["sha256"] = digest(version, name)


@pytest.fixture
def entry():
    data = {
        "id": "rovo-cli",
        "distribution": {
            "binary": {
                platform: {
                    "cmd": "./alta-rovo.exe" if platform.startswith("windows") else "./alta-rovo",
                    "args": ["acp"],
                }
                for platform in rovo_cli.PLATFORMS
            }
        },
    }
    pin(data, "202612.17.1")
    return data


def check(entry, manifest, tmp_path, head=("application/zip", SIZE)):
    path = tmp_path / "agent.json"
    path.write_text(json.dumps(entry))
    with (
        patch.object(rovo_cli, "_fetch_json", return_value=manifest) as fetch,
        patch.object(rovo_cli, "_head", return_value=head) as head_request,
    ):
        update, error = check_agent_version(path, entry)
    return path, update, error, fetch, head_request


def test_updates_all_binary_urls_and_checksums(entry, tmp_path):
    path, update, error, fetch, head_request = check(entry, make_manifest(VERSION), tmp_path)
    assert error is None
    assert update.latest_version == VERSION
    fetch.assert_called_once_with(rovo_cli.MANIFEST_URL)
    assert head_request.call_count == len(rovo_cli.PLATFORMS)
    assert apply_update(update)
    updated = json.loads(path.read_text())
    assert updated["version"] == VERSION
    for platform, target in updated["distribution"]["binary"].items():
        name = rovo_cli.PLATFORMS[platform]
        assert target["archive"] == asset_url(VERSION, name)
        assert target["sha256"] == digest(VERSION, name)
        assert target["cmd"] == entry["distribution"]["binary"][platform]["cmd"]
        assert target["args"] == ["acp"]


def test_current_version_reads_only_the_manifest(entry, tmp_path):
    pin(entry, VERSION)
    _, update, error, _, head_request = check(entry, make_manifest(VERSION), tmp_path)
    assert (update, error) == (None, None)
    head_request.assert_not_called()


def test_rebuild_of_current_version_is_reported(entry, tmp_path):
    pin(entry, VERSION)
    manifest = make_manifest(VERSION)
    sha = "c" * 64
    manifest["assets"]["linux-x86_64"] |= {"sha256": sha, "url": asset_url(VERSION, "linux-x86_64", sha)}
    _, update, error, _, _ = check(entry, manifest, tmp_path)
    assert update is None
    assert f"rebuild of {VERSION}; update by hand" in error.error


def test_follows_rollback(entry, tmp_path):
    pin(entry, VERSION)
    _, update, error, _, _ = check(entry, make_manifest("202612.17.1"), tmp_path)
    assert error is None
    assert update.latest_version == "202612.17.1"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda m: m.update(schema="rovo-cli-staging@v3"), "is not schema"),
        (lambda m: m.update(layout="v3"), "is not schema"),
        (lambda m: m.update(version="202612.18"), "unexpected version"),
        (lambda m: m.pop("assets"), "has no assets"),
        (lambda m: m["assets"].pop("win32-x86_64"), "windows-x86_64: sha256"),
        (lambda m: m["assets"]["darwin-arm64"].update(sha256="A" * 64), "darwin-aarch64: sha256"),
        (lambda m: m["assets"]["darwin-arm64"].update(size=True), "darwin-aarch64: size"),
        # A URL for another version, another target, another digest or another host.
        (lambda m: m["assets"]["linux-aarch64"].update(url=asset_url("202612.17.1", "linux-aarch64", digest(VERSION, "linux-aarch64"))), "linux-aarch64: URL"),
        (lambda m: m["assets"]["linux-aarch64"].update(url=m["assets"]["linux-x86_64"]["url"]), "linux-aarch64: URL"),
        (lambda m: m["assets"]["linux-aarch64"].update(url=asset_url(VERSION, "linux-aarch64", "d" * 64)), "linux-aarch64: URL"),
        (lambda m: m["assets"]["linux-aarch64"].update(url=m["assets"]["linux-aarch64"]["url"].replace("prod-east", "stg-east")), "linux-aarch64: URL"),
    ],
)
def test_rejects_malformed_or_mismatched_manifest(entry, tmp_path, change, message):
    manifest = make_manifest(VERSION)
    change(manifest)
    _, update, error, _, _ = check(entry, manifest, tmp_path)
    assert update is None
    assert message in error.error


@pytest.mark.parametrize("head", [("text/html", SIZE), ("application/zip", SIZE - 1), ("application/zip", -1)])
def test_rejects_archive_that_does_not_match_manifest(entry, tmp_path, head):
    _, update, error, _, _ = check(entry, make_manifest(VERSION), tmp_path, head=head)
    assert update is None
    assert "expected application/zip" in error.error


def test_rejects_unknown_platform(entry, tmp_path):
    entry["distribution"]["binary"]["windows-aarch64"] = {"archive": "x", "cmd": "./alta-rovo.exe"}
    _, update, error, _, _ = check(entry, make_manifest(VERSION), tmp_path)
    assert update is None
    assert "no Rovo CLI build is known for windows-aarch64" in error.error

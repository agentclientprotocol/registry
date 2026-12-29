"""Ensure the binary updater publishes only complete, stable GitLab Duo CLI releases."""

import io
import json
import urllib.error
from unittest.mock import patch

import pytest

import strict_http
from custom_agent_sources import gitlab_duo
from update_versions import CUSTOM_AGENT_SOURCES, apply_update, check_agent_version

REPOSITORY = "https://gitlab.com/gitlab-org/editor-extensions/gitlab-lsp"


def download_url(version: str, file_name: str) -> str:
    return f"{gitlab_duo.DOWNLOAD_PREFIX}/{version}/{file_name}"


@pytest.fixture
def entry():
    return {
        "id": "gitlab-duo",
        "version": "10.5.0",
        "repository": REPOSITORY,
        "distribution": {
            "binary": {
                platform: {
                    "archive": download_url("10.5.0", file_name),
                    "sha256": "0" * 64,
                    "cmd": f"./{file_name}",
                    "args": ["acp"],
                }
                for platform, file_name in gitlab_duo.PLATFORMS.items()
            }
        },
    }


def make_files(digest="a" * 64):
    names = [*gitlab_duo.PLATFORMS.values(), "duo-linux-x64-modern", "duo-linux-x64.map"]
    return [
        {"id": i, "file_name": name, "file_sha256": "b" * 64 if name.endswith(".map") else digest}
        for i, name in enumerate(names)
    ]


@pytest.fixture
def feed():
    """Package id -> (version, files, or None for a files request that fails)."""
    return {
        3: ("10.7.0-rc1", make_files()),
        2: ("10.6.0", make_files()),
        1: ("10.5.0", make_files("0" * 64)),
    }


def serve(feed, statuses=None):
    statuses = statuses or {}
    # The real API lists newest upload first (sort=desc by created_at, i.e. by id).
    packages = [
        {"id": i, "version": v, "status": statuses.get(i, "default")}
        for i, (v, _) in sorted(feed.items(), key=lambda kv: int(kv[0]), reverse=True)
    ]

    def fetch_list(url):
        if url == gitlab_duo.PACKAGES_URL:
            return packages
        for package_id, (_, files) in feed.items():
            if url == gitlab_duo.files_url(package_id) and files is not None:
                return files
        raise gitlab_duo._FeedError(f"HTTP 404 for {url}")

    return patch.object(gitlab_duo, "_fetch_list", side_effect=fetch_list)


def check(entry, feed, tmp_path, **kwargs):
    path = tmp_path / "agent.json"
    path.write_text(json.dumps(entry))
    with serve(feed, **kwargs):
        return path, *check_agent_version(path, entry)


def test_is_registered_for_the_stable_channel():
    assert CUSTOM_AGENT_SOURCES[("gitlab-duo", "stable")] is gitlab_duo.get_stable_release


def test_updates_all_binary_urls_and_checksums(entry, feed, tmp_path):
    path, update, error = check(entry, feed, tmp_path)
    assert error is None
    assert update.latest_version == "10.6.0"
    assert update.source_url == gitlab_duo.files_url(2)
    assert update.repository == REPOSITORY
    assert apply_update(update)
    updated = json.loads(path.read_text())
    assert updated["version"] == "10.6.0"
    for platform, target in updated["distribution"]["binary"].items():
        file_name = gitlab_duo.PLATFORMS[platform]
        assert target["archive"] == download_url("10.6.0", file_name)
        assert target["sha256"] == "a" * 64
        assert target["cmd"] == f"./{file_name}"
        assert target["args"] == ["acp"]


def test_current_version_is_not_an_update(entry, feed, tmp_path):
    del feed[2]
    _, update, error = check(entry, feed, tmp_path)
    assert (update, error) == (None, None)


def test_picks_highest_version_not_newest_upload(entry, feed, tmp_path):
    feed[4] = ("10.5.1", make_files("c" * 64))
    _, update, error = check(entry, feed, tmp_path)
    assert error is None
    assert update.latest_version == "10.6.0"


def test_reupload_uses_newest_file(entry, feed, tmp_path):
    files = feed[2][1]
    files.append({"id": 99, "file_name": "duo-linux-x64", "file_sha256": "d" * 64})
    _, update, error = check(entry, feed, tmp_path)
    assert error is None
    assert update.resolved_assets["linux-x86_64"].sha256 == "d" * 64
    assert update.resolved_assets["linux-aarch64"].sha256 == "a" * 64


@pytest.mark.parametrize(
    "fault", ["missing_file", "only_modern_variant", "no_digest", "bad_digest", "hidden"]
)
def test_incomplete_newest_version_is_skipped(entry, feed, tmp_path, fault):
    files = feed[2][1]
    statuses = {}
    match fault:
        case "missing_file":
            files[:] = [f for f in files if f["file_name"] != "duo-windows-arm64.exe"]
        case "only_modern_variant":
            files[:] = [f for f in files if f["file_name"] != "duo-linux-x64"]
        case "no_digest":
            files[0]["file_sha256"] = None
        case "bad_digest":
            files[0]["file_sha256"] = "A" * 64
        case "hidden":
            statuses[2] = "hidden"
    _, update, error = check(entry, feed, tmp_path, statuses=statuses)
    # 10.6.0 is skipped (still uploading, or hidden); 10.5.0 matches agent.json.
    assert (update, error) == (None, None)


def test_ignores_unregistered_platforms(entry, feed, tmp_path):
    del entry["distribution"]["binary"]["windows-aarch64"]
    files = feed[2][1]
    files[:] = [f for f in files if f["file_name"] != "duo-windows-arm64.exe"]
    _, update, error = check(entry, feed, tmp_path)
    assert error is None
    assert set(update.resolved_assets) == set(entry["distribution"]["binary"])


@pytest.mark.parametrize(
    ("fault", "message"),
    [
        ("no_complete_version", "current version 10.5.0 lacks duo-darwin-arm64"),
        ("string_id", "package 10.6.0 has no integer id"),
        ("unknown_platform", "no GitLab Duo CLI build is known for linux-x86_64-musl"),
        ("no_platforms", "agent.json has no binary platforms"),
        ("files_unavailable", "HTTP 404 for"),
    ],
)
def test_rejects_unusable_feed(entry, feed, tmp_path, fault, message):
    match fault:
        case "no_complete_version":
            for _, files in feed.values():
                files.clear()
        case "string_id":
            feed["2"] = feed.pop(2)
        case "unknown_platform":
            entry["distribution"]["binary"]["linux-x86_64-musl"] = {"archive": "x"}
        case "no_platforms":
            entry["distribution"]["binary"] = {}
        case "files_unavailable":
            feed[2] = ("10.6.0", None)
    _, update, error = check(entry, feed, tmp_path)
    assert update is None
    assert error.agent_id == "gitlab-duo"
    assert message in error.error


def test_never_downgrades_below_the_current_version(entry, feed, tmp_path):
    feed[0] = ("10.4.0", make_files())
    _, update, error = check(entry, feed, tmp_path, statuses={1: "hidden", 2: "hidden"})
    assert update is None
    assert "no complete stable duo-cli package at or above 10.5.0" in error.error


def test_hidden_current_with_an_uploading_newest_is_a_feed_error(entry, feed, tmp_path):
    del feed[2]
    feed[4] = ("10.6.0", [])
    _, update, error = check(entry, feed, tmp_path, statuses={1: "hidden"})
    assert update is None
    assert "no complete stable duo-cli package at or above 10.5.0" in error.error


def test_current_version_with_a_changed_digest_needs_a_manual_update(entry, feed, tmp_path):
    feed[1] = ("10.5.0", make_files("e" * 64))
    del feed[2]
    _, update, error = check(entry, feed, tmp_path)
    assert update is None
    assert "current version 10.5.0 has new digests for" in error.error
    assert "update by hand" in error.error


def test_incomplete_older_release_is_a_feed_error(entry, feed, tmp_path):
    feed[4] = ("10.7.0", [])
    feed[2][1][:] = [f for f in feed[2][1] if f["file_name"] != "duo-darwin-x64-baseline"]
    _, update, error = check(entry, feed, tmp_path)
    assert update is None
    assert "version 10.6.0 lacks duo-darwin-x64-baseline" in error.error


def test_skips_uploading_newest_for_a_complete_older_release(entry, feed, tmp_path):
    feed[4] = ("10.7.0", [])
    _, update, error = check(entry, feed, tmp_path)
    assert error is None
    assert update.latest_version == "10.6.0"


def test_network_error_is_a_feed_error(entry, tmp_path):
    path = tmp_path / "agent.json"
    path.write_text(json.dumps(entry))
    with patch.object(strict_http._OPENER, "open", side_effect=urllib.error.URLError("refused")):
        update, error = check_agent_version(path, entry)
    assert update is None
    assert f"duo-cli packages: {gitlab_duo.PACKAGES_URL}: <urlopen error refused>" in error.error


@pytest.mark.parametrize("code", [302, 500])
def test_requests_go_through_strict_http(entry, tmp_path, code):
    path = tmp_path / "agent.json"
    path.write_text(json.dumps(entry))
    failure = urllib.error.HTTPError(gitlab_duo.PACKAGES_URL, code, "msg", {}, None)
    with patch.object(strict_http._OPENER, "open", side_effect=failure):
        update, error = check_agent_version(path, entry)
    assert update is None
    assert f"duo-cli packages: HTTP {code} for {gitlab_duo.PACKAGES_URL}" in error.error


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (b"<html></html>", "not JSON"),
        (b"{}", "expected a JSON array of objects"),
        (b"[1]", "expected a JSON array of objects"),
    ],
    ids=["html", "object", "array_of_ints"],
)
def test_package_list_must_be_an_array_of_objects(entry, tmp_path, body, message):
    path = tmp_path / "agent.json"
    path.write_text(json.dumps(entry))
    with patch.object(strict_http._OPENER, "open", return_value=io.BytesIO(body)):
        update, error = check_agent_version(path, entry)
    assert update is None
    assert f"{gitlab_duo.PACKAGES_URL}: {message}" in error.error

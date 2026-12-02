"""Tests for custom_agent_sources/antigravity.py."""

import json
import urllib.error
from pathlib import Path
from unittest.mock import patch

import pytest

import strict_http
from custom_agent_sources import antigravity
from update_versions import apply_update, check_agent_version

BASE = antigravity.FEED_BASE
_FILES = {
    "darwin-aarch64": ("macos", "darwin-arm64"),
    "darwin-x86_64": ("macos", "darwin-x86_64"),
    "linux-x86_64": ("linux", "linux-x86_64"),
    "linux-aarch64": ("linux", "linux-arm64"),
    "windows-x86_64": ("windows", "windows-x86_64"),
    "windows-aarch64": ("windows", "windows-arm64"),
}

# Byte-for-byte the format Antigravity's publisher writes (sorted keys, indent 2).
EXAMPLE_LINK = """{
  "platforms": {
    "darwin-aarch64": {
      "archive": "https://dl.google.com/agy-extensions/releases/macos/agy-acp-server-1.3.0-darwin-arm64.zip",
      "sha256": "7cd97045f7b4fe81175a107cdf16f9c51484e3c78a5162cae415338bb6aa5b88",
      "size": 111456962
    },
    "darwin-x86_64": {
      "archive": "https://dl.google.com/agy-extensions/releases/macos/agy-acp-server-1.3.0-darwin-x86_64.zip",
      "sha256": "bb23956b89984bf5d354af2c3725e6c57f0cc1b7228e77a0e91c9c2bc1d47646",
      "size": 117245544
    },
    "linux-aarch64": {
      "archive": "https://dl.google.com/agy-extensions/releases/linux/agy-acp-server-1.3.0-linux-arm64.zip",
      "sha256": "500b0bc0fb858e88f4df404d4cedf80bf9298c178291e39e383d6c50b111cbdf",
      "size": 321690363
    },
    "linux-x86_64": {
      "archive": "https://dl.google.com/agy-extensions/releases/linux/agy-acp-server-1.3.0-linux-x86_64.zip",
      "sha256": "9fb60956af0a9d76220a4db91ca9ac88e2a2372ad68f985ab5fceace6b825b96",
      "size": 333727150
    },
    "windows-aarch64": {
      "archive": "https://dl.google.com/agy-extensions/releases/windows/agy-acp-server-1.3.0-windows-arm64.zip",
      "sha256": "4a0f469720e9beb9438a979f543fdbfad5022ebe0992c052c590bd78b3144ca3",
      "size": 124654803
    },
    "windows-x86_64": {
      "archive": "https://dl.google.com/agy-extensions/releases/windows/agy-acp-server-1.3.0-windows-x86_64.zip",
      "sha256": "65215e0688681fa3116e048a9eab27ef53af1bbd6f3da3f1c52bd4911d8b17f9",
      "size": 124509787
    }
  },
  "version": "1.3.0"
}
"""


def _archive(version: str, platform: str) -> str:
    os_dir, suffix = _FILES[platform]
    return f"https://dl.google.com/agy-extensions/releases/{os_dir}/agy-acp-server-{version}-{suffix}.zip"


def _link(version: str, **overrides) -> bytes:
    platforms = {
        p: {"archive": _archive(version, p), "sha256": "a" * 64, "size": 100} for p in _FILES
    }
    for platform, entry in overrides.pop("platforms", {}).items():
        if entry is None:
            platforms.pop(platform)
        else:
            platforms[platform] = entry
    return json.dumps({"version": version, "platforms": platforms, **overrides}).encode()


class FakeFeed:
    """Serves chain links, yank markers, and archive HEADs from memory."""

    def __init__(self, links: dict[str, bytes], yanked=(), heads=None, errors=None):
        self.links = links
        self.yanked = set(yanked)
        self.heads = heads or {}
        self.errors = errors or {}
        self.requests: list[str] = []

    def get(self, url: str) -> tuple[int, bytes]:
        self.requests.append(url)
        if url in self.errors:
            raise self.errors[url]
        for version, body in self.links.items():
            if url == f"{BASE}/next/{version}/acp_next.json":
                return 200, body
        for version in self.yanked:
            if url == f"{BASE}/yanked/{version}/acp_yanked.json":
                return 200, b'{"version": "%s", "reason": "test"}' % version.encode()
        return 404, b""

    def head(self, url: str) -> tuple[int, str, int]:
        self.requests.append(f"HEAD {url}")
        if url in self.errors:
            raise self.errors[url]
        return self.heads.get(url, (200, "application/zip", 100))


@pytest.fixture
def feed():
    def install(**kwargs):
        fake = FakeFeed(**kwargs)
        patchers = [
            patch("custom_agent_sources.antigravity._get", side_effect=fake.get),
            patch("custom_agent_sources.antigravity._head", side_effect=fake.head),
        ]
        for p in patchers:
            p.start()
        installed.extend(patchers)
        return fake

    installed: list = []
    yield install
    for p in installed:
        p.stop()


def _agent(version: str = "1.3.0") -> dict:
    return {"id": "antigravity-acp", "version": version}


class TestGetStableRelease:
    def test_one_hop_returns_the_linked_version(self, feed):
        feed(links={"1.3.0": _link("1.4.0")})

        release, error = antigravity.get_stable_release(_agent())

        assert error is None
        assert release.version == "1.4.0"
        assert release.distribution_type == "binary"
        assert release.source_url == f"{BASE}/next/1.3.0/acp_next.json"
        assert set(release.resolved_assets) == set(_FILES)
        assert release.resolved_assets["linux-aarch64"].archive_url == _archive(
            "1.4.0", "linux-aarch64"
        )

    def test_follows_the_chain_to_the_end(self, feed):
        fake = feed(links={"1.3.0": _link("1.4.0"), "1.4.0": _link("1.4.1")})

        release, error = antigravity.get_stable_release(_agent())

        assert error is None
        assert release.version == "1.4.1"
        assert fake.requests[:5] == [
            f"{BASE}/next/1.3.0/acp_next.json",
            f"{BASE}/yanked/1.4.0/acp_yanked.json",
            f"{BASE}/next/1.4.0/acp_next.json",
            f"{BASE}/yanked/1.4.1/acp_yanked.json",
            f"{BASE}/next/1.4.1/acp_next.json",
        ]
        assert sum(r.startswith("HEAD ") for r in fake.requests) == 6

    def test_no_link_for_current_version_means_no_update(self, feed):
        fake = feed(links={})

        assert antigravity.get_stable_release(_agent()) == (None, None)
        assert fake.requests == [f"{BASE}/next/1.3.0/acp_next.json"]

    def test_yanked_version_is_skipped(self, feed):
        feed(links={"1.3.0": _link("1.4.0"), "1.4.0": _link("1.4.1")}, yanked={"1.4.0"})

        release, error = antigravity.get_stable_release(_agent())

        assert error is None
        assert release.version == "1.4.1"

    def test_yanked_tail_falls_back_to_the_newest_good_version(self, feed):
        fake = feed(links={"1.3.0": _link("1.4.0"), "1.4.0": _link("1.4.1")}, yanked={"1.4.1"})

        release, error = antigravity.get_stable_release(_agent())

        assert error is None
        assert release.version == "1.4.0"
        assert f"HEAD {_archive('1.4.0', 'darwin-aarch64')}" in fake.requests

    def test_every_new_version_yanked_means_no_update(self, feed):
        # e.g. a maintainer rolled the registry back to 1.3.0 after yanking 1.4.0.
        fake = feed(links={"1.3.0": _link("1.4.0")}, yanked={"1.4.0"})

        assert antigravity.get_stable_release(_agent()) == (None, None)
        assert not any(r.startswith("HEAD ") for r in fake.requests)

    def test_missing_platform_is_an_error(self, feed):
        feed(links={"1.3.0": _link("1.4.0", platforms={"windows-aarch64": None})})

        release, error = antigravity.get_stable_release(_agent())

        assert release is None
        assert error.agent_id == "antigravity-acp"
        assert "expected platforms" in error.error

    def test_archive_outside_allowlist_is_an_error(self, feed):
        bad = {"archive": "https://example.com/agy.zip", "sha256": "a" * 64, "size": 100}
        feed(links={"1.3.0": _link("1.4.0", platforms={"linux-x86_64": bad})})

        release, error = antigravity.get_stable_release(_agent())

        assert release is None
        assert "allowlist" in error.error

    @pytest.mark.parametrize(
        "entry",
        [
            {"sha256": "ABC"},
            {"sha256": "a" * 63},
            {"size": 0},
            {"size": "100"},
            {"size": True},
        ],
    )
    def test_bad_asset_fields_are_errors(self, feed, entry):
        asset = {"archive": _archive("1.4.0", "linux-x86_64"), "sha256": "a" * 64, "size": 100}
        feed(links={"1.3.0": _link("1.4.0", platforms={"linux-x86_64": {**asset, **entry}})})

        release, error = antigravity.get_stable_release(_agent())

        assert release is None
        assert error is not None

    def test_version_going_down_is_an_error(self, feed):
        feed(links={"1.3.0": _link("1.2.9")})

        release, error = antigravity.get_stable_release(_agent())

        assert release is None
        assert "not newer" in error.error

    def test_malformed_json_is_an_error(self, feed):
        feed(links={"1.3.0": b"<html>oops</html>"})

        release, error = antigravity.get_stable_release(_agent())

        assert release is None
        assert "malformed" in error.error

    def test_chain_longer_than_cap_is_an_error(self, feed, monkeypatch):
        monkeypatch.setattr(antigravity, "MAX_HOPS", 2)
        feed(links={"1.3.0": _link("1.4.0"), "1.4.0": _link("1.4.1"), "1.4.1": _link("1.4.2")})

        release, error = antigravity.get_stable_release(_agent())

        assert release is None
        assert "longer than 2" in error.error

    @pytest.mark.parametrize(
        "head",
        [
            (404, "", -1),
            (200, "text/html", 100),
            (200, "application/zip", 99),
        ],
    )
    def test_archive_that_is_not_the_advertised_zip_is_an_error(self, feed, head):
        url = _archive("1.4.0", "windows-x86_64")
        feed(links={"1.3.0": _link("1.4.0")}, heads={url: head})

        release, error = antigravity.get_stable_release(_agent())

        assert release is None
        assert "windows-x86_64" in error.error

    def test_feed_unavailable_is_an_error(self, feed):
        url = f"{BASE}/next/1.3.0/acp_next.json"
        feed(links={}, errors={url: antigravity._FeedError(f"HTTP 503 for {url}")})

        release, error = antigravity.get_stable_release(_agent())

        assert release is None
        assert "HTTP 503" in error.error

    def test_archive_head_timeout_is_an_error(self, feed):
        url = _archive("1.4.0", "darwin-x86_64")
        feed(links={"1.3.0": _link("1.4.0")}, errors={url: antigravity._FeedError("timeout")})

        release, error = antigravity.get_stable_release(_agent())

        assert release is None
        assert "timeout" in error.error


class TestHttpStatusMapping:
    def _open_raising(self, exc):
        return patch.object(strict_http._OPENER, "open", side_effect=exc)

    def _http_error(self, code: int) -> urllib.error.HTTPError:
        return urllib.error.HTTPError("https://dl.google.com/x", code, "msg", {}, None)

    def test_404_is_end_of_chain(self):
        with self._open_raising(self._http_error(404)):
            assert antigravity._get(f"{BASE}/next/1.3.0/acp_next.json") == (404, b"")

    @pytest.mark.parametrize("code", [301, 302, 307, 403, 500, 502, 503])
    def test_redirects_4xx_and_5xx_are_feed_errors(self, code):
        with self._open_raising(self._http_error(code)), pytest.raises(antigravity._FeedError):
            antigravity._get(f"{BASE}/next/1.3.0/acp_next.json")

    def test_network_error_is_a_feed_error(self):
        with (
            self._open_raising(urllib.error.URLError("refused")),
            pytest.raises(antigravity._FeedError),
        ):
            antigravity._get(f"{BASE}/next/1.3.0/acp_next.json")

    def test_requests_bypass_caches(self):
        with self._open_raising(self._http_error(404)) as open_:
            antigravity._get(f"{BASE}/next/1.3.0/acp_next.json")
        request = open_.call_args.args[0]
        assert "?r=" in request.full_url
        assert request.get_header("Cache-control") == "no-cache"


class TestExampleLink:
    def test_publisher_format_parses(self):
        hop = antigravity._parse_link("0.0.1", EXAMPLE_LINK.encode(), "url")

        assert hop.version == "1.3.0"
        assert hop.sizes["darwin-aarch64"] == 111456962
        assert hop.assets["linux-aarch64"].archive_url.endswith("-linux-arm64.zip")


class TestRegistration:
    def test_update_versions_uses_the_plugin(self, feed):
        feed(links={"1.3.0": _link("1.4.0")})
        agent_data = {
            "id": "antigravity-acp",
            "version": "1.3.0",
            "distribution": {"binary": {p: {"archive": "x", "cmd": "./a"} for p in _FILES}},
        }

        update, error = check_agent_version(Path("antigravity-acp/agent.json"), agent_data)

        assert error is None
        assert update.latest_version == "1.4.0"
        assert update.resolved_assets["darwin-aarch64"].sha256 == "a" * 64


_CLI_FILES = {
    "darwin-aarch64": ("darwin-arm", "cli_mac_arm64.tar.gz", "./antigravity", "application/x-tar"),
    "darwin-x86_64": ("darwin-x64", "cli_mac_x64.tar.gz", "./antigravity", "application/x-tar"),
    "linux-aarch64": ("linux-arm", "cli_linux_arm64.tar.gz", "./antigravity", "application/x-tar"),
    "linux-x86_64": ("linux-x64", "cli_linux_x64.tar.gz", "./antigravity", "application/x-tar"),
    "windows-aarch64": (
        "windows-arm",
        "cli_windows_arm64.exe",
        "./cli_windows_arm64.exe",
        "application/x-msdos-program",
    ),
    "windows-x86_64": (
        "windows-x64",
        "cli_windows_x64.exe",
        "./cli_windows_x64.exe",
        "application/x-msdos-program",
    ),
}


def _cli_archive(version: str, platform: str, build_id: str = "6662629461196800") -> str:
    subdir, filename, _, _ = _CLI_FILES[platform]
    return f"{antigravity.CLI_ARCHIVE_PREFIX}{version}-{build_id}/{subdir}/{filename}"


def _cli_heads(version: str, build_id: str = "6662629461196800", size: int = 100) -> dict:
    return {
        _cli_archive(version, p, build_id): (200, content_type, size)
        for p, (_, _, _, content_type) in _CLI_FILES.items()
    }


def _cli_link(version: str, build_id: str = "6662629461196800", **overrides) -> bytes:
    platforms = {
        p: {
            "archive": _cli_archive(version, p, build_id),
            "sha256": "b" * 64,
            "size": 100,
            "cmd": cmd,
            "args": ["acp", "--process-per-session"],
        }
        for p, (_, _, cmd, _) in _CLI_FILES.items()
    }
    for platform, entry in overrides.pop("platforms", {}).items():
        if entry is None:
            platforms.pop(platform)
        else:
            platforms[platform] = entry
    return json.dumps({"version": version, "platforms": platforms, **overrides}).encode()


class TestCliReleases:
    def test_cli_link_resolves_gcs_assets_with_cmd_and_args(self, feed):
        feed(links={"1.5.2": _cli_link("1.5.25")}, heads=_cli_heads("1.5.25"))

        release, error = antigravity.get_stable_release(_agent("1.5.2"))

        assert error is None
        assert release.version == "1.5.25"
        assert set(release.resolved_assets) == set(_CLI_FILES)
        linux = release.resolved_assets["linux-x86_64"]
        assert linux.archive_url == _cli_archive("1.5.25", "linux-x86_64")
        assert linux.cmd == "./antigravity"
        assert linux.args == ("acp", "--process-per-session")
        win = release.resolved_assets["windows-x86_64"]
        assert win.archive_url == _cli_archive("1.5.25", "windows-x86_64")
        assert win.cmd == "./cli_windows_x64.exe"
        assert win.args == ("acp", "--process-per-session")

    def test_chain_transitions_from_legacy_python_to_cli(self, feed):
        feed(
            links={"1.5.1": _link("1.5.2"), "1.5.2": _cli_link("1.5.25")},
            heads=_cli_heads("1.5.25"),
        )

        release, error = antigravity.get_stable_release(_agent("1.5.1"))

        assert error is None
        assert release.version == "1.5.25"
        assert release.resolved_assets["darwin-aarch64"].cmd == "./antigravity"

    @pytest.mark.parametrize(
        ("platform", "content_type"),
        [
            ("darwin-aarch64", "application/gzip"),
            ("linux-x86_64", "application/octet-stream"),
            ("windows-x86_64", "application/vnd.microsoft.portable-executable"),
            ("windows-aarch64", "application/octet-stream"),
        ],
    )
    def test_accepts_alternate_valid_cli_content_types(self, feed, platform, content_type):
        heads = _cli_heads("1.5.25")
        heads[_cli_archive("1.5.25", platform)] = (200, content_type, 100)
        feed(links={"1.5.2": _cli_link("1.5.25")}, heads=heads)

        release, error = antigravity.get_stable_release(_agent("1.5.2"))

        assert error is None
        assert release.version == "1.5.25"

    @pytest.mark.parametrize(
        ("platform", "head"),
        [
            ("linux-x86_64", (200, "application/zip", 100)),
            ("linux-x86_64", (200, "text/html", 100)),
            ("windows-x86_64", (200, "application/x-tar", 100)),
            ("windows-x86_64", (200, "application/msdos-program", 100)),
            ("windows-x86_64", (200, "application/x-msdos-program", 99)),
        ],
    )
    def test_rejects_unexpected_cli_content_type_or_size(self, feed, platform, head):
        heads = _cli_heads("1.5.25")
        heads[_cli_archive("1.5.25", platform)] = head
        feed(links={"1.5.2": _cli_link("1.5.25")}, heads=heads)

        release, error = antigravity.get_stable_release(_agent("1.5.2"))

        assert release is None
        assert platform in error.error

    def test_rejects_cli_entry_missing_cmd(self, feed):
        entry = {
            "archive": _cli_archive("1.5.25", "linux-x86_64"),
            "sha256": "b" * 64,
            "size": 100,
            "args": ["acp", "--process-per-session"],
        }
        feed(
            links={"1.5.2": _cli_link("1.5.25", platforms={"linux-x86_64": entry})},
            heads=_cli_heads("1.5.25"),
        )

        release, error = antigravity.get_stable_release(_agent("1.5.2"))

        assert release is None
        assert "cmd" in error.error

    def test_rejects_cli_entry_missing_args(self, feed):
        entry = {
            "archive": _cli_archive("1.5.25", "linux-x86_64"),
            "sha256": "b" * 64,
            "size": 100,
            "cmd": "./antigravity",
        }
        feed(
            links={"1.5.2": _cli_link("1.5.25", platforms={"linux-x86_64": entry})},
            heads=_cli_heads("1.5.25"),
        )

        release, error = antigravity.get_stable_release(_agent("1.5.2"))

        assert release is None
        assert "missing required args" in error.error

    @pytest.mark.parametrize(
        ("platform", "bad_cmd"),
        [
            ("linux-x86_64", "./agy_acp_server.par"),
            ("linux-x86_64", "/bin/sh"),
            ("windows-aarch64", "./cli_windows_x64.exe"),
            ("windows-x86_64", "./agy_acp_server.exe"),
        ],
    )
    def test_rejects_disallowed_cli_cmd(self, feed, platform, bad_cmd):
        entry = {
            "archive": _cli_archive("1.5.25", platform),
            "sha256": "b" * 64,
            "size": 100,
            "cmd": bad_cmd,
            "args": ["acp", "--process-per-session"],
        }
        feed(
            links={"1.5.2": _cli_link("1.5.25", platforms={platform: entry})},
            heads=_cli_heads("1.5.25"),
        )

        release, error = antigravity.get_stable_release(_agent("1.5.2"))

        assert release is None
        assert "cmd" in error.error

    @pytest.mark.parametrize(
        "bad_args",
        [
            [],
            ["--uid="],
            ["acp", "--evil"],
            "acp",
            ["acp", 123],
        ],
    )
    def test_rejects_disallowed_cli_args(self, feed, bad_args):
        entry = {
            "archive": _cli_archive("1.5.25", "linux-x86_64"),
            "sha256": "b" * 64,
            "size": 100,
            "cmd": "./antigravity",
            "args": bad_args,
        }
        feed(
            links={"1.5.2": _cli_link("1.5.25", platforms={"linux-x86_64": entry})},
            heads=_cli_heads("1.5.25"),
        )

        release, error = antigravity.get_stable_release(_agent("1.5.2"))

        assert release is None
        assert "args" in error.error

    @pytest.mark.parametrize(
        "bad_url",
        [
            f"{antigravity.CLI_ARCHIVE_PREFIX}1.5.24-6662629461196800/linux-x64/cli_linux_x64.tar.gz",
            f"{antigravity.CLI_ARCHIVE_PREFIX}1.5.25-6662629461196800/darwin-arm/cli_mac_arm64.tar.gz",
            f"{antigravity.CLI_ARCHIVE_PREFIX}1.5.25-6662629461196800/linux-x64/cli_linux_x64.tar.gz?foo=1",
            f"{antigravity.CLI_ARCHIVE_PREFIX}../evil/cli_linux_x64.tar.gz",
        ],
    )
    def test_rejects_mismatched_or_unsafe_cli_url(self, feed, bad_url):
        entry = {
            "archive": bad_url,
            "sha256": "b" * 64,
            "size": 100,
            "cmd": "./antigravity",
            "args": ["acp", "--process-per-session"],
        }
        feed(
            links={"1.5.2": _cli_link("1.5.25", platforms={"linux-x86_64": entry})},
            heads=_cli_heads("1.5.25"),
        )

        release, error = antigravity.get_stable_release(_agent("1.5.2"))

        assert release is None
        assert "allowlist" in error.error

    def test_rejects_mixed_legacy_and_cli_platforms(self, feed):
        legacy_entry = {
            "archive": _archive("1.5.25", "linux-x86_64"),
            "sha256": "a" * 64,
            "size": 100,
        }
        feed(
            links={"1.5.2": _cli_link("1.5.25", platforms={"linux-x86_64": legacy_entry})},
            heads=_cli_heads("1.5.25"),
        )

        release, error = antigravity.get_stable_release(_agent("1.5.2"))

        assert release is None
        assert "mixed archive sources" in error.error

    def test_rejects_mixed_cli_build_ids(self, feed):
        other = {
            "archive": _cli_archive("1.5.25", "linux-x86_64", build_id="9999999999999999"),
            "sha256": "b" * 64,
            "size": 100,
            "cmd": "./antigravity",
            "args": ["acp", "--process-per-session"],
        }
        feed(
            links={"1.5.2": _cli_link("1.5.25", platforms={"linux-x86_64": other})},
            heads=_cli_heads("1.5.25"),
        )

        release, error = antigravity.get_stable_release(_agent("1.5.2"))

        assert release is None
        assert "mixed CLI build IDs" in error.error

    def test_apply_update_switches_manifest_from_python_to_cli(self, feed, tmp_path: Path):
        feed(links={"1.5.2": _cli_link("1.5.25")}, heads=_cli_heads("1.5.25"))
        agent_data = {
            "id": "antigravity-acp",
            "name": "Google Antigravity",
            "version": "1.5.2",
            "description": "Google's AI coding agent",
            "license_url": "https://antigravity.google/terms",
            "distribution": {
                "binary": {
                    "darwin-aarch64": {
                        "archive": _archive("1.5.2", "darwin-aarch64"),
                        "cmd": "./agy_acp_server.par",
                        "sha256": "0" * 64,
                    },
                    "darwin-x86_64": {
                        "archive": _archive("1.5.2", "darwin-x86_64"),
                        "cmd": "./agy_acp_server.par",
                        "sha256": "0" * 64,
                    },
                    "linux-x86_64": {
                        "archive": _archive("1.5.2", "linux-x86_64"),
                        "cmd": "./agy_acp_server.par",
                        "args": ["--uid="],
                        "sha256": "0" * 64,
                    },
                    "linux-aarch64": {
                        "archive": _archive("1.5.2", "linux-aarch64"),
                        "cmd": "./agy_acp_server.par",
                        "args": ["--uid="],
                        "sha256": "0" * 64,
                    },
                    "windows-x86_64": {
                        "archive": _archive("1.5.2", "windows-x86_64"),
                        "cmd": "./agy_acp_server.exe",
                        "sha256": "0" * 64,
                    },
                    "windows-aarch64": {
                        "archive": _archive("1.5.2", "windows-aarch64"),
                        "cmd": "./agy_acp_server.exe",
                        "sha256": "0" * 64,
                    },
                }
            },
        }
        agent_path = tmp_path / "agent.json"
        agent_path.write_text(json.dumps(agent_data, indent=2) + "\n")

        update, error = check_agent_version(agent_path, agent_data)
        assert error is None
        assert update is not None
        assert apply_update(update) is True

        updated = json.loads(agent_path.read_text())
        assert updated["version"] == "1.5.25"
        binary = updated["distribution"]["binary"]
        for platform, (_, _, expected_cmd, _) in _CLI_FILES.items():
            target = binary[platform]
            assert target["archive"] == _cli_archive("1.5.25", platform)
            assert target["cmd"] == expected_cmd
            assert target["args"] == ["acp", "--process-per-session"]
            assert target["sha256"] == "b" * 64

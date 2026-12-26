"""Ensure the binary updater publishes only complete releases that Proton signed."""

import io
import json
import shutil
import subprocess
import urllib.error
from email.message import Message
from unittest.mock import patch

import pytest

import strict_http
from custom_agent_sources import lumo_code
from update_versions import CUSTOM_AGENT_SOURCES, apply_update, check_agent_version

REPOSITORY = "https://github.com/ProtonLumo/lumo-code"
ARCHIVES = tuple(dict.fromkeys(lumo_code.PLATFORMS.values()))
WINDOWS = lumo_code.PLATFORMS["windows-x86_64"]

# Proton's published 0.6.10 manifest and signature.
SIGNED_MANIFEST = b"""\
lumo-code release v1
version 0.6.10
0e6587cfb71b936e27cfb9275ddedc485a93f5b0c5ddf83cb26aaf92a7fb10e6  lumo-aarch64-apple-darwin.tar.gz
aa122b0b75180e68f39d624b440e87f2009a49e67c3c064a412fa5c02cc1eac1  lumo-aarch64-unknown-linux-musl.tar.gz
3df19b3dd47c16ea37055825cfe562091daaf4be5ba24fad7379c74c46435bdc  lumo-x86_64-apple-darwin.tar.gz
cd028831e78d2b9b7989f31078fe43cd9a105c22c0589266bccf1afccc02ba45  lumo-x86_64-unknown-linux-musl.tar.gz
e4eb91312596939c0faa09a07f735704a3d0ed0c3bd04635c2165054c92420e6  lumo-x86_64-pc-windows-msvc.zip
"""  # noqa: E501
SIGNATURE = bytes.fromhex(
    "fe215486ed61eb061a8780a8a0ebcade4db7134b750a93609f58f20e3360f15a"
    "3f41f1a2213009763977821e39231b2c7a9224c101afe35f82d12f1c9fc8b805"
)


def url(version, name):
    return f"{lumo_code.RELEASES}/{version}/{name}"


def make_entry(version, digest="0" * 64):
    return {
        "id": "lumo-code",
        "version": version,
        "repository": REPOSITORY,
        "distribution": {
            "binary": {
                platform: {
                    "archive": url(version, name),
                    "sha256": digest,
                    "cmd": "./lumo.exe" if platform.startswith("windows") else "./lumo",
                    "args": ["acp"],
                }
                for platform, name in lumo_code.PLATFORMS.items()
            }
        },
    }


def make_manifest(version, digest="a" * 64):
    lines = [lumo_code.MANIFEST_HEADER, f"version {version}"]
    return "\n".join([*lines, *(f"{digest}  {name}" for name in ARCHIVES), ""]).encode()


@pytest.fixture
def entry():
    return make_entry("0.6.9")


@pytest.fixture
def feed():
    """URL -> GET body, HEAD (content type, length), or an exception to raise."""
    return {
        lumo_code.VERSION_URL: b"0.6.10\n",
        url("0.6.10", "release.txt"): make_manifest("0.6.10"),
        url("0.6.10", "release.txt.sig"): b"signature",
        **{url("0.6.10", name): ("application/octet-stream", 15_000_000) for name in ARCHIVES},
    }


class _Head(io.BytesIO):
    def __init__(self, content_type, length):
        super().__init__()
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        self.headers["Content-Length"] = str(length)


def check(entry, feed, tmp_path, verify=False):
    """Runs the real update check over a fake transport; returns (path, requests, update, error)."""
    path = tmp_path / "agent.json"
    path.write_text(json.dumps(entry))
    requests = []

    def open_(request, timeout):
        requests.append((request.method, request.full_url))
        response = feed.get(request.full_url)
        if response is None:
            raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)
        if isinstance(response, Exception):
            raise response
        if request.method == "HEAD":
            return _Head(*response)
        return io.BytesIO(response)

    verify_signature = lumo_code._verify_signature if verify else lambda *_: None
    with (
        patch.object(strict_http._OPENER, "open", side_effect=open_),
        patch.object(lumo_code, "_verify_signature", verify_signature),
    ):
        return path, requests, *check_agent_version(path, entry)


def test_is_registered_for_the_stable_channel():
    assert CUSTOM_AGENT_SOURCES[("lumo-code", "stable")] is lumo_code.get_stable_release


def test_updates_all_binary_urls_and_checksums(entry, feed, tmp_path):
    path, requests, update, error = check(entry, feed, tmp_path)
    assert error is None
    assert update.latest_version == "0.6.10"
    assert update.source_url == url("0.6.10", "release.txt")
    assert update.repository == REPOSITORY
    assert sorted(u for method, u in requests if method == "HEAD") == sorted(
        url("0.6.10", name) for name in ARCHIVES
    )
    assert apply_update(update)
    updated = json.loads(path.read_text())
    assert updated == make_entry("0.6.10", "a" * 64)


def test_current_version_is_up_to_date_without_probing_archives(feed, tmp_path):
    _, requests, update, error = check(make_entry("0.6.10", "a" * 64), feed, tmp_path)
    assert (update, error) == (None, None)
    assert [method for method, _ in requests] == ["GET"] * 3


def test_compares_versions_numerically(feed, tmp_path):
    _, _, update, error = check(make_entry("0.6.2"), feed, tmp_path)
    assert error is None
    assert update.latest_version == "0.6.10"


def test_checks_only_platforms_in_agent_json(entry, feed, tmp_path):
    del entry["distribution"]["binary"]["windows-x86_64"]
    del feed[url("0.6.10", WINDOWS)]
    feed[url("0.6.10", "release.txt")] = make_manifest("0.6.10").replace(WINDOWS.encode(), b"new")
    _, _, update, error = check(entry, feed, tmp_path)
    assert error is None
    assert set(update.resolved_assets) == set(entry["distribution"]["binary"])


MANIFEST_ERROR = f"{url('0.6.10', 'release.txt')} is not the manifest for 0.6.10"
DIGEST_ERROR = f"{url('0.6.10', 'release.txt')} has no valid sha256 for {WINDOWS}"


def _break(fault, entry, feed):
    manifest_url = url("0.6.10", "release.txt")
    windows_line = f"{'a' * 64}  {WINDOWS}".encode()
    match fault:
        case "no_platforms":
            entry["distribution"]["binary"] = {}
        case "unknown_platform":
            entry["distribution"]["binary"]["windows-aarch64"] = {"archive": "x"}
        case "html_version":
            feed[lumo_code.VERSION_URL] = b"<html></html>"
        case "prerelease":
            feed[lumo_code.VERSION_URL] = b"0.7.0-rc1\n"
        case "path_in_version":
            feed[lumo_code.VERSION_URL] = b"0.6.10/../0.6.8\n"
        case "non_ascii_digits":
            feed[lumo_code.VERSION_URL] = "0.6.1\u0661".encode()
        case "older_version":
            feed[lumo_code.VERSION_URL] = b"0.6.8\n"
        case "other_header":
            feed[manifest_url] = feed[manifest_url].replace(b"release v1", b"release v2")
        case "other_version":
            feed[manifest_url] = make_manifest("0.6.8")
        case "empty_manifest":
            feed[manifest_url] = b""
        case "missing_archive":
            feed[manifest_url] = feed[manifest_url].replace(windows_line, b"")
        case "short_digest":
            feed[manifest_url] = feed[manifest_url].replace(windows_line, windows_line[1:])
        case "not_hex":
            feed[manifest_url] = feed[manifest_url].replace(windows_line, b"g" + windows_line[1:])


@pytest.mark.parametrize(
    ("fault", "message"),
    [
        ("no_platforms", "agent.json has no binary platforms"),
        ("unknown_platform", "no Lumo Code build is known for windows-aarch64"),
        ("html_version", "unexpected version '<html></html>'"),
        ("prerelease", "unexpected version '0.7.0-rc1'"),
        ("path_in_version", "unexpected version '0.6.10/../0.6.8'"),
        ("non_ascii_digits", "unexpected version '0.6.1\u0661'"),
        ("older_version", "latest version 0.6.8 is older than 0.6.9; update by hand"),
        ("other_header", MANIFEST_ERROR),
        ("other_version", MANIFEST_ERROR),
        ("empty_manifest", MANIFEST_ERROR),
        ("missing_archive", DIGEST_ERROR),
        ("short_digest", DIGEST_ERROR),
        ("not_hex", DIGEST_ERROR),
    ],
)
def test_rejects_unusable_feed(entry, feed, tmp_path, fault, message):
    _break(fault, entry, feed)
    _, _, update, error = check(entry, feed, tmp_path)
    assert update is None
    assert error.agent_id == "lumo-code"
    assert message in error.error


def test_new_digests_for_the_current_version_are_reported(feed, tmp_path):
    entry = make_entry("0.6.10", "a" * 64)
    entry["distribution"]["binary"]["windows-x86_64"]["sha256"] = "b" * 64
    _, _, update, error = check(entry, feed, tmp_path)
    assert update is None
    assert "0.6.10 has new digests for windows-x86_64; update by hand" in error.error


@pytest.mark.parametrize(
    ("head", "got"),
    [
        (("text/html", 15_000_000), "got text/html, 15000000 bytes"),
        (("application/octet-stream", 0), "got application/octet-stream, 0 bytes"),
    ],
    ids=["html", "empty"],
)
def test_rejects_url_that_does_not_serve_an_archive(entry, feed, tmp_path, head, got):
    feed[url("0.6.10", WINDOWS)] = head
    _, _, update, error = check(entry, feed, tmp_path)
    assert update is None
    assert f"{url('0.6.10', WINDOWS)}: {got}" in error.error


@pytest.mark.parametrize(
    "broken",
    [
        lumo_code.VERSION_URL,
        url("0.6.10", "release.txt"),
        url("0.6.10", "release.txt.sig"),
        url("0.6.10", WINDOWS),
    ],
)
@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (lambda u: urllib.error.HTTPError(u, 302, "Found", {}, None), "HTTP 302 for {}"),
        (lambda u: urllib.error.URLError("refused"), "{}: <urlopen error refused>"),
        (lambda u: TimeoutError("timed out"), "{}: timed out"),
    ],
    ids=["redirect", "refused", "timeout"],
)
def test_request_failures_are_reported(entry, feed, tmp_path, broken, failure, message):
    feed[broken] = failure(broken)
    _, _, update, error = check(entry, feed, tmp_path)
    assert update is None
    assert message.format(broken) in error.error


def _openssl_verifies_ed25519():
    if not shutil.which("openssl"):
        return False
    usage = subprocess.run(["openssl", "pkeyutl", "-help"], capture_output=True)
    return b"-rawin" in usage.stdout + usage.stderr


needs_openssl = pytest.mark.skipif(
    not _openssl_verifies_ed25519(), reason="needs OpenSSL 3 (macOS ships LibreSSL)"
)


@needs_openssl
def test_accepts_a_release_proton_signed(entry, feed, tmp_path):
    feed[url("0.6.10", "release.txt")] = SIGNED_MANIFEST
    feed[url("0.6.10", "release.txt.sig")] = SIGNATURE
    _, _, update, error = check(entry, feed, tmp_path, verify=True)
    assert error is None
    assert update.resolved_assets["windows-x86_64"].sha256.startswith("e4eb9131")


@needs_openssl
@pytest.mark.parametrize(
    ("manifest", "signature"),
    [
        (SIGNED_MANIFEST.replace(b"e4eb9131", b"00000000"), SIGNATURE),
        (SIGNED_MANIFEST, SIGNATURE[:-1]),
        (SIGNED_MANIFEST, b""),
        (SIGNED_MANIFEST, bytes(64)),
    ],
    ids=["tampered", "truncated", "empty", "foreign"],
)
def test_rejects_a_release_proton_did_not_sign(entry, feed, tmp_path, manifest, signature):
    feed[url("0.6.10", "release.txt")] = manifest
    feed[url("0.6.10", "release.txt.sig")] = signature
    _, _, update, error = check(entry, feed, tmp_path, verify=True)
    assert update is None
    assert "could not verify Proton's signature" in error.error


@pytest.mark.parametrize(
    "failure",
    [FileNotFoundError("openssl"), subprocess.TimeoutExpired("openssl", 30)],
    ids=["missing", "timeout"],
)
def test_unverifiable_signature_is_an_error(entry, feed, tmp_path, failure):
    with patch.object(subprocess, "run", side_effect=failure):
        _, _, update, error = check(entry, feed, tmp_path, verify=True)
    assert update is None
    assert "could not run openssl" in error.error

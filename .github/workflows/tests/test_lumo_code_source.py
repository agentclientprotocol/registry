"""Tests for Proton Lumo Code's signed, non-GitHub release source."""

import json
import shutil
import subprocess
from unittest.mock import patch

import pytest

from custom_agent_sources import lumo_code
from update_versions import CUSTOM_AGENT_SOURCES, apply_update, check_agent_version

VERSION = "0.6.10"
OLD_VERSION = "0.6.9"
SIGNATURE = b"test-signature"
FILENAMES = tuple(dict.fromkeys(lumo_code.PLATFORMS.values()))
DIGESTS = {filename: f"{index + 1:064x}" for index, filename in enumerate(FILENAMES)}


def digest(filename, offset=0):
    return f"{int(DIGESTS[filename], 16) + offset:064x}"


def manifest(version=VERSION, omitted=()):
    lines = ["lumo-code release v1", f"version {version}"]
    for filename in FILENAMES:
        if filename not in omitted:
            lines.append(f"{digest(filename)}  {filename}")
    return ("\n".join(lines) + "\n").encode()


def archive_url(version, filename):
    return f"{lumo_code.RELEASE_BASE}/{version}/{filename}"


def entry(version=OLD_VERSION):
    return {
        "id": "lumo-code",
        "version": version,
        "repository": "https://github.com/ProtonLumo/lumo-code",
        "distribution": {
            "binary": {
                platform: {
                    "archive": f"https://example.invalid/{version}/{filename}",
                    "sha256": "0" * 64,
                    "cmd": "./lumo.exe" if platform.startswith("windows") else "./lumo",
                    "args": ["acp"],
                }
                for platform, filename in lumo_code.PLATFORMS.items()
            }
        },
    }


def pin(entry_data, version=VERSION, digest_offset=0):
    entry_data["version"] = version
    for platform, filename in lumo_code.PLATFORMS.items():
        target = entry_data["distribution"]["binary"][platform]
        target["archive"] = archive_url(version, filename)
        target["sha256"] = digest(filename, digest_offset)
    return entry_data


def fake_fetch(body, signature=SIGNATURE, versioned_body=None, versioned_signature=None):
    versioned_body = body if versioned_body is None else versioned_body
    versioned_signature = signature if versioned_signature is None else versioned_signature

    def fetch(url):
        if url == lumo_code.LATEST_MANIFEST_URL:
            return body
        if url == lumo_code.LATEST_SIGNATURE_URL:
            return signature
        if url == f"{lumo_code.RELEASE_BASE}/{VERSION}/release.txt":
            return versioned_body
        if url == f"{lumo_code.RELEASE_BASE}/{VERSION}/release.txt.sig":
            return versioned_signature
        raise AssertionError(f"unexpected URL: {url}")

    return fetch


def check(entry_data, tmp_path, body=None, **fetch_kwargs):
    path = tmp_path / "agent.json"
    path.write_text(json.dumps(entry_data))
    body = manifest() if body is None else body
    with (
        patch.object(lumo_code, "_fetch", side_effect=fake_fetch(body, **fetch_kwargs)),
        patch.object(lumo_code, "_verify_signature"),
        patch(
            "update_versions.get_github_release_versions", side_effect=AssertionError("GitHub used")
        ),
        patch(
            "update_versions.get_github_release_digests", side_effect=AssertionError("GitHub used")
        ),
    ):
        return path, *check_agent_version(path, entry_data)


def test_is_registered_for_the_stable_channel():
    assert CUSTOM_AGENT_SOURCES[("lumo-code", "stable")] is lumo_code.get_stable_release


def test_signed_release_updates_all_targets_without_github(tmp_path):
    path, update, error = check(entry(), tmp_path)

    assert error is None
    assert update is not None
    assert update.latest_version == VERSION
    assert update.source_url == f"{lumo_code.RELEASE_BASE}/{VERSION}/release.txt"
    assert apply_update(update)

    updated = json.loads(path.read_text())
    assert updated["version"] == VERSION
    for platform, filename in lumo_code.PLATFORMS.items():
        target = updated["distribution"]["binary"][platform]
        assert target["archive"] == archive_url(VERSION, filename)
        assert target["sha256"] == digest(filename)
        expected_cmd = "./lumo.exe" if platform.startswith("windows") else "./lumo"
        assert target["cmd"] == expected_cmd
        assert target["args"] == ["acp"]


def test_current_signed_release_is_idempotent(tmp_path):
    path, update, error = check(pin(entry(VERSION)), tmp_path)
    assert (update, error) == (None, None)
    assert json.loads(path.read_text())["version"] == VERSION


def test_same_version_with_changed_signed_digest_needs_manual_review(tmp_path):
    changed = pin(entry(VERSION), digest_offset=100)
    _, update, error = check(changed, tmp_path)
    assert update is None
    assert error is not None
    assert "update by hand" in error.error


def test_older_latest_release_never_downgrades(tmp_path):
    # The registry can be ahead of a rolled-back latest pointer.
    current = pin(entry("0.6.11"), version="0.6.11")
    _, update, error = check(current, tmp_path, body=manifest(VERSION))
    assert update is None
    assert error is None


def test_invalid_signature_is_an_error_and_never_falls_back(tmp_path):
    path = tmp_path / "agent.json"
    data = entry()
    path.write_text(json.dumps(data))
    with (
        patch.object(lumo_code, "_fetch", side_effect=fake_fetch(manifest())),
        patch.object(
            lumo_code, "_verify_signature", side_effect=lumo_code._FeedError("bad signature")
        ),
        patch(
            "update_versions.get_github_release_versions", side_effect=AssertionError("GitHub used")
        ),
    ):
        update, error = check_agent_version(path, data)
    assert update is None
    assert error is not None
    assert "bad signature" in error.error


def test_missing_declared_asset_is_an_error(tmp_path):
    filename = lumo_code.PLATFORMS["windows-x86_64"]
    _, update, error = check(entry(), tmp_path, body=manifest(omitted=(filename,)))
    assert update is None
    assert error is not None
    assert filename in error.error


def test_latest_and_versioned_manifest_must_match(tmp_path):
    _, update, error = check(
        entry(),
        tmp_path,
        body=manifest(VERSION),
        versioned_body=manifest("0.6.11"),
    )
    assert update is None
    assert error is not None
    assert "does not match" in error.error


def test_malformed_manifest_is_an_error(tmp_path):
    _, update, error = check(entry(), tmp_path, body=b"not a lumo manifest\n")
    assert update is None
    assert error is not None
    assert "manifest" in error.error


def test_unknown_declared_platform_is_an_error(tmp_path):
    data = entry()
    data["distribution"]["binary"]["linux-riscv64"] = {"archive": "x", "cmd": "./lumo"}
    _, update, error = check(data, tmp_path)
    assert update is None
    assert error is not None
    assert "linux-riscv64" in error.error


def _openssl_has_rawin():
    if shutil.which("openssl") is None:
        return False
    try:
        result = subprocess.run(
            ["openssl", "pkeyutl", "-help"],
            capture_output=True,
            timeout=10,
            check=False,
        )
        return b"rawin" in result.stdout + result.stderr
    except (OSError, subprocess.SubprocessError):
        return False


@pytest.mark.skipif(
    not _openssl_has_rawin(), reason="OpenSSL with Ed25519 rawin support is required"
)
def test_real_proton_signature_vector_and_tamper_detection():
    body = (
        b"lumo-code release v1\n"
        b"version 0.6.10\n"
        b"0e6587cfb71b936e27cfb9275ddedc485a93f5b0c5ddf83cb26aaf92a7fb10e6  "
        b"lumo-aarch64-apple-darwin.tar.gz\n"
        b"aa122b0b75180e68f39d624b440e87f2009a49e67c3c064a412fa5c02cc1eac1  "
        b"lumo-aarch64-unknown-linux-musl.tar.gz\n"
        b"3df19b3dd47c16ea37055825cfe562091daaf4be5ba24fad7379c74c46435bdc  "
        b"lumo-x86_64-apple-darwin.tar.gz\n"
        b"cd028831e78d2b9b7989f31078fe43cd9a105c22c0589266bccf1afccc02ba45  "
        b"lumo-x86_64-unknown-linux-musl.tar.gz\n"
        b"e4eb91312596939c0faa09a07f735704a3d0ed0c3bd04635c2165054c92420e6  "
        b"lumo-x86_64-pc-windows-msvc.zip\n"
    )
    signature = bytes.fromhex(
        "fe215486ed61eb061a8780a8a0ebcade4db7134b750a93609f58f20e3360f15a"
        "3f41f1a2213009763977821e39231b2c7a9224c101afe35f82d12f1c9fc8b805"
    )
    lumo_code._verify_signature(body, signature)
    with pytest.raises(lumo_code._FeedError):
        lumo_code._verify_signature(body + b"tampered\n", signature)

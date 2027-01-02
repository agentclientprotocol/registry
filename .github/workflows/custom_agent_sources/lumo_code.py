"""Lumo Code's stable channel: Proton's download server, not GitHub Releases.

`latest/VERSION` names the newest release. That version's own folder holds `release.txt`,
which lists every archive's sha256, and its Ed25519 signature. Like `lumo update`, this
takes the version and digests only from the signed file and refuses an older release.
"""

import re
import subprocess
import tempfile
import urllib.error
from pathlib import Path

import strict_http
from common import LatestRelease, ResolvedAsset, UpdateError
from registry_utils import version_tuple

AGENT_ID = "lumo-code"
RELEASES = "https://lumo.protondownload.com/code"
VERSION_URL = f"{RELEASES}/latest/VERSION"
MANIFEST_HEADER = "lumo-code release v1"

# The key pinned in Proton's install.sh and built into `lumo update`.
RELEASE_PUBLIC_KEY = """-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEAMNuQBt3lplOuLjQdGUxvpaNRtXuUTF6HNeZA8OYJp90=
-----END PUBLIC KEY-----
"""

# Registry platform -> archive name. The Linux builds are static, so glibc and musl share them.
PLATFORMS = {
    "darwin-aarch64": "lumo-aarch64-apple-darwin.tar.gz",
    "darwin-x86_64": "lumo-x86_64-apple-darwin.tar.gz",
    "linux-aarch64": "lumo-aarch64-unknown-linux-musl.tar.gz",
    "linux-aarch64-musl": "lumo-aarch64-unknown-linux-musl.tar.gz",
    "linux-x86_64": "lumo-x86_64-unknown-linux-musl.tar.gz",
    "linux-x86_64-musl": "lumo-x86_64-unknown-linux-musl.tar.gz",
    "windows-x86_64": "lumo-x86_64-pc-windows-msvc.zip",
}

_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
_SHA256 = re.compile(r"[0-9a-f]{64}")


class _FeedError(Exception):
    """Why no release can be reported; becomes the UpdateError in the run summary."""


def _failure(url: str, e: Exception) -> _FeedError:
    if isinstance(e, urllib.error.HTTPError):
        return _FeedError(f"HTTP {e.code} for {url}")
    return _FeedError(f"{url}: {e}")


def _fetch(url: str) -> bytes:
    try:
        with strict_http.open_url(url) as response:
            return response.read()
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise _failure(url, e) from e


def _check_archive(url: str) -> None:
    try:
        content_type, length = strict_http.head(url)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise _failure(url, e) from e
    if content_type != "application/octet-stream" or length <= 0:
        raise _FeedError(f"{url}: got {content_type}, {length} bytes; expected an archive")


def _verify_signature(url: str, manifest: bytes, signature: bytes) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        key_path, manifest_path, signature_path = (Path(tmp, n) for n in ("key", "txt", "sig"))
        key_path.write_text(RELEASE_PUBLIC_KEY)
        manifest_path.write_bytes(manifest)
        signature_path.write_bytes(signature)
        command = ["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", key_path, "-rawin"]
        command += ["-in", manifest_path, "-sigfile", signature_path]
        try:
            result = subprocess.run(command, capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise _FeedError(f"could not run openssl: {e}") from e
    if result.returncode != 0:
        reason = (result.stdout + result.stderr).decode(errors="replace").strip().partition("\n")[0]
        raise _FeedError(f"{url}: could not verify Proton's signature: {reason}")


def _signed_digests(version: str, manifest_url: str) -> dict[str, str]:
    """Returns archive name -> sha256 from the version's verified manifest."""
    manifest = _fetch(manifest_url)
    _verify_signature(manifest_url, manifest, _fetch(f"{manifest_url}.sig"))
    lines = manifest.decode(errors="replace").splitlines()
    # An old, validly signed manifest could be served from a newer version's folder.
    if lines[:2] != [MANIFEST_HEADER, f"version {version}"]:
        raise _FeedError(f"{manifest_url} is not the manifest for {version}")
    return {name: digest for digest, _, name in (line.partition("  ") for line in lines[2:])}


def _resolve(agent_data: dict) -> LatestRelease:
    platforms = agent_data.get("distribution", {}).get("binary", {})
    if not platforms:
        raise _FeedError("agent.json has no binary platforms")
    for platform in platforms:
        if platform not in PLATFORMS:
            raise _FeedError(f"no Lumo Code build is known for {platform}")

    # Files in latest/ are replaced one by one, so only the version is read from there.
    version = _fetch(VERSION_URL).decode(errors="replace").strip()
    if not _VERSION.fullmatch(version):
        raise _FeedError(f"{VERSION_URL}: unexpected version {version[:40]!r}")
    current = agent_data.get("version", "")
    if version_tuple(version) < version_tuple(current):
        raise _FeedError(f"latest version {version} is older than {current}; update by hand")

    manifest_url = f"{RELEASES}/{version}/release.txt"
    digests = _signed_digests(version, manifest_url)
    assets: dict[str, ResolvedAsset] = {}
    for platform in platforms:
        name = PLATFORMS[platform]
        digest = digests.get(name, "")
        if not _SHA256.fullmatch(digest):
            raise _FeedError(f"{manifest_url} has no valid sha256 for {name}")
        assets[platform] = ResolvedAsset(f"{RELEASES}/{version}/{name}", digest)

    if version == current:
        # A rebuild under the same version would leave agent.json pinned to stale digests.
        changed = [p for p, a in assets.items() if a.sha256 != platforms[p].get("sha256")]
        if changed:
            raise _FeedError(
                f"current version {version} has new digests for {', '.join(changed)}; "
                "update by hand"
            )
    else:
        for url in dict.fromkeys(asset.archive_url for asset in assets.values()):
            _check_archive(url)

    return LatestRelease(
        version=version,
        distribution_type="binary",
        source_url=manifest_url,
        repository=agent_data.get("repository", ""),
        resolved_assets=assets,
    )


def get_stable_release(agent_data: dict) -> tuple[LatestRelease | None, UpdateError | None]:
    try:
        return _resolve(agent_data), None
    except _FeedError as e:
        return None, UpdateError(agent_data.get("id", AGENT_ID), f"Lumo Code releases: {e}")

"""Proton Lumo Code's signed release manifest, without GitHub Releases."""

import re
import subprocess
import tempfile
import urllib.error
from pathlib import Path

import strict_http
from common import LatestRelease, ResolvedAsset, UpdateError
from registry_utils import version_tuple

AGENT_ID = "lumo-code"
RELEASE_BASE = "https://lumo.protondownload.com/code"
LATEST_MANIFEST_URL = f"{RELEASE_BASE}/latest/release.txt"
LATEST_SIGNATURE_URL = f"{RELEASE_BASE}/latest/release.txt.sig"

# The same pinned key is used by Proton's install.sh and the lumo updater.
RELEASE_PUBLIC_KEY = """-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEAMNuQBt3lplOuLjQdGUxvpaNRtXuUTF6HNeZA8OYJp90=
-----END PUBLIC KEY-----"""

# Proton ships static musl builds; generic Linux targets use them on glibc too.
PLATFORMS = {
    "darwin-aarch64": "lumo-aarch64-apple-darwin.tar.gz",
    "darwin-x86_64": "lumo-x86_64-apple-darwin.tar.gz",
    "linux-aarch64": "lumo-aarch64-unknown-linux-musl.tar.gz",
    "linux-x86_64": "lumo-x86_64-unknown-linux-musl.tar.gz",
    "linux-aarch64-musl": "lumo-aarch64-unknown-linux-musl.tar.gz",
    "linux-x86_64-musl": "lumo-x86_64-unknown-linux-musl.tar.gz",
    "windows-x86_64": "lumo-x86_64-pc-windows-msvc.zip",
}

_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
_SHA256 = re.compile(r"[0-9a-fA-F]{64}")
_NO_CACHE = {"Cache-Control": "no-cache", "Pragma": "no-cache"}


class _FeedError(Exception):
    """The signed release feed is unavailable or unsafe to consume."""


def _fetch(url: str) -> bytes:
    try:
        with strict_http.open_url(url, headers=_NO_CACHE) as response:
            return response.read()
    except urllib.error.HTTPError as e:
        raise _FeedError(f"HTTP {e.code} for {url}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise _FeedError(f"{url}: {e}") from e


def _verify_signature(manifest: bytes, signature: bytes) -> None:
    if len(signature) != 64:
        raise _FeedError("release signature must be exactly 64 bytes")
    with tempfile.TemporaryDirectory(prefix="lumo-code-release-") as directory:
        root = Path(directory)
        manifest_path = root / "release.txt"
        signature_path = root / "release.txt.sig"
        key_path = root / "release.pub"
        manifest_path.write_bytes(manifest)
        signature_path.write_bytes(signature)
        key_path.write_text(RELEASE_PUBLIC_KEY)
        try:
            result = subprocess.run(
                [
                    "openssl",
                    "pkeyutl",
                    "-verify",
                    "-pubin",
                    "-inkey",
                    str(key_path),
                    "-rawin",
                    "-in",
                    str(manifest_path),
                    "-sigfile",
                    str(signature_path),
                ],
                capture_output=True,
                timeout=20,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as e:
            raise _FeedError(f"OpenSSL with Ed25519 support is required: {e}") from e
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).decode("utf-8", "replace").strip()
        suffix = f": {detail[-500:]}" if detail else ""
        raise _FeedError(f"release signature verification failed{suffix}")


def _parse_manifest(body: bytes) -> tuple[str, dict[str, str]]:
    try:
        lines = body.decode("utf-8").splitlines()
    except UnicodeDecodeError as e:
        raise _FeedError("release manifest is not UTF-8") from e
    if len(lines) < 2 or lines[0] != "lumo-code release v1":
        raise _FeedError("release manifest has an invalid header")
    version_parts = lines[1].split()
    if len(version_parts) != 2 or version_parts[0] != "version":
        raise _FeedError("release manifest has no valid version line")
    version = version_parts[1]
    if not _VERSION.fullmatch(version):
        raise _FeedError(f"release manifest has invalid version {version!r}")

    assets: dict[str, str] = {}
    for line in lines[2:]:
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) != 2:
            raise _FeedError(f"malformed release manifest line: {line!r}")
        digest, filename = parts
        if not _SHA256.fullmatch(digest):
            raise _FeedError(f"invalid SHA-256 for {filename!r}")
        if not filename or filename in {".", ".."} or "/" in filename or "\\" in filename:
            raise _FeedError(f"unsafe asset filename {filename!r}")
        if filename in assets:
            raise _FeedError(f"duplicate asset filename {filename!r}")
        assets[filename] = digest.lower()
    return version, assets


def _resolve(agent_data: dict) -> LatestRelease | None:
    platforms = agent_data.get("distribution", {}).get("binary", {})
    if not platforms:
        raise _FeedError("agent.json has no binary platforms")
    for platform in platforms:
        if platform not in PLATFORMS:
            raise _FeedError(f"no Lumo Code build is known for {platform}")

    latest_manifest = _fetch(LATEST_MANIFEST_URL)
    latest_signature = _fetch(LATEST_SIGNATURE_URL)
    _verify_signature(latest_manifest, latest_signature)
    version, manifest_assets = _parse_manifest(latest_manifest)

    manifest_url = f"{RELEASE_BASE}/{version}/release.txt"
    signature_url = f"{RELEASE_BASE}/{version}/release.txt.sig"
    if _fetch(manifest_url) != latest_manifest or _fetch(signature_url) != latest_signature:
        raise _FeedError(f"versioned manifest {manifest_url} does not match latest")

    resolved_assets: dict[str, ResolvedAsset] = {}
    for platform in platforms:
        filename = PLATFORMS[platform]
        digest = manifest_assets.get(filename)
        if digest is None:
            raise _FeedError(f"signed manifest lists no {filename}")
        resolved_assets[platform] = ResolvedAsset(
            archive_url=f"{RELEASE_BASE}/{version}/{filename}",
            sha256=digest,
        )

    current = agent_data.get("version", "0.0.0")
    if version_tuple(version) < version_tuple(current):
        return None
    if version == current:
        changed = [
            platform
            for platform, asset in resolved_assets.items()
            if platforms[platform].get("archive") != asset.archive_url
            or platforms[platform].get("sha256", "").lower() != asset.sha256
        ]
        if changed:
            raise _FeedError(
                f"current version {version} has changed signed assets for "
                f"{', '.join(changed)}; update by hand"
            )

    return LatestRelease(
        version=version,
        distribution_type="binary",
        source_url=manifest_url,
        repository=agent_data.get("repository", ""),
        resolved_assets=resolved_assets,
    )


def get_stable_release(agent_data: dict) -> tuple[LatestRelease | None, UpdateError | None]:
    try:
        return _resolve(agent_data), None
    except _FeedError as e:
        return None, UpdateError(agent_data.get("id", AGENT_ID), f"Lumo Code release: {e}")

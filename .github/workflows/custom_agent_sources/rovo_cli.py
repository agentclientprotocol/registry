"""Rovo CLI's stable channel: the manifest its installer reads, not GitHub Releases.

The stable installer and in-place updater both read `MANIFEST_URL`. It names the current
`version` and one zip per target, each at a content-addressed URL that embeds the target,
the SHA-256 and the version. A rebuild of the current version is reported as an error.
"""

import json
import re
import urllib.error

import strict_http
from common import LatestRelease, ResolvedAsset, UpdateError

AGENT_ID = "rovo-cli"
ASSETS_PREFIX = "https://rovo-cli-cdn.prod-east.frontend.public.atl-paas.net/assets/"
MANIFEST_URL = f"{ASSETS_PREFIX}cli/rovo-cli/manifest.json"
# The manifest format this source understands. A new schema or layout needs review.
SCHEMA = "rovo-cli-staging@v2"
LAYOUT = "v2"

# Registry platform -> manifest asset target.
PLATFORMS = {
    "darwin-aarch64": "darwin-arm64",
    "darwin-x86_64": "darwin-x86_64",
    "linux-aarch64": "linux-aarch64",
    "linux-x86_64": "linux-x86_64",
    "windows-x86_64": "win32-x86_64",
}

_VERSION = re.compile(r"\d+\.\d+\.\d+")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_NO_CACHE = {"Cache-Control": "no-cache"}


class _FeedError(Exception):
    """The manifest is unreachable or wrong, or an archive does not match it."""


def _failure(url: str, e: Exception) -> _FeedError:
    if isinstance(e, urllib.error.HTTPError):
        return _FeedError(f"HTTP {e.code} for {url}")
    return _FeedError(f"{url}: {e}")


def _fetch_json(url: str) -> dict:
    try:
        with strict_http.open_url(url, headers=_NO_CACHE) as response:
            body = response.read()
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise _failure(url, e) from e
    try:
        data = json.loads(body)
    except ValueError as e:
        raise _FeedError(f"{url}: not JSON") from e
    if not isinstance(data, dict):
        raise _FeedError(f"{url}: expected a JSON object")
    return data


def _head(url: str) -> tuple[str, int]:
    try:
        return strict_http.head(url, _NO_CACHE)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise _failure(url, e) from e


def _asset(assets: dict, platform: str, version: str) -> tuple[str, str, int]:
    """Return (url, sha256, size) for `platform`, bound to `version` and its own digest."""
    if platform not in PLATFORMS:
        raise _FeedError(f"no Rovo CLI build is known for {platform}")
    target = PLATFORMS[platform]
    asset = assets.get(target)
    asset = asset if isinstance(asset, dict) else {}
    url, digest, size = asset.get("url"), asset.get("sha256"), asset.get("size")
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        raise _FeedError(f"{platform}: sha256 is not 64 lowercase hex chars")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        raise _FeedError(f"{platform}: size must be a positive int")
    if (
        not isinstance(url, str)
        or not url.startswith(ASSETS_PREFIX)
        or not url.endswith(".zip")
        or f"/{target}/sha256/{digest}/" not in url
        or f"-{version}-{target}-" not in url.rsplit("/", 1)[-1]
    ):
        raise _FeedError(f"{platform}: URL {url!r} is not the {version} {target} zip for its sha256")
    return url, digest, size


def _resolve(agent_data: dict) -> LatestRelease | None:
    manifest = _fetch_json(MANIFEST_URL)
    if manifest.get("schema") != SCHEMA or manifest.get("layout") != LAYOUT:
        raise _FeedError(f"{MANIFEST_URL} is not schema {SCHEMA}, layout {LAYOUT}")
    version = manifest.get("version")
    if not isinstance(version, str) or not _VERSION.fullmatch(version):
        raise _FeedError(f"unexpected version {version!r}")
    assets = manifest.get("assets")
    if not isinstance(assets, dict):
        raise _FeedError(f"{MANIFEST_URL} has no assets")

    platforms = agent_data.get("distribution", {}).get("binary", {})
    if not platforms:
        raise _FeedError("agent.json has no binary platforms")
    resolved = {platform: _asset(assets, platform, version) for platform in platforms}

    if version == agent_data.get("version"):
        # Same version with different bytes means a rebuild; never repin it silently.
        if any(
            target.get("archive") != resolved[platform][0] or target.get("sha256") != resolved[platform][1]
            for platform, target in platforms.items()
        ):
            raise _FeedError(f"manifest serves a rebuild of {version}; update by hand")
        return None

    # Follow the manifest, including a rollback: it is what the installer and updater serve.
    for platform, (url, _, size) in resolved.items():
        content_type, length = _head(url)
        if content_type != "application/zip" or length != size:
            raise _FeedError(
                f"{platform}: got {content_type}, {length} bytes; expected application/zip, {size} bytes"
            )

    return LatestRelease(
        version=version,
        distribution_type="binary",
        source_url=MANIFEST_URL,
        repository="",
        resolved_assets={
            platform: ResolvedAsset(archive_url=url, sha256=digest)
            for platform, (url, digest, _) in resolved.items()
        },
    )


def get_stable_release(agent_data: dict) -> tuple[LatestRelease | None, UpdateError | None]:
    try:
        return _resolve(agent_data), None
    except _FeedError as e:
        return None, UpdateError(agent_data.get("id", AGENT_ID), f"Rovo CLI manifest: {e}")

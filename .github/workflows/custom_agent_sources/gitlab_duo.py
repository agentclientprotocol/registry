"""GitLab Duo CLI's stable channel: the `duo-cli` generic package in the gitlab-lsp project.

Each release is a package version holding one raw binary per platform, plus `.map` files and
`-modern` variants that the registry does not ship. Versions are scanned from the highest down
to the pinned one, and the first complete one wins. The highest version is skipped while it is
incomplete, on the assumption that it is still uploading. Any other incomplete version the scan
reaches is a feed error, and so is a pinned version that lacks a binary or whose digests differ
from agent.json. Versions below the pin are never returned, so the updater never downgrades.
"""

import json
import re
import urllib.error

import strict_http
from common import LatestRelease, ResolvedAsset, UpdateError
from registry_utils import version_tuple

AGENT_ID = "gitlab-duo"
API_BASE = "https://gitlab.com/api/v4/projects/46519181/packages"
PACKAGES_URL = (
    f"{API_BASE}?package_type=generic&package_name=duo-cli"
    "&per_page=100&order_by=created_at&sort=desc"
)
DOWNLOAD_PREFIX = f"{API_BASE}/generic/duo-cli"

# Registry platform -> package file name.
PLATFORMS = {
    "darwin-aarch64": "duo-darwin-arm64",
    "darwin-x86_64": "duo-darwin-x64-baseline",
    "linux-aarch64": "duo-linux-arm64",
    "linux-x86_64": "duo-linux-x64",
    "windows-aarch64": "duo-windows-arm64.exe",
    "windows-x86_64": "duo-windows-x64-baseline.exe",
}

_STABLE = re.compile(r"\d+\.\d+\.\d+")
_SHA256 = re.compile(r"[0-9a-f]{64}")


class _FeedError(Exception):
    """Why no release can be reported; becomes the UpdateError in the run summary."""


def files_url(package_id: int) -> str:
    return f"{API_BASE}/{package_id}/package_files?per_page=100&order_by=id&sort=asc"


def _fetch_list(url: str) -> list[dict]:
    try:
        with strict_http.open_url(url) as response:
            body = response.read()
    except urllib.error.HTTPError as e:
        raise _FeedError(f"HTTP {e.code} for {url}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise _FeedError(f"{url}: {e}") from e
    try:
        data = json.loads(body)
    except ValueError as e:
        raise _FeedError(f"{url}: not JSON") from e
    if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
        raise _FeedError(f"{url}: expected a JSON array of objects")
    return data


def _assets(
    version: str, files: list[dict], platforms
) -> tuple[dict[str, ResolvedAsset], list[str]]:
    """Returns the version's assets and the names of binaries without a valid digest."""
    # Files come oldest first, so a re-uploaded file name keeps its newest (served) digest.
    digests = {f.get("file_name"): f.get("file_sha256") for f in files}
    assets: dict[str, ResolvedAsset] = {}
    missing: list[str] = []
    for platform in platforms:
        file_name = PLATFORMS[platform]
        digest = digests.get(file_name)
        if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
            missing.append(file_name)
            continue
        assets[platform] = ResolvedAsset(
            archive_url=f"{DOWNLOAD_PREFIX}/{version}/{file_name}", sha256=digest
        )
    return assets, missing


def _resolve(agent_data: dict) -> LatestRelease:
    platforms = agent_data.get("distribution", {}).get("binary", {})
    if not platforms:
        raise _FeedError("agent.json has no binary platforms")
    for platform in platforms:
        if platform not in PLATFORMS:
            raise _FeedError(f"no GitLab Duo CLI build is known for {platform}")

    stable = []
    for package in _fetch_list(PACKAGES_URL):
        version, package_id = package.get("version"), package.get("id")
        if not isinstance(version, str) or not _STABLE.fullmatch(version):
            continue
        if not isinstance(package_id, int) or isinstance(package_id, bool):
            raise _FeedError(f"package {version} has no integer id")
        if package.get("status") == "default":
            stable.append((version, package_id))

    current = agent_data.get("version", "")
    floor = version_tuple(current)
    candidates = sorted(
        (p for p in stable if version_tuple(p[0]) >= floor),
        key=lambda p: version_tuple(p[0]),
        reverse=True,
    )
    for index, (version, package_id) in enumerate(candidates):
        url = files_url(package_id)
        assets, missing = _assets(version, _fetch_list(url), platforms)
        if version == current:
            if missing:
                raise _FeedError(
                    f"current version {version} lacks {', '.join(missing)}; update by hand"
                )
            # A re-uploaded file of the current version leaves agent.json pinned to a stale digest.
            changed = [
                PLATFORMS[p] for p, a in assets.items() if a.sha256 != platforms[p].get("sha256")
            ]
            if changed:
                raise _FeedError(
                    f"current version {version} has new digests for {', '.join(changed)}; "
                    "update by hand"
                )
        elif missing:
            # Only the highest version can still be uploading.
            if index == 0:
                continue
            raise _FeedError(f"version {version} lacks {', '.join(missing)}")
        return LatestRelease(
            version=version,
            distribution_type="binary",
            source_url=url,
            repository=agent_data.get("repository", ""),
            resolved_assets=assets,
        )
    raise _FeedError(f"no complete stable duo-cli package at or above {current}")


def get_stable_release(agent_data: dict) -> tuple[LatestRelease | None, UpdateError | None]:
    try:
        return _resolve(agent_data), None
    except _FeedError as e:
        return None, UpdateError(agent_data.get("id", AGENT_ID), f"duo-cli packages: {e}")

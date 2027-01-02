"""Saetta AI Code's stable channel: two small files next to the archives on saettaai.com.

`VERSION` holds the current version, and `SHA256SUMS` holds one `digest  file name` line per
file. Archives carry their version in the name, and older ones stay online. The two files can
disagree for a moment while a release goes up, so a missing digest is a feed error.
"""

import re
import urllib.error

import strict_http
from common import LatestRelease, ResolvedAsset, UpdateError

AGENT_ID = "saetta-ai-code"
BASE = "https://saettaai.com/code"
VERSION_URL = f"{BASE}/VERSION"
SUMS_URL = f"{BASE}/SHA256SUMS"

# Registry platform -> end of the archive's file name.
PLATFORMS = {
    "darwin-aarch64": "darwin_arm64.tar.gz",
    "linux-aarch64": "linux_arm64.tar.gz",
    "linux-x86_64": "linux_amd64.tar.gz",
    "windows-x86_64": "windows_amd64.zip",
}

_STABLE = re.compile(r"\d+\.\d+\.\d+")
_SUM_LINE = re.compile(r"([0-9a-f]{64})  (\S+)")


class _FeedError(Exception):
    """Why no release can be reported; becomes the UpdateError in the run summary."""


def _fetch_text(url: str) -> str:
    try:
        with strict_http.open_url(url) as response:
            return response.read(65536).decode("ascii")
    except urllib.error.HTTPError as e:
        raise _FeedError(f"HTTP {e.code} for {url}") from e
    except (urllib.error.URLError, TimeoutError, OSError, UnicodeDecodeError) as e:
        raise _FeedError(f"{url}: {e}") from e


def _resolve(agent_data: dict) -> LatestRelease:
    platforms = agent_data.get("distribution", {}).get("binary", {})
    if not platforms:
        raise _FeedError("agent.json has no binary platforms")
    version = _fetch_text(VERSION_URL).strip()
    if not _STABLE.fullmatch(version):
        raise _FeedError(f"{VERSION_URL}: not a version")
    lines = _fetch_text(SUMS_URL).splitlines()
    digests = {m[2]: m[1] for m in map(_SUM_LINE.fullmatch, lines) if m}
    assets: dict[str, ResolvedAsset] = {}
    for platform in platforms:
        if platform not in PLATFORMS:
            raise _FeedError(f"no Saetta AI Code build is known for {platform}")
        file_name = f"saetta_{version}_{PLATFORMS[platform]}"
        if file_name not in digests:
            raise _FeedError(f"{SUMS_URL} lacks {file_name}")
        assets[platform] = ResolvedAsset(
            archive_url=f"{BASE}/{file_name}", sha256=digests[file_name]
        )
    return LatestRelease(
        version=version,
        distribution_type="binary",
        source_url=VERSION_URL,
        repository=agent_data.get("repository", ""),
        resolved_assets=assets,
    )


def get_stable_release(agent_data: dict) -> tuple[LatestRelease | None, UpdateError | None]:
    try:
        return _resolve(agent_data), None
    except _FeedError as e:
        return None, UpdateError(agent_data.get("id", AGENT_ID), str(e))

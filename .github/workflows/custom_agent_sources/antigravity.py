"""Google Antigravity's stable channel.

Each promoted release is announced by one write-once link file on
dl.google.com: `next/<from>/acp_next.json` names the version promoted after
`<from>` and its per-platform artifacts. Starting from the registry's current
version, follow links until a 404. A version with a `yanked/<v>/acp_yanked.json`
marker is skipped; the newest version reached that isn't yanked wins.

Legacy Python server links reference `.zip` archives on `dl.google.com` and
keep the manifest's existing `cmd`/`args`:

    {"version": "1.5.2",
     "platforms": {"darwin-aarch64": {"archive": "https://dl.google.com/...",
                                      "sha256": "...", "size": 111456962}, ...}}

AGY CLI links reference signed release artifacts on `storage.googleapis.com`
(`.tar.gz` on macOS/Linux, raw `.exe` on Windows) and carry allowlisted `cmd`
and `args` overrides:

    {"version": "1.5.25",
     "platforms": {"darwin-aarch64": {"archive": "https://storage.googleapis.com/...",
                                      "sha256": "...", "size": 86567445,
                                      "cmd": "./antigravity",
                                      "args": ["acp", "--process-per-session"]}, ...}}

Link files never change once published, so a cached copy is always correct, and
dl.google.com sends 404s without caching headers, so a new link is seen on the
next run.
"""

import json
import os
import re
import urllib.error
import urllib.parse
from typing import NamedTuple

import strict_http
from common import LatestRelease, ResolvedAsset, UpdateError
from registry_utils import version_tuple

AGENT_ID = "antigravity-acp"
FEED_BASE = "https://dl.google.com/agy-extensions/releases/acp/feed/v1"
LEGACY_ARCHIVE_PREFIXES = tuple(
    f"https://dl.google.com/agy-extensions/releases/{os_dir}/"
    for os_dir in ("macos", "linux", "windows")
)
CLI_ARCHIVE_PREFIX = "https://storage.googleapis.com/antigravity-public/antigravity-cli/"
ARCHIVE_PREFIXES = (*LEGACY_ARCHIVE_PREFIXES, CLI_ARCHIVE_PREFIX)
PLATFORMS = frozenset(
    {
        "darwin-aarch64",
        "darwin-x86_64",
        "linux-x86_64",
        "linux-aarch64",
        "windows-x86_64",
        "windows-aarch64",
    }
)
MAX_HOPS = 50
_SHA256 = re.compile(r"[0-9a-f]{64}")

_ZIP_CONTENT_TYPES = frozenset({"application/zip"})
_TAR_GZ_CONTENT_TYPES = frozenset(
    {"application/x-tar", "application/gzip", "application/x-gzip", "application/octet-stream"}
)
_EXE_CONTENT_TYPES = frozenset(
    {
        "application/x-msdos-program",
        "application/vnd.microsoft.portable-executable",
        "application/octet-stream",
    }
)

_LEGACY_CMDS: dict[str, str] = {
    "darwin-aarch64": "./agy_acp_server.par",
    "darwin-x86_64": "./agy_acp_server.par",
    "linux-aarch64": "./agy_acp_server.par",
    "linux-x86_64": "./agy_acp_server.par",
    "windows-aarch64": "./agy_acp_server.exe",
    "windows-x86_64": "./agy_acp_server.exe",
}
_LEGACY_ALLOWED_ARGS = frozenset({(), ("--uid=",)})

# Registry platform -> (GCS subdir, filename, expected cmd, allowed Content-Types).
# Windows raw .exe `cmd` must match the exact URL filename so clients that save
# raw binaries under their download filename (such as Zed) find the executable.
_CLI_PLATFORM_SPECS: dict[str, tuple[str, str, str, frozenset[str]]] = {
    "darwin-aarch64": (
        "darwin-arm",
        "cli_mac_arm64.tar.gz",
        "./antigravity",
        _TAR_GZ_CONTENT_TYPES,
    ),
    "darwin-x86_64": ("darwin-x64", "cli_mac_x64.tar.gz", "./antigravity", _TAR_GZ_CONTENT_TYPES),
    "linux-aarch64": (
        "linux-arm",
        "cli_linux_arm64.tar.gz",
        "./antigravity",
        _TAR_GZ_CONTENT_TYPES,
    ),
    "linux-x86_64": ("linux-x64", "cli_linux_x64.tar.gz", "./antigravity", _TAR_GZ_CONTENT_TYPES),
    "windows-aarch64": (
        "windows-arm",
        "cli_windows_arm64.exe",
        "./cli_windows_arm64.exe",
        _EXE_CONTENT_TYPES,
    ),
    "windows-x86_64": (
        "windows-x64",
        "cli_windows_x64.exe",
        "./cli_windows_x64.exe",
        _EXE_CONTENT_TYPES,
    ),
}
_CLI_ALLOWED_ARGS = frozenset({("acp", "--process-per-session")})


class _FeedError(Exception):
    """dl.google.com or storage.googleapis.com is unreachable, or the feed is wrong."""


class _Hop(NamedTuple):
    version: str
    assets: dict[str, ResolvedAsset]
    sizes: dict[str, int]
    content_types: dict[str, frozenset[str]]
    link_url: str
    yanked: bool


_request_count = 0


def _open(url: str, method: str):
    """Sends a cache-busting request; returns None on 404."""
    global _request_count
    _request_count += 1
    busted = f"{url}?r={os.environ.get('GITHUB_RUN_ID', 'local')}-{_request_count}"
    try:
        return strict_http.open_url(
            busted, method, {"Cache-Control": "no-cache", "Pragma": "no-cache"}
        )
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise _FeedError(f"HTTP {e.code} for {url}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise _FeedError(f"{url}: {e}") from e


def _get(url: str) -> tuple[int, bytes]:
    """Returns (200, body) or (404, b"")."""
    response = _open(url, "GET")
    if response is None:
        return 404, b""
    with response:
        return response.status, response.read()


def _head(url: str) -> tuple[int, str, int]:
    """Returns (status, content type, content length); status 404 if missing."""
    response = _open(url, "HEAD")
    if response is None:
        return 404, "", -1
    with response:
        length = response.headers.get("Content-Length", "")
        return (
            response.status,
            response.headers.get_content_type(),
            int(length) if length.isdigit() else -1,
        )


def _is_clean_url(url: str) -> bool:
    """Rejects query strings, fragments, and dot-segment path traversal."""
    parsed = urllib.parse.urlsplit(url)
    parts = parsed.path.split("/")
    return (
        parsed.scheme == "https"
        and not parsed.query
        and not parsed.fragment
        and ".." not in parts
        and "." not in parts
    )


def _parse_args(raw: object, where: str, allowed: frozenset[tuple[str, ...]]) -> tuple[str, ...]:
    if not isinstance(raw, list) or not all(isinstance(arg, str) for arg in raw):
        raise _FeedError(f"{where} args must be a list of strings")
    parsed = tuple(raw)
    if parsed not in allowed:
        raise _FeedError(f"{where} args {raw!r} outside allowlist")
    return parsed


def _parse_platform_entry(
    from_version: str, version: str, platform: str, entry: dict
) -> tuple[ResolvedAsset, int, frozenset[str], str, str | None]:
    """Validates one platform entry and returns (asset, size, content_types, kind, build_id)."""
    where = f"next/{from_version}: {platform}"
    archive, sha256, size = entry.get("archive"), entry.get("sha256"), entry.get("size")
    if not isinstance(archive, str) or not _is_clean_url(archive):
        raise _FeedError(f"{where} archive outside allowlist")
    if not isinstance(sha256, str) or not _SHA256.fullmatch(sha256):
        raise _FeedError(f"{where} sha256 is not 64 hex chars")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        raise _FeedError(f"{where} size must be a positive int")

    if archive.startswith(CLI_ARCHIVE_PREFIX):
        subdir, filename, expected_cmd, content_types = _CLI_PLATFORM_SPECS[platform]
        match = re.fullmatch(
            rf"{re.escape(CLI_ARCHIVE_PREFIX)}{re.escape(version)}-([0-9]+)/"
            rf"{re.escape(subdir)}/{re.escape(filename)}",
            archive,
        )
        if not match:
            raise _FeedError(f"{where} archive outside allowlist")
        cmd = entry.get("cmd")
        if cmd != expected_cmd:
            raise _FeedError(f"{where} cmd {cmd!r} outside allowlist (expected {expected_cmd!r})")
        if "args" not in entry:
            raise _FeedError(f"{where} missing required args for CLI release")
        args = _parse_args(entry["args"], where, _CLI_ALLOWED_ARGS)
        return (
            ResolvedAsset(archive_url=archive, sha256=sha256, cmd=cmd, args=args),
            size,
            content_types,
            "cli",
            match.group(1),
        )

    if archive.startswith(LEGACY_ARCHIVE_PREFIXES) and archive.endswith(".zip"):
        raw_cmd = entry.get("cmd")
        cmd: str | None = None
        if raw_cmd is not None:
            expected_cmd = _LEGACY_CMDS[platform]
            if raw_cmd != expected_cmd:
                raise _FeedError(
                    f"{where} cmd {raw_cmd!r} outside allowlist (expected {expected_cmd!r})"
                )
            cmd = raw_cmd
        raw_args = entry.get("args")
        args = _parse_args(raw_args, where, _LEGACY_ALLOWED_ARGS) if raw_args is not None else None
        return (
            ResolvedAsset(archive_url=archive, sha256=sha256, cmd=cmd, args=args),
            size,
            _ZIP_CONTENT_TYPES,
            "legacy",
            None,
        )

    raise _FeedError(f"{where} archive outside allowlist")


def _parse_link(from_version: str, body: bytes, link_url: str) -> _Hop:
    try:
        data = json.loads(body)
        version = data["version"]
        platforms = data["platforms"]
        if version_tuple(version) <= version_tuple(from_version):
            raise _FeedError(f"next/{from_version} names {version}, which is not newer")
    except (ValueError, KeyError, TypeError) as e:
        raise _FeedError(f"next/{from_version}: malformed link: {e}") from e
    if not isinstance(platforms, dict) or set(platforms) != PLATFORMS:
        raise _FeedError(f"next/{from_version}: expected platforms {sorted(PLATFORMS)}")
    assets: dict[str, ResolvedAsset] = {}
    sizes: dict[str, int] = {}
    content_types: dict[str, frozenset[str]] = {}
    kinds: set[str] = set()
    build_ids: set[str] = set()
    for platform, entry in platforms.items():
        asset, size, expected_types, kind, build_id = _parse_platform_entry(
            from_version, version, platform, entry if isinstance(entry, dict) else {}
        )
        assets[platform] = asset
        sizes[platform] = size
        content_types[platform] = expected_types
        kinds.add(kind)
        if build_id is not None:
            build_ids.add(build_id)
    if len(kinds) != 1:
        raise _FeedError(f"next/{from_version}: mixed archive sources across platforms")
    if len(build_ids) > 1:
        raise _FeedError(f"next/{from_version}: mixed CLI build IDs across platforms")
    return _Hop(version, assets, sizes, content_types, link_url, yanked=False)


def _walk(start: str) -> list[_Hop]:
    """Follows links from `start` until a 404, noting yank markers."""
    hops: list[_Hop] = []
    version = start
    for _ in range(MAX_HOPS):
        link_url = f"{FEED_BASE}/next/{version}/acp_next.json"
        status, body = _get(link_url)
        if status == 404:
            return hops
        hop = _parse_link(version, body, link_url)
        yank_status, _ = _get(f"{FEED_BASE}/yanked/{hop.version}/acp_yanked.json")
        hops.append(hop._replace(yanked=yank_status == 200))
        version = hop.version
    raise _FeedError(f"chain longer than {MAX_HOPS} links from {start}")


def _check_archives(hop: _Hop) -> None:
    """Confirms each artifact matches its expected MIME type and advertised size."""
    for platform, asset in sorted(hop.assets.items()):
        status, content_type, length = _head(asset.archive_url)
        if status != 200:
            raise _FeedError(f"{hop.version} {platform}: HTTP {status} for {asset.archive_url}")
        expected_types = hop.content_types[platform]
        if content_type not in expected_types or length != hop.sizes[platform]:
            allowed = ", ".join(sorted(expected_types))
            raise _FeedError(
                f"{hop.version} {platform}: got {content_type}, {length} bytes; "
                f"expected one of [{allowed}], {hop.sizes[platform]} bytes"
            )


def get_stable_release(agent_data: dict) -> tuple[LatestRelease | None, UpdateError | None]:
    """Returns the newest promoted, non-yanked release after the registry's version."""
    try:
        hops = _walk(agent_data.get("version", ""))
        candidates = [hop for hop in hops if not hop.yanked]
        if not candidates:
            return None, None
        newest = candidates[-1]
        _check_archives(newest)
    except _FeedError as e:
        return None, UpdateError(AGENT_ID, f"feed: {e}")

    return LatestRelease(
        version=newest.version,
        distribution_type="binary",
        source_url=newest.link_url,
        repository="",
        resolved_assets=newest.assets,
    ), None

"""GitHub API helpers, plus the shared HTTP fetch primitive (`make_request`)
also used for npm/PyPI lookups. Kept out of update_versions.py so other
modules can import it without an import cycle.
"""

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from registry_utils import is_prerelease, normalize_release_version


def get_github_token() -> str | None:
    """Get GitHub token from environment."""
    return os.environ.get("GITHUB_TOKEN")


def _is_rate_limit_error(error: urllib.error.HTTPError) -> bool:
    if error.headers is None:
        return False
    lowered = {k.lower(): v for k, v in error.headers.items()}
    return lowered.get("x-ratelimit-remaining") == "0" or bool(lowered.get("retry-after"))


def _open_json_or_text(url: str, req_headers: dict[str, str]) -> dict | list | str | None:
    try:
        req = urllib.request.Request(url, headers=req_headers)
        with urllib.request.urlopen(req, timeout=30) as response:
            content = response.read().decode("utf-8")
            try:
                return json.loads(content)
            except json.JSONDecodeError:
                return content
    except urllib.error.HTTPError as e:
        if e.code == 404 or e.code >= 500:
            return None
        raise
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


def make_request(url: str, headers: dict | None = None) -> dict | list | str | None:
    """Make HTTP request and return JSON response."""
    base_headers = {"User-Agent": "ACP-Registry-Version-Checker/1.0"}
    if headers:
        base_headers.update(headers)

    req_headers = dict(base_headers)
    token = get_github_token()
    has_caller_auth = any(k.lower() == "authorization" for k in base_headers)
    used_github_token = bool(
        token and urllib.parse.urlparse(url).hostname == "api.github.com" and not has_caller_auth
    )
    if used_github_token:
        req_headers["Authorization"] = f"token {token}"

    try:
        return _open_json_or_text(url, req_headers)
    except urllib.error.HTTPError as e:
        # Enterprise org IP allow lists reject Actions tokens on public repos with 403.
        if e.code == 403 and used_github_token and not _is_rate_limit_error(e):
            return _open_json_or_text(url, base_headers)
        raise


def is_github_repo(repo_url: str) -> bool:
    return "github.com" in repo_url


def _github_owner_repo(repo_url: str) -> tuple[str, str] | None:
    """Extract (owner, repo) from a GitHub repository URL, stripping any `.git`."""
    match = re.search(r"github\.com/([^/]+)/([^/]+)", repo_url)
    if not match:
        return None
    owner, repo = match.groups()
    if repo.endswith(".git"):
        repo = repo[:-4]
    return owner, repo


def _parse_release_digests(data: dict) -> dict[str, str]:
    """Extract {asset_name: hex_sha256} from a GitHub release payload."""
    digests: dict[str, str] = {}
    for a in data.get("assets", []):
        if not isinstance(a, dict):
            continue
        name = a.get("name")
        digest = a.get("digest", "")
        if name and isinstance(digest, str) and digest.startswith("sha256:"):
            digests[name] = digest.removeprefix("sha256:")
    return digests


def get_github_latest_version(repo_url: str) -> str | None:
    parsed = _github_owner_repo(repo_url)
    if not parsed:
        return None
    owner, repo = parsed
    data = make_request(f"https://api.github.com/repos/{owner}/{repo}/releases/latest")
    if isinstance(data, dict):
        tag = data.get("tag_name", "")
        return normalize_release_version(tag.lstrip("v") if tag else None)
    return None


def get_github_release_digests(repo_url: str, version: str) -> dict[str, str]:
    """Return {asset_filename: hex_sha256} for the release tagged `version`."""
    parsed = _github_owner_repo(repo_url)
    if not parsed:
        return {}
    owner, repo = parsed
    # Try `v{version}` (common tag convention) then bare `{version}`.
    for tag in (f"v{version}", version):
        data = make_request(f"https://api.github.com/repos/{owner}/{repo}/releases/tags/{tag}")
        if isinstance(data, dict):
            return _parse_release_digests(data)
    return {}


def get_github_release_versions(repo_url: str) -> set[str] | None:
    """Get stable GitHub release versions published for a repository."""
    parsed = _github_owner_repo(repo_url)
    if not parsed:
        return None
    owner, repo = parsed

    api_url = f"https://api.github.com/repos/{owner}/{repo}/releases?per_page=100"
    data = make_request(api_url)
    if isinstance(data, list):
        versions = set()
        for release in data:
            if not isinstance(release, dict):
                continue
            if release.get("draft") or release.get("prerelease"):
                continue
            tag = release.get("tag_name", "")
            version = normalize_release_version(tag.lstrip("v") if tag else None)
            if version and not is_prerelease(version):
                versions.add(version)
        if versions:
            return versions
        # Empty list confirms the repo publishes no releases (distinct from fetch failure None).
        if not data:
            return set()

    latest = get_github_latest_version(repo_url)
    if latest:
        return {latest}

    return None

"""Pair Kimi Code's stable npm package with its scoped CLI release in the desktop monorepo."""

import re
from urllib.parse import quote

from common import LatestRelease, ResolvedAsset, UpdateError
from github_api import make_request

PACKAGE = "@moonshot-ai/kimi-code"
NPM_LATEST = f"https://registry.npmjs.org/{PACKAGE}/latest"
RELEASES = "https://api.github.com/repos/MoonshotAI/kimi-code/releases/tags"


def get_stable_release(agent_data: dict) -> tuple[LatestRelease | None, UpdateError | None]:
    agent_id = agent_data["id"]
    package = make_request(NPM_LATEST)
    version = package.get("version") if isinstance(package, dict) else None
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        return None, UpdateError(agent_id, "Could not resolve the stable Kimi Code npm version")

    tag = f"{PACKAGE}@{version}"
    release = make_request(f"{RELEASES}/{quote(tag, safe='')}")
    if (
        not isinstance(release, dict)
        or release.get("tag_name") != tag
        or release.get("draft")
        or release.get("prerelease")
    ):
        return None, UpdateError(agent_id, f"No published stable CLI release for {tag}")

    assets = {asset["name"]: asset for asset in release["assets"]}
    resolved = {}
    for platform, target in agent_data["distribution"]["binary"].items():
        # Kimi keeps the archive filename stable and puts the version in the release tag.
        filename = target["archive"].rsplit("/", 1)[-1]
        asset = assets.get(filename, {})
        url = asset.get("browser_download_url")
        digest = asset.get("digest") or ""
        if not url or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            return None, UpdateError(
                agent_id, f"Missing archive or SHA-256 for {filename} in {tag}"
            )
        resolved[platform] = ResolvedAsset(url, digest.removeprefix("sha256:"))

    return LatestRelease(
        version, "binary+npx", NPM_LATEST, agent_data["repository"], resolved
    ), None

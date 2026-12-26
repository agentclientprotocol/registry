#!/usr/bin/env python3
"""Copy verified agent manifests onto the current main checkout.

Verification takes minutes, so main can move before the updates are committed.
A manifest that also changed on main is skipped, since copying it would undo that
change; the next scheduled check picks the agent up again. The rest still apply.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


class ArtifactError(Exception):
    """The update artifact is malformed or cannot be compared with main."""


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if result.returncode != 0:
        raise ArtifactError(f"git {args[0]} failed: {result.stderr.strip()}")
    return result.stdout


def paths_changed_since(repo: Path, base_sha: str) -> set[str]:
    """Return the paths that differ between base_sha and HEAD."""
    if git(repo, "rev-parse", "HEAD").strip() == base_sha:
        return set()
    # The checkout is shallow, so the base commit is usually not there yet
    git(repo, "fetch", "--no-tags", "--depth=1", "origin", base_sha)
    return set(git(repo, "diff", "--name-only", "--no-renames", base_sha, "HEAD").splitlines())


def apply_artifact(repo: Path, artifact_dir: Path) -> tuple[list[str], list[str]]:
    """Copy the staged manifests into repo and return (applied, skipped) paths."""
    base_sha = (artifact_dir / "base-sha.txt").read_text().strip()
    if not re.fullmatch(r"[0-9a-f]{40}", base_sha):
        raise ArtifactError(f"Invalid artifact base SHA: {base_sha!r}")

    files = json.loads((artifact_dir / "files.json").read_text())
    for rel_path in files:
        if not re.fullmatch(r"[a-z][a-z0-9-]*/agent\.json", rel_path):
            raise ArtifactError(f"Unexpected artifact path: {rel_path}")
        if not (artifact_dir / rel_path).is_file():
            raise ArtifactError(f"Missing artifact file: {artifact_dir / rel_path}")

    changed = paths_changed_since(repo, base_sha)
    applied = [path for path in files if path not in changed]
    for rel_path in applied:
        shutil.copy2(artifact_dir / rel_path, repo / rel_path)
    return applied, [path for path in files if path in changed]


def main() -> int:
    try:
        applied, skipped = apply_artifact(Path.cwd(), Path(os.environ["UPDATE_ARTIFACT_DIR"]))
    except ArtifactError as error:
        print(error, file=sys.stderr)
        return 1

    for rel_path in skipped:
        print(
            f"::warning title=Agent update skipped::{rel_path} changed on main while its "
            "update was being verified; the next check will retry it."
        )

    applied_agents = {path.split("/", 1)[0] for path in applied}
    updates = json.loads(os.environ["UPDATES_JSON"]).get("updates", [])
    applied_updates = [update for update in updates if update["agent_id"] in applied_agents]
    updates_json = json.dumps({"updates": applied_updates}, separators=(",", ":"))

    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print(f"files={' '.join(applied)}", file=output)
        print(f"updates_json={updates_json}", file=output)
    return 0


if __name__ == "__main__":
    sys.exit(main())

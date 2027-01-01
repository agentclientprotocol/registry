"""Tests for apply_update_artifact.py."""

import json
import subprocess

import pytest

from apply_update_artifact import ArtifactError, apply_artifact, main


def git(cwd, *args):
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def write_version(root, agent_id, version):
    path = root / agent_id / "agent.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"id": agent_id, "version": version}))


def read_version(root, agent_id):
    return json.loads((root / agent_id / "agent.json").read_text())["version"]


@pytest.fixture
def staged(tmp_path):
    """An origin with two agents, and an artifact that updates both to 2.0.0."""
    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")
    git(origin, "config", "uploadpack.allowAnySHA1InWant", "true")
    artifact = tmp_path / "artifact"
    for agent_id in ("alpha", "beta"):
        write_version(origin, agent_id, "1.0.0")
        write_version(artifact, agent_id, "2.0.0")
    git(origin, "add", ".")
    git(origin, "commit", "-qm", "base")
    (artifact / "base-sha.txt").write_text(git(origin, "rev-parse", "HEAD") + "\n")
    (artifact / "files.json").write_text(json.dumps(["alpha/agent.json", "beta/agent.json"]))
    return origin, artifact


def land_on_main(origin, agent_id, version):
    write_version(origin, agent_id, version)
    git(origin, "add", ".")
    git(origin, "commit", "-qm", f"Update {agent_id}")


def checkout(origin, tmp_path):
    """Clone main the way actions/checkout does, without history."""
    repo = tmp_path / "checkout"
    git(tmp_path, "clone", "-q", "--depth=1", origin.as_uri(), str(repo))
    return repo


def test_applies_everything_when_main_has_not_moved(staged, tmp_path):
    origin, artifact = staged
    repo = checkout(origin, tmp_path)

    assert apply_artifact(repo, artifact) == (["alpha/agent.json", "beta/agent.json"], [])
    assert read_version(repo, "alpha") == "2.0.0"


def test_applies_everything_when_main_moved_elsewhere(staged, tmp_path):
    origin, artifact = staged
    land_on_main(origin, "gamma", "1.0.0")
    repo = checkout(origin, tmp_path)

    assert apply_artifact(repo, artifact) == (["alpha/agent.json", "beta/agent.json"], [])


def test_keeps_a_manifest_that_changed_on_main(staged, tmp_path):
    origin, artifact = staged
    land_on_main(origin, "alpha", "3.0.0")
    repo = checkout(origin, tmp_path)

    assert apply_artifact(repo, artifact) == (["beta/agent.json"], ["alpha/agent.json"])
    assert read_version(repo, "alpha") == "3.0.0"
    assert read_version(repo, "beta") == "2.0.0"


def test_does_not_restore_an_agent_removed_from_main(staged, tmp_path):
    origin, artifact = staged
    git(origin, "rm", "-q", "alpha/agent.json")
    git(origin, "commit", "-qm", "Remove alpha")
    repo = checkout(origin, tmp_path)

    assert apply_artifact(repo, artifact) == (["beta/agent.json"], ["alpha/agent.json"])
    assert not (repo / "alpha").exists()


def test_outputs_only_the_applied_updates(staged, tmp_path, monkeypatch, capsys):
    origin, artifact = staged
    land_on_main(origin, "alpha", "3.0.0")
    output = tmp_path / "output"
    updates = [{"agent_id": agent_id, "latest_version": "2.0.0"} for agent_id in ("alpha", "beta")]
    monkeypatch.chdir(checkout(origin, tmp_path))
    monkeypatch.setenv("UPDATE_ARTIFACT_DIR", str(artifact))
    monkeypatch.setenv("UPDATES_JSON", json.dumps({"updates": updates}))
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))

    assert main() == 0

    outputs = dict(line.split("=", 1) for line in output.read_text().splitlines())
    assert outputs["files"] == "beta/agent.json"
    assert json.loads(outputs["updates_json"]) == {"updates": [updates[1]]}
    assert "::warning title=Agent update skipped::alpha/agent.json" in capsys.readouterr().out


@pytest.mark.parametrize("path", ["../agent.json", "alpha/icon.svg", ".github/agent.json"])
def test_rejects_unexpected_paths(staged, tmp_path, path):
    origin, artifact = staged
    (artifact / "files.json").write_text(json.dumps(["beta/agent.json", path]))
    repo = checkout(origin, tmp_path)

    with pytest.raises(ArtifactError, match="Unexpected artifact path"):
        apply_artifact(repo, artifact)
    assert read_version(repo, "beta") == "1.0.0"

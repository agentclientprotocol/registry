import json
from unittest.mock import patch

import pytest

from update_versions import apply_update, check_agent_version


@pytest.mark.parametrize("publish_windows", [False, True])
def test_kimi_code_advances_both_distributions_only_with_complete_cli_assets(
    tmp_path, publish_windows
):
    agent = {
        "id": "kimi-code",
        "version": "2.8.0",
        "repository": "https://github.com/MoonshotAI/kimi-code",
        "distribution": {
            "npx": {"package": "@moonshot-ai/kimi-code@2.8.0", "args": ["acp"]},
            "binary": {
                "darwin-aarch64": {
                    "archive": "https://example.com/old/mac.tar.gz",
                    "cmd": "./kimi",
                },
                "windows-x86_64": {"archive": "https://example.com/old/win.zip", "cmd": "kimi.exe"},
            },
        },
    }
    path = tmp_path / "agent.json"
    path.write_text(json.dumps(agent))
    tag = "@moonshot-ai/kimi-code@2.8.1"
    release = {
        "tag_name": tag,
        "assets": [
            {
                "name": name,
                "browser_download_url": f"https://example.com/new/{name}",
                "digest": "sha256:" + "a" * 64,
            }
            for name in (["mac.tar.gz", "win.zip"] if publish_windows else ["mac.tar.gz"])
        ],
    }
    with patch(
        "custom_agent_sources.kimi_code.make_request", side_effect=[{"version": "2.8.1"}, release]
    ) as fetch:
        update, error = check_agent_version(path, agent)
    assert fetch.call_args.args[0].endswith("/releases/tags/%40moonshot-ai%2Fkimi-code%402.8.1")
    if not publish_windows:
        assert update is None
        assert "win.zip" in error.error
        return

    assert error is None
    assert apply_update(update)
    saved = json.loads(path.read_text())
    assert saved["version"] == "2.8.1"
    assert saved["distribution"]["npx"]["package"] == tag
    for target in saved["distribution"]["binary"].values():
        assert target["archive"].startswith("https://example.com/new/")
        assert target["sha256"] == "a" * 64

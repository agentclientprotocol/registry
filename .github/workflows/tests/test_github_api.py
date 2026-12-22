"""Tests for github_api.py."""

import io
import json
import urllib.error
from unittest.mock import MagicMock, patch

import pytest

from github_api import get_github_release_versions, make_request


class TestMakeRequestServerErrors:
    """Test that make_request handles server errors (5xx) gracefully."""

    @patch("github_api.urllib.request.urlopen")
    def test_502_returns_none(self, mock_urlopen):
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://api.github.com/repos/owner/repo/releases/latest",
            code=502,
            msg="Bad Gateway",
            hdrs={},
            fp=None,
        )
        assert make_request("https://api.github.com/repos/owner/repo/releases/latest") is None

    @patch("github_api.urllib.request.urlopen")
    def test_503_returns_none(self, mock_urlopen):
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://api.github.com/repos/owner/repo/releases/latest",
            code=503,
            msg="Service Unavailable",
            hdrs={},
            fp=None,
        )
        assert make_request("https://api.github.com/repos/owner/repo/releases/latest") is None

    @patch("github_api.urllib.request.urlopen")
    def test_500_returns_none(self, mock_urlopen):
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://example.com/api",
            code=500,
            msg="Internal Server Error",
            hdrs={},
            fp=None,
        )
        assert make_request("https://example.com/api") is None

    @patch("github_api.urllib.request.urlopen")
    def test_404_returns_none(self, mock_urlopen):
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://example.com/api",
            code=404,
            msg="Not Found",
            hdrs={},
            fp=None,
        )
        assert make_request("https://example.com/api") is None

    @patch("github_api.urllib.request.urlopen")
    def test_403_raises(self, mock_urlopen):
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://example.com/api",
            code=403,
            msg="Forbidden",
            hdrs={},
            fp=None,
        )
        with pytest.raises(urllib.error.HTTPError, match="403"):
            make_request("https://example.com/api")

    @patch("github_api.urllib.request.urlopen")
    def test_429_raises(self, mock_urlopen):
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://example.com/api",
            code=429,
            msg="Too Many Requests",
            hdrs={},
            fp=None,
        )
        with pytest.raises(urllib.error.HTTPError, match="429"):
            make_request("https://example.com/api")


def _mock_json_response(payload):
    resp = MagicMock()
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    resp.read.return_value = json.dumps(payload).encode("utf-8")
    return resp


class TestMakeRequestGitHub403Fallback:
    """Retry unauthenticated on api.github.com 403s caused by org IP allow lists."""

    @patch("github_api.get_github_token", return_value="ghs_installation_token")
    @patch("github_api.urllib.request.urlopen")
    def test_403_with_token_retries_unauthenticated(self, mock_urlopen, _mock_token):
        url = "https://api.github.com/repos/mistralai/mistral-vibe/releases?per_page=100"
        mock_urlopen.side_effect = [
            urllib.error.HTTPError(
                url=url,
                code=403,
                msg="Forbidden",
                hdrs={"X-RateLimit-Remaining": "999"},
                fp=io.BytesIO(b'{"message": "IP allow list enabled"}'),
            ),
            _mock_json_response([{"tag_name": "v3.2.7"}]),
        ]

        result = make_request(url)

        assert result == [{"tag_name": "v3.2.7"}]
        assert mock_urlopen.call_count == 2
        first_req = mock_urlopen.call_args_list[0].args[0]
        second_req = mock_urlopen.call_args_list[1].args[0]
        assert first_req.get_header("Authorization") == "token ghs_installation_token"
        assert second_req.get_header("Authorization") is None

    @patch("github_api.get_github_token", return_value="ghs_installation_token")
    @patch("github_api.urllib.request.urlopen")
    def test_403_primary_rate_limit_does_not_retry(self, mock_urlopen, _mock_token):
        url = "https://api.github.com/repos/owner/repo/releases?per_page=100"
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url=url,
            code=403,
            msg="Forbidden",
            hdrs={"X-RateLimit-Remaining": "0"},
            fp=None,
        )

        with pytest.raises(urllib.error.HTTPError, match="403"):
            make_request(url)
        assert mock_urlopen.call_count == 1

    @patch("github_api.get_github_token", return_value="ghs_installation_token")
    @patch("github_api.urllib.request.urlopen")
    def test_403_secondary_rate_limit_does_not_retry(self, mock_urlopen, _mock_token):
        url = "https://api.github.com/repos/owner/repo/releases?per_page=100"
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url=url,
            code=403,
            msg="Forbidden",
            hdrs={"Retry-After": "60"},
            fp=None,
        )

        with pytest.raises(urllib.error.HTTPError, match="403"):
            make_request(url)
        assert mock_urlopen.call_count == 1

    @patch("github_api.get_github_token", return_value=None)
    @patch("github_api.urllib.request.urlopen")
    def test_403_without_token_does_not_retry(self, mock_urlopen, _mock_token):
        url = "https://api.github.com/repos/owner/repo/releases?per_page=100"
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url=url,
            code=403,
            msg="Forbidden",
            hdrs={},
            fp=None,
        )

        with pytest.raises(urllib.error.HTTPError, match="403"):
            make_request(url)
        assert mock_urlopen.call_count == 1

    @patch("github_api.get_github_token", return_value="ghs_installation_token")
    @patch("github_api.urllib.request.urlopen")
    def test_403_retry_also_403_raises(self, mock_urlopen, _mock_token):
        url = "https://api.github.com/repos/owner/private-repo/releases?per_page=100"
        err = urllib.error.HTTPError(
            url=url,
            code=403,
            msg="Forbidden",
            hdrs={"X-RateLimit-Remaining": "999"},
            fp=None,
        )
        mock_urlopen.side_effect = [err, err]

        with pytest.raises(urllib.error.HTTPError, match="403"):
            make_request(url)
        assert mock_urlopen.call_count == 2


class TestGetGitHubReleaseVersions:
    """Distinguish repos with zero published releases from fetch errors."""

    @patch("github_api.make_request", return_value=[])
    def test_empty_release_list_returns_empty_set(self, mock_make_request):
        assert get_github_release_versions("https://github.com/kirodotdev/Kiro") == set()
        mock_make_request.assert_called_once_with(
            "https://api.github.com/repos/kirodotdev/Kiro/releases?per_page=100"
        )

    @patch("github_api.make_request", return_value=None)
    def test_fetch_failure_returns_none(self, _mock_make_request):
        assert get_github_release_versions("https://github.com/owner/repo") is None

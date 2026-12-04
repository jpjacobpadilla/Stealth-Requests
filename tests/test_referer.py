import pytest
from stealth_requests import StealthSession
from stealth_requests.session import referer


def test_no_previous_request():
    assert referer(None, 'https://example.com/') == {}


def test_same_origin_sends_path_without_query():
    assert referer('https://example.com/a/b?token=1#frag', 'https://example.com/c') == {
        'Referer': 'https://example.com/a/b'
    }


def test_cross_origin_sends_only_origin():
    assert referer('https://example.com/reset/secret-token', 'https://other.com/') == {
        'Referer': 'https://example.com/'
    }


def test_https_to_http_sends_nothing():
    assert referer('https://example.com/a', 'http://example.com/a') == {}


def test_http_to_https_sends_origin():
    assert referer('http://example.com/a', 'https://example.com/a') == {'Referer': 'http://example.com/'}


@pytest.mark.parametrize('target', ['https://example.com/next', 'https://other.com/'])
def test_credentials_never_sent(target):
    header = referer('https://user:pass@example.com/a', target)['Referer']
    assert 'user' not in header
    assert 'pass' not in header


def test_relative_urls_resolve_against_base_url():
    with StealthSession(base_url='https://example.com/api/') as s:
        assert s._absolute_url('items') == 'https://example.com/api/items'
        assert s._absolute_url('https://other.com/x') == 'https://other.com/x'

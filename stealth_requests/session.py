import re
import time
import asyncio
from urllib.parse import urljoin, urlparse, urlunparse
from functools import partialmethod

from .response import StealthResponse

from curl_cffi.requests.session import Session, AsyncSession, HttpMethod


RETRY_DELAY = 2  # Seconds
RETRYABLE_STATUS_CODES = {
    408,  # Request Timeout
    429,  # Too Many Requests
    500,  # Internal Server Error
    502,  # Bad Gateway
    503,  # Service Unavailable
    504,  # Gateway Timeout
    520,  # Cloudflare Unknown Error
    521,  # Cloudflare Web Server Is Down
    522,  # Cloudflare Connection Timed Out
    523,  # Cloudflare Origin Is Unreachable
    524,  # Cloudflare A Timeout Occurred
}


def impersonate_target() -> str:
    # curl_cffi resolves 'chrome' to its newest Chrome, which may be a Windows profile.
    # Prefer that version's macOS profile so curl_cffi's own headers match the macOS identity we send.
    # REAL_TARGET_MAP is private, so fall back to plain 'chrome' if it ever moves.
    try:
        from curl_cffi.requests.impersonate import REAL_TARGET_MAP, BrowserType

        macos_target = f'{REAL_TARGET_MAP["chrome"]}_macos'
        return macos_target if macos_target in BrowserType.__members__ else 'chrome'
    except Exception:
        return 'chrome'


IMPERSONATE = impersonate_target()


def impersonated_chrome_version() -> int | None:
    # REAL_TARGET_MAP is private, so fall back to None if it ever moves.
    try:
        from curl_cffi.requests.impersonate import REAL_TARGET_MAP

        target = REAL_TARGET_MAP.get(IMPERSONATE, IMPERSONATE)
        match = re.search(r'\d+', target)
        return int(match.group()) if match else None
    except Exception:
        return None


CHROME_VERSION = impersonated_chrome_version()

# Chrome reports this token on every Mac, whatever the hardware or OS version.
PLATFORM = 'Macintosh; Intel Mac OS X 10_15_7'
PLATFORM_HINT = '"macOS"'


def identity() -> dict[str, str]:
    # Without a known version, leave curl_cffi's own consistent headers alone.
    if CHROME_VERSION is None:
        return {}

    user_agent = (
        f'Mozilla/5.0 ({PLATFORM}) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{CHROME_VERSION}.0.0.0 Safari/537.36'
    )
    return {'User-Agent': user_agent, 'Sec-CH-UA-Platform': PLATFORM_HINT}


def referer(previous_url: str | None, url: str) -> dict[str, str]:
    # Follow Chrome's default strict-origin-when-cross-origin policy: the full URL (minus the query)
    # only goes back to the same origin, other sites get just the origin, and HTTP gets nothing after HTTPS.
    if not previous_url:
        return {}

    previous, target = urlparse(previous_url), urlparse(url)
    if previous.scheme == 'https' and target.scheme != 'https':
        return {}

    # Never send credentials embedded in the URL (https://user:pass@host)
    netloc = previous.netloc.rpartition('@')[2]
    if (previous.scheme, netloc.lower()) == (target.scheme, target.netloc.rpartition('@')[2].lower()):
        return {'Referer': urlunparse(previous._replace(netloc=netloc, query='', fragment=''))}

    return {'Referer': f'{previous.scheme}://{netloc}/'}


class BaseStealthSession:
    def __init__(self, **kwargs):
        timeout = kwargs.pop('timeout', 30)

        headers = kwargs.pop('headers', {})
        for header, value in identity().items():
            headers.setdefault(header, value)

        self.last_request_url = None

        super().__init__(impersonate=IMPERSONATE, timeout=timeout, headers=headers, **kwargs)

    def _absolute_url(self, url: str) -> str:
        return urljoin(self.base_url, url) if self.base_url else url


class StealthSession(BaseStealthSession, Session):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def request(self, method: HttpMethod, url: str, *args, retry: int = 0, **kwargs) -> StealthResponse:
        assert retry >= 0

        url = self._absolute_url(url)
        extra_headers = referer(self.last_request_url, url) | kwargs.pop('headers', {})

        start = time.perf_counter()
        for attempt in range(retry + 1):
            resp = super().request(method, url, *args, headers=extra_headers, **kwargs)

            if resp.status_code not in RETRYABLE_STATUS_CODES or attempt == retry:
                break

            # Retry after delay
            time.sleep(RETRY_DELAY)
        elapsed = time.perf_counter() - start

        self.last_request_url = url

        return StealthResponse(resp, elapsed)

    head = partialmethod(request, 'HEAD')
    get = partialmethod(request, 'GET')
    post = partialmethod(request, 'POST')
    put = partialmethod(request, 'PUT')
    patch = partialmethod(request, 'PATCH')
    delete = partialmethod(request, 'DELETE')
    options = partialmethod(request, 'OPTIONS')


class AsyncStealthSession(BaseStealthSession, AsyncSession):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    async def request(self, method: HttpMethod, url: str, *args, retry: int = 0, **kwargs) -> StealthResponse:
        assert retry >= 0

        url = self._absolute_url(url)
        extra_headers = referer(self.last_request_url, url) | kwargs.pop('headers', {})

        start = time.perf_counter()
        for attempt in range(retry + 1):
            resp = await super().request(method, url, *args, headers=extra_headers, **kwargs)

            if resp.status_code not in RETRYABLE_STATUS_CODES or attempt == retry:
                break

            # Retry after delay
            await asyncio.sleep(RETRY_DELAY)
        elapsed = time.perf_counter() - start

        self.last_request_url = url

        return StealthResponse(resp, elapsed)

    head = partialmethod(request, 'HEAD')
    get = partialmethod(request, 'GET')
    post = partialmethod(request, 'POST')
    put = partialmethod(request, 'PUT')
    patch = partialmethod(request, 'PATCH')
    delete = partialmethod(request, 'DELETE')
    options = partialmethod(request, 'OPTIONS')

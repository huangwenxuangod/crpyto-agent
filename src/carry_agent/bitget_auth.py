import base64
import hashlib
import hmac
import time
from urllib.parse import urlencode

import httpx

from .config import Settings

BASE_URL = "https://api.bitget.com"


def check_demo_credentials(settings: Settings) -> tuple[bool, str]:
    credentials = (
        settings.bitget_api_key,
        settings.bitget_secret_key,
        settings.bitget_passphrase,
    )
    if any(value is None for value in credentials):
        return False, "Bitget Demo credentials are incomplete"

    api_key, secret_key, passphrase = (
        value.get_secret_value() for value in credentials if value is not None
    )
    timestamp = str(int(time.time() * 1000))
    path = "/api/v2/spot/account/assets"
    query = urlencode({"coin": "USDT"})
    request_path = f"{path}?{query}"
    prehash = f"{timestamp}GET{request_path}"
    signature = base64.b64encode(
        hmac.new(secret_key.encode(), prehash.encode(), hashlib.sha256).digest()
    ).decode()
    headers = {
        "ACCESS-KEY": api_key,
        "ACCESS-SIGN": signature,
        "ACCESS-TIMESTAMP": timestamp,
        "ACCESS-PASSPHRASE": passphrase,
        "Content-Type": "application/json",
        "locale": "en-US",
        "paptrading": "1",
    }

    try:
        response = httpx.get(
            f"{BASE_URL}{request_path}",
            headers=headers,
            timeout=20,
        )
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        return False, f"Demo API request failed: {type(exc).__name__}"

    if response.is_success and payload.get("code") == "00000":
        return True, "Bitget Demo account read succeeded"
    code = payload.get("code", response.status_code)
    message = payload.get("msg", "unknown error")
    return False, f"Bitget Demo rejected the request: {code} {message}"

"""Tests for server-rendered zh-CN / en localization, fallback, cookies, and CSP."""

import asyncio
import base64
import hashlib
import re

from cloud_memory_hub.admin_credentials import ADMIN_SETUP_PREFIX
from cloud_memory_hub.boundary import ADMIN_SETUP_PATH, CloudBoundary
from cloud_memory_hub.config import HubConfig
from cloud_memory_hub.web_i18n import (
    CATALOG,
    parse_accept_language,
    resolve_request_locale,
    translate,
)
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from starlette.responses import JSONResponse


def _config(tmp_path, token=None):
    return HubConfig(
        tmp_path,
        tmp_path,
        "https://memory.example.test",
        token or "a" * 40,
        Fernet.generate_key(),
    )


async def _core(scope, receive, send):
    await JSONResponse({"ok": True})(scope, receive, send)


def test_catalog_parity_and_fallback():
    assert set(CATALOG["zh-CN"]) == set(CATALOG["en"])
    for locale, entries in CATALOG.items():
        for key, value in entries.items():
            assert isinstance(value, str) and value.strip(), f"{locale}:{key} empty"
    assert translate("en", "login.heading") == "Sign in to Console"
    assert translate("fr", "login.heading") == CATALOG["zh-CN"]["login.heading"]
    assert translate("en", "nonexistent.key") == "nonexistent.key"
    assert translate("en", "hello {missing}", other="x") == "hello {missing}"
    # Partial translation fallback: en -> zh-CN -> key
    CATALOG["zh-CN"]["__tmp_only_zh__"] = "仅中文回退"
    try:
        assert translate("en", "__tmp_only_zh__") == "仅中文回退"
    finally:
        CATALOG["zh-CN"].pop("__tmp_only_zh__", None)

    assert parse_accept_language("fr-FR,en-US;q=0.9,zh-CN;q=0.5") == "en"
    assert parse_accept_language("en;q=0,zh-TW;q=0.8") == "zh-CN"
    assert resolve_request_locale(query_lang="en", cookie_lang="zh-CN") == ("en", "en")
    assert resolve_request_locale(cookie_lang="en", accept_language="zh-CN") == ("en", None)
    assert resolve_request_locale(accept_language="en-GB,en;q=0.8") == ("en", None)
    assert resolve_request_locale() == ("zh-CN", None)


def test_login_page_localization_cookie_and_no_script(tmp_path):
    config = _config(tmp_path)
    app = CloudBoundary(_core, config, "synthetic-internal")

    async def scenario():
        async with AsyncClient(transport=ASGITransport(app), base_url=config.public_origin) as web:
            default_page = await web.get("/hub/login")
            assert default_page.status_code == 200
            assert '<html lang="zh-CN">' in default_page.text
            assert "<script>" not in default_page.text
            assert "set-cookie" not in default_page.headers
            assert "登录管理后台" in default_page.text

            en_page = await web.get("/hub/login?lang=en")
            assert en_page.status_code == 200
            assert '<html lang="en">' in en_page.text
            assert "<script>" not in en_page.text
            assert "Sign in to Console" in en_page.text
            assert "cmh_lang=en" in en_page.headers.get("set-cookie", "")
            assert "SameSite=lax" in en_page.headers["set-cookie"]

            bad = await web.post(
                "/hub/login",
                data={"credential": "wrong"},
                headers={"Origin": config.public_origin, "Cookie": "cmh_lang=en"},
            )
            assert bad.status_code == 401
            assert '<html lang="en">' in bad.text
            assert "Incorrect password. Please try again." in bad.text
            assert '<form method="post" action="/hub/login">' in bad.text

            for _ in range(19):
                await web.post(
                    "/hub/login",
                    data={"credential": "wrong"},
                    headers={"Origin": config.public_origin},
                )
            limited = await web.post(
                "/hub/login",
                data={"credential": "wrong"},
                headers={
                    "Origin": config.public_origin,
                    "Accept-Language": "en-US,en;q=0.9",
                },
            )
            assert limited.status_code == 429
            assert "Too many attempts." in limited.text

    asyncio.run(scenario())


def test_setup_page_localization_csp_and_cookie_rules(tmp_path):
    initial = ADMIN_SETUP_PREFIX + "b" * 64
    config = _config(tmp_path, token=initial)
    app = CloudBoundary(_core, config, "synthetic-internal")

    async def scenario():
        async with AsyncClient(transport=ASGITransport(app), base_url=config.public_origin) as web:
            negotiated = await web.get(ADMIN_SETUP_PATH, headers={"Accept-Language": "en-US"})
            assert negotiated.status_code == 200
            assert '<html lang="en">' in negotiated.text
            assert "Set Administrator Password" in negotiated.text
            assert "set-cookie" not in negotiated.headers
            script = re.search(r"<script>(.*?)</script>", negotiated.text, re.DOTALL).group(1)
            digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
            assert f"script-src 'sha256-{digest}'" in negotiated.headers["content-security-policy"]
            assert "Open this page from the setup link" in script
            assert "data-lang-link" in script and "#proof=" in script

            explicit = await web.get(ADMIN_SETUP_PATH + "?lang=en")
            assert explicit.status_code == 200
            assert "cmh_lang=en" in explicit.headers.get("set-cookie", "")
            script2 = re.search(r"<script>(.*?)</script>", explicit.text, re.DOTALL).group(1)
            digest2 = base64.b64encode(hashlib.sha256(script2.encode()).digest()).decode()
            assert f"script-src 'sha256-{digest2}'" in explicit.headers["content-security-policy"]

            req_page = await web.get("/hub/login", headers={"Cookie": "cmh_lang=en"})
            assert req_page.status_code == 200
            assert "Complete Initial Password Setup" in req_page.text

        finished_app = CloudBoundary(_core, _config(tmp_path), "synthetic-done")
        async with AsyncClient(
            transport=ASGITransport(finished_app), base_url=config.public_origin
        ) as web:
            done = await web.get(ADMIN_SETUP_PATH + "?lang=en")
            assert done.status_code == 409
            assert "This setup link is no longer valid" in done.text

    asyncio.run(scenario())


def test_connect_page_localization_in_memory_toggle_and_csp(tmp_path):
    config = _config(tmp_path)
    app = CloudBoundary(_core, config, "synthetic-internal")

    async def scenario():
        async with AsyncClient(transport=ASGITransport(app), base_url=config.public_origin) as web:
            for path, hdrs in (
                ("/hub/connect?lang=en", {}),
                ("/hub/connect", {"Accept-Language": "en-US,en;q=0.9"}),
            ):
                page = await web.get(path, headers=hdrs)
                assert page.status_code == 200
                assert "set-cookie" not in page.headers
                assert '<html lang="en">' in page.text
                assert "Connect your Agent to Cloud Memory Hub" in page.text
                assert 'id="lang-zh"' in page.text and 'id="lang-en"' in page.text
                script = re.search(r"<script>(.*?)</script>", page.text, re.S).group(1)
                style = re.search(r"<style>(.*?)</style>", page.text, re.S).group(1)
                script_hash = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
                style_hash = base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()
                csp = page.headers["content-security-policy"]
                assert f"script-src 'sha256-{script_hash}'" in csp
                assert f"style-src 'sha256-{style_hash}'" in csp
                assert "localStorage" not in script and "sessionStorage" not in script
                assert "fetch(" not in script
                assert "proxy-and-network.md" in script

    asyncio.run(scenario())

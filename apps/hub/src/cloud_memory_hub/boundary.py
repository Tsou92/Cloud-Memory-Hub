"""Authenticate the NAS boundary before entering the unchanged loopback Core.

MemHub's UISessionStore supplies opaque expiring sessions. Its internal bearer
token and local browser cookies never cross this boundary. Device-scoped access
will be a separate capability, not a reuse of the administrator credential.
"""

from __future__ import annotations

import html
import json
from collections import deque
from time import monotonic as login_clock
from urllib.parse import parse_qs

from one_memory.ui_session import UISessionStore
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse

from cloud_memory_hub.admin_credentials import AdminCredentialError, AdminCredentials
from cloud_memory_hub.admin_setup_page import render_setup_form, render_setup_script
from cloud_memory_hub.config import HubConfig
from cloud_memory_hub.governance_boundary import guarded_call
from cloud_memory_hub.onboarding_api import PUBLIC_CONNECT_PATHS, public_connection_response
from cloud_memory_hub.update_state import STATUS_PATH, in_maintenance
from cloud_memory_hub.web_i18n import (
    DEFAULT_LOCALE,
    LANG_COOKIE,
    resolve_request_locale,
    translate,
)

STATIC_PATHS = frozenset({"/", "/index.html", "/favicon.ico", "/favicon.svg", "/brand-icon.svg"})
PUBLIC_STATIC_PATHS = frozenset({"/favicon.ico", "/favicon.svg", "/brand-icon.svg"})
ADMIN_CREDENTIAL_PATH = "/hub/v1/admin/credential"
ADMIN_SETUP_PATH = "/hub/setup"
AUTH_BODY_LIMIT = 4096

AUTH_PAGE = """<!doctype html><html lang="{{lang}}"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<title>{{title}} · Cloud Memory Hub</title>
<style>:root{color-scheme:dark}*{box-sizing:border-box}
body{font:14px/1.6 Inter,-apple-system,BlinkMacSystemFont,'SF Pro Text','PingFang SC',
'Microsoft YaHei',system-ui,sans-serif;color:#f1f3fb;margin:0;min-height:100svh;
display:grid;place-items:center;padding:32px 16px;background:
radial-gradient(ellipse 68% 38% at 54% -8%,#7c72ff24,transparent 70%),
radial-gradient(ellipse 45% 35% at 15% 100%,#3862b416,transparent 65%),#090b14;
-webkit-font-smoothing:antialiased}
main{width:min(100%,432px);padding:32px 30px;background:#111628;
border:1px solid #94a3da24;border-radius:16px;
box-shadow:0 28px 72px #00000080,inset 0 1px 0 #ffffff0a}
.head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:20px;
flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:12px;min-width:0}
.glyph{width:38px;height:38px;border-radius:10px;display:block;object-fit:cover}
.titles strong{display:block;font-size:17px;font-weight:650;letter-spacing:-.02em}
.titles span{font-size:12px;color:#737c9c}
.lang-switch{display:inline-flex;gap:4px;padding:3px;border-radius:999px;
background:#0a0d18;border:1px solid #94a3da24}
.lang-switch a{font-size:11.5px;font-weight:600;padding:3px 9px;border-radius:999px;
color:#a9b1cc;text-decoration:none;white-space:nowrap}
.lang-switch a[aria-current="true"]{background:#7467ef40;color:#f1f3fb}
.lang-switch a:hover{color:#f1f3fb}
.lang-switch a:focus-visible{outline:2px solid #9f92ff;outline-offset:2px}
h1{font-size:20px;font-weight:650;letter-spacing:-.02em;margin:0 0 8px}
p{line-height:1.65;color:#a9b1cc;margin:0 0 18px;font-size:13.5px}
label{display:block;font-size:12.5px;font-weight:560;color:#a9b1cc;margin:14px 0 6px}
input,button{width:100%;padding:10px 13px;font:inherit;border-radius:8px}
input{background:#0a0d18;border:1px solid #94a3da28;color:#f1f3fb;font-size:14px}
input:focus{border-color:#8b7cf8}
button{background:linear-gradient(135deg,#7467ef,#937ff7);color:#fff;
border:1px solid #cec4ff59;font-weight:560;cursor:pointer;margin-top:18px;
box-shadow:0 2px 12px #7467ef47}
button.secondary{background:#ffffff0c;color:#f1f3fb;border-color:#94a3da28;
box-shadow:none;margin-top:10px}
button:hover:not(:disabled){filter:brightness(1.08)}
input:focus-visible,button:focus-visible{outline:2px solid #9f92ff;outline-offset:2px}
button:disabled{opacity:.48;cursor:not-allowed}
hr{border:0;border-top:1px solid #94a3da18;margin:22px 0 14px}
small{display:block;color:#737c9c;font-size:12px;line-height:1.6}
ol{margin:0 0 16px;padding-left:18px;color:#a9b1cc;font-size:13px}
li{margin-bottom:8px}
code{font-family:'JetBrains Mono','SF Mono',Menlo,Consolas,monospace;font-size:12px;
background:#0a0d18;border:1px solid #94a3da24;padding:2px 6px;border-radius:5px;
color:#dcd5ff;word-break:break-all}
.cmd{display:block;padding:9px 11px;margin-top:6px;line-height:1.5}
a{color:#9f92ff;text-decoration:none}a:hover{text-decoration:underline}
[role=alert]{color:#fecaca;background:#f8717124;border:1px solid #f871714d;
padding:10px 13px;border-radius:8px;margin-bottom:14px;font-size:13px}
@media(max-width:440px){main{padding:24px 20px}}</style>
<main><div class="head"><div class="brand"><img class="glyph" src="/brand-icon.svg" alt="">
<div class="titles"><strong>Cloud Memory Hub</strong><span>{{brand_subtitle}}</span></div></div>
<nav class="lang-switch" aria-label="{{lang_switch_label}}">
<a href="{{path}}?lang=zh-CN" data-lang-link="zh-CN"{{zh_current}}>中文</a>
<a href="{{path}}?lang=en" data-lang-link="en"{{en_current}}>EN</a>
</nav></div>
{{body}}</main>{{script}}</html>"""


def _auth_page(
    title: str,
    body: str,
    script: str = "",
    *,
    locale: str = DEFAULT_LOCALE,
    path: str = "/hub/login",
) -> str:
    zh_current = ' aria-current="true"' if locale == "zh-CN" else ""
    en_current = ' aria-current="true"' if locale == "en" else ""
    return (
        AUTH_PAGE.replace("{{lang}}", html.escape(locale))
        .replace("{{title}}", html.escape(title))
        .replace("{{brand_subtitle}}", html.escape(translate(locale, "brand.subtitle")))
        .replace("{{lang_switch_label}}", html.escape(translate(locale, "lang.switch_label")))
        .replace("{{path}}", html.escape(path))
        .replace("{{zh_current}}", zh_current)
        .replace("{{en_current}}", en_current)
        .replace("{{body}}", body)
        .replace("{{script}}", script)
    )


def render_login_page(locale: str = DEFAULT_LOCALE, *, error_html: str = "") -> str:
    esc = html.escape
    body = (
        f"<h1>{esc(translate(locale, 'login.heading'))}</h1>\n"
        f"<p>{esc(translate(locale, 'login.intro'))}</p>\n"
        f"{error_html}\n"
        '<form method="post" action="/hub/login">'
        f'<label for="credential">{esc(translate(locale, "login.password_label"))}</label>\n'
        '<input id="credential" name="credential" type="password" autocomplete="current-password"\n'
        f'placeholder="{esc(translate(locale, "login.password_placeholder"))}" required>'
        f'<button type="submit">{esc(translate(locale, "login.submit"))}</button></form>\n'
        f"<hr><small>{esc(translate(locale, 'login.footer'))}</small>"
    )
    return _auth_page(translate(locale, "login.title"), body, locale=locale, path="/hub/login")


def render_setup_page(locale: str = DEFAULT_LOCALE) -> tuple[str, str]:
    script, script_hash = render_setup_script(locale)
    page = _auth_page(
        translate(locale, "setup.title"),
        render_setup_form(locale),
        f"<script>{script}</script>",
        locale=locale,
        path=ADMIN_SETUP_PATH,
    )
    return page, script_hash


def render_setup_required_page(locale: str = DEFAULT_LOCALE) -> str:
    esc = html.escape
    body = (
        f"<h1>{esc(translate(locale, 'setup_required.heading'))}</h1>\n"
        f"<p>{esc(translate(locale, 'setup_required.intro'))}</p>\n"
        "<ol>\n"
        f"<li>{translate(locale, 'setup_required.step1')}</li>\n"
        f"<li>{esc(translate(locale, 'setup_required.step2'))}</li>\n"
        f"<li>{esc(translate(locale, 'setup_required.step3'))}</li>\n"
        "</ol>\n"
        f"<p>{translate(locale, 'setup_required.paths_html')}</p>"
    )
    return _auth_page(
        translate(locale, "setup_required.title"), body, locale=locale, path="/hub/login"
    )


def render_setup_finished_page(locale: str = DEFAULT_LOCALE) -> str:
    esc = html.escape
    body = (
        f"<h1>{esc(translate(locale, 'setup_finished.heading'))}</h1>"
        f"<p>{esc(translate(locale, 'setup_finished.body'))}"
        f' <a href="/hub/login">{esc(translate(locale, "setup_finished.back_to_login"))}</a></p>'
    )
    return _auth_page(
        translate(locale, "setup_finished.title"), body, locale=locale, path=ADMIN_SETUP_PATH
    )


LOGIN_PAGE = render_login_page(DEFAULT_LOCALE, error_html="{{error}}")
SETUP_PAGE, _ = render_setup_page(DEFAULT_LOCALE)
SETUP_REQUIRED_PAGE = render_setup_required_page(DEFAULT_LOCALE)
SETUP_FINISHED_PAGE = render_setup_finished_page(DEFAULT_LOCALE)


async def _read_auth_body(request: Request, limit: int = AUTH_BODY_LIMIT) -> bytearray | None:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            return None
        body.extend(chunk)
    return body


class CloudBoundary:
    def __init__(
        self,
        core,
        config: HubConfig,
        internal_token: str,
        *,
        remote_api=None,
        governance=None,
        admin_credentials: AdminCredentials | None = None,
        update_root=None,
    ) -> None:
        self.core = core
        self.config = config
        self.internal_token = internal_token
        self.remote_api = remote_api
        self.governance = governance
        self.update_root = update_root
        self.admin_credentials = admin_credentials or AdminCredentials(config)
        self.sessions = UISessionStore(instance_id=internal_token)
        self.failed_logins: deque[tuple[float, str]] = deque(maxlen=100)

    async def __call__(self, scope, receive, send) -> None:
        if self.governance is not None:
            core_response = {"runtime_required": False}

            async def handle(scope, receive, send):
                await self._handle(scope, receive, send, core_response=core_response)

            await guarded_call(
                self.governance,
                handle,
                scope,
                receive,
                send,
                runtime_required=lambda: core_response["runtime_required"],
            )
        else:
            await self._handle(scope, receive, send)

    async def _handle(self, scope, receive, send, *, core_response=None) -> None:
        if scope["type"] == "lifespan":
            await self.core(scope, receive, send)
            return
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
            return
        request = Request(scope, receive)
        path = scope["path"]
        if path == "/healthz" and request.method == "GET":
            # No library, version, token or personal metadata on the public probe.
            await JSONResponse({"status": "ok"})(scope, receive, send)
            return
        origin = request.headers.get("origin")
        if (
            request.headers.get("host", "").lower() != self.config.authority
            or origin is not None
            and origin != self.config.public_origin
        ):
            await JSONResponse({"detail": "origin_not_allowed"}, status_code=403)(
                scope, receive, send
            )
            return
        if in_maintenance(self.update_root) and (path != STATUS_PATH or request.method != "GET"):
            await JSONResponse(
                {"detail": "hub_updating"},
                status_code=503,
                headers={"Cache-Control": "no-store", "Retry-After": "5"},
            )(scope, receive, send)
            return
        locale, explicit_lang = resolve_request_locale(
            query_lang=request.query_params.get("lang"),
            cookie_lang=request.cookies.get(LANG_COOKIE),
            accept_language=request.headers.get("accept-language"),
        )
        if path in PUBLIC_CONNECT_PATHS:
            await public_connection_response(
                path, request.method, self.config.public_origin, locale=locale
            )(scope, receive, send)
            return
        if path == ADMIN_SETUP_PATH:
            response, script_hash = await self._initial_setup(request, locale=locale)
            if explicit_lang is not None and request.method == "GET":
                self._set_lang_cookie(response, explicit_lang)
            await self._respond(response, scope, receive, send, script_hash=script_hash)
            return
        authorization = request.headers.get("authorization", "")
        scheme, _, supplied = authorization.partition(" ")
        bearer = scheme.lower() == "bearer" and self._valid_token(supplied)
        cookie = request.cookies.get("cmh_session", "")
        session = (
            self.admin_credentials.available
            and not self.admin_credentials.setup_pending
            and self.sessions.valid_session(cookie)
        )
        if request.method in {"GET", "HEAD"} and path in PUBLIC_STATIC_PATHS:
            # The login/setup pages need their icon before a session exists.
            await self.core(scope, receive, send)
            return
        if path == ADMIN_CREDENTIAL_PATH:
            response = await self._change_credential(request, authenticated=bearer or session)
            await self._respond(response, scope, receive, send)
            return
        if path == "/hub/v1" or path.startswith("/hub/v1/"):
            if session and not bearer and request.method not in {"GET", "HEAD"}:
                if origin != self.config.public_origin:
                    await self._respond(
                        JSONResponse({"detail": "origin_required"}, status_code=403),
                        scope,
                        receive,
                        send,
                    )
                    return
            if self.remote_api is None:
                await JSONResponse({"detail": "not_found"}, status_code=404)(scope, receive, send)
            else:
                # Trusted ASGI state, never an external header or a Core grant.
                state = {**scope.get("state", {}), "cmh_admin": bearer or session}
                await self.remote_api({**scope, "state": state}, receive, send)
            return
        if path == "/hub/login":
            response = await self._login(request, locale=locale)
            if explicit_lang is not None and request.method == "GET":
                self._set_lang_cookie(response, explicit_lang)
            await self._respond(response, scope, receive, send)
            return
        if not bearer and not session:
            response = (
                JSONResponse({"detail": "authentication_required"}, status_code=401)
                if path.startswith(("/api/", "/hub/"))
                else RedirectResponse("/hub/login", status_code=303)
            )
            await self._respond(response, scope, receive, send)
            return
        if (
            not bearer
            and request.method not in {"GET", "HEAD"}
            and origin != self.config.public_origin
        ):
            await JSONResponse({"detail": "origin_required"}, status_code=403)(scope, receive, send)
            return
        if path == "/api/v1/ui/session/logout" and request.method == "POST":
            self.sessions.revoke_session(cookie)
            response = JSONResponse({"schema_version": 1, "state": "logged_out"})
            response.delete_cookie("cmh_session", path="/")
            await self._respond(response, scope, receive, send)
            return
        if path.startswith(("/internal/", "/ui/", "/api/v1/ui/session")):
            await JSONResponse({"detail": "not_found"}, status_code=404)(scope, receive, send)
            return
        if (
            self.governance is not None
            and request.method == "DELETE"
            and path.startswith("/api/v2/memories/")
        ):
            # Upstream delete reactivates older versions and retains history.
            # Never present that operation as the Hub's durable purge workflow.
            await self._respond(
                JSONResponse({"detail": "governance_workflow_required"}, status_code=409),
                scope,
                receive,
                send,
            )
            return
        # Only after authorization: remove all external identity and browser
        # credentials. Never forward an attacker-supplied installation grant.
        headers = [
            (key, value)
            for key, value in scope["headers"]
            if key.lower() in {b"accept", b"content-type", b"content-length"}
        ]
        headers.extend(
            [
                (b"authorization", f"Bearer {self.internal_token}".encode()),
                (b"host", b"127.0.0.1"),
            ]
        )
        forwarded = {**scope, "headers": headers}
        static = request.method in {"GET", "HEAD"} and (
            path in STATIC_PATHS or path.startswith("/assets/")
        )
        if self.governance is not None and not static:
            core_response["runtime_required"] = True
            # Core's native reads do not apply Hub suppression. Keep its body
            # behind the runtime fence, including a fault after request entry.
            # Login, static assets and the authorized Hub maintenance/read API
            # retain their existing paths and the outer structural guard.
            await guarded_call(
                self.governance, self.core, forwarded, receive, send, runtime_only=True
            )
        else:
            await self.core(forwarded, receive, send)

    def _valid_token(self, value: str) -> bool:
        return self.admin_credentials.valid(value)

    @staticmethod
    def _peer(request: Request) -> str:
        # Uvicorn runs with proxy_headers=False. Never accept forwarding headers here.
        return request.client.host if request.client else "unknown"

    def _record_failure(self, request: Request) -> None:
        self.failed_logins.append((login_clock(), self._peer(request)))

    def _login_limited(self, request: Request) -> bool:
        now = login_clock()
        while self.failed_logins and self.failed_logins[0][0] <= now - 60:
            self.failed_logins.popleft()
        peer = self._peer(request)
        return (
            len(self.failed_logins) >= self.failed_logins.maxlen
            or sum(source == peer for _, source in self.failed_logins) >= 20
        )

    async def _change_credential(self, request: Request, *, authenticated: bool):
        if request.method != "POST":
            return JSONResponse({"detail": "method_not_allowed"}, status_code=405)
        if request.headers.get("origin") != self.config.public_origin:
            return JSONResponse({"detail": "origin_required"}, status_code=403)
        if not authenticated:
            return JSONResponse({"detail": "authentication_required"}, status_code=401)
        if self._login_limited(request):
            return JSONResponse({"detail": "login_rate_limited"}, status_code=429)
        body = await _read_auth_body(request)
        if body is None:
            return JSONResponse({"detail": "request_too_large"}, status_code=413)
        if self._login_limited(request):
            return JSONResponse({"detail": "login_rate_limited"}, status_code=429)
        try:
            value = json.loads(body)
        except (ValueError, UnicodeError):
            value = None
        if not isinstance(value, dict):
            return JSONResponse({"detail": "invalid_request"}, status_code=400)
        migrate = "disable_admin_bearer" in value
        if (migrate and value.pop("disable_admin_bearer") is not True) or set(value) != {
            "current_credential",
            "new_credential",
        }:
            return JSONResponse({"detail": "invalid_request"}, status_code=400)
        try:
            self.admin_credentials.change(
                value["current_credential"], value["new_credential"], disable_admin_bearer=migrate
            )
        except AdminCredentialError as error:
            if error.code == "current_credential_incorrect":
                self._record_failure(request)
            response = JSONResponse({"detail": error.code}, status_code=error.status)
            if not self.admin_credentials.available:
                self.sessions = UISessionStore(instance_id=self.internal_token)
                response.delete_cookie("cmh_session", path="/")
            return response
        self.sessions = UISessionStore(instance_id=self.internal_token)
        response = JSONResponse(
            {"schema_version": 1, "state": "credential_changed", "login_required": True}
        )
        response.delete_cookie("cmh_session", path="/")
        return response

    async def _login(self, request: Request, *, locale: str = DEFAULT_LOCALE):
        if request.method == "GET":
            return HTMLResponse(
                render_setup_required_page(locale)
                if self.admin_credentials.setup_pending
                else render_login_page(locale)
            )
        if request.method != "POST":
            return JSONResponse({"detail": "method_not_allowed"}, status_code=405)
        if request.headers.get("origin") != self.config.public_origin:
            return JSONResponse({"detail": "origin_required"}, status_code=403)
        if self.admin_credentials.setup_pending:
            return self._login_error(request, "initial_setup_required", 409, locale=locale)
        if self._login_limited(request):
            return self._login_error(request, "login_rate_limited", 429, locale=locale)
        content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        # Native form submission can percent-encode each byte into three bytes.
        limit = (
            AUTH_BODY_LIMIT * 3
            if content_type == "application/x-www-form-urlencoded"
            else AUTH_BODY_LIMIT
        )
        body = await _read_auth_body(request, limit)
        if body is None:
            return self._login_error(request, "request_too_large", 413, locale=locale)
        if self._login_limited(request):
            return self._login_error(request, "login_rate_limited", 429, locale=locale)
        try:
            if content_type == "application/json":
                value = json.loads(body).get("credential", "")
            else:
                value = parse_qs(body.decode(), max_num_fields=4).get("credential", [""])[0]
        except (ValueError, UnicodeError, AttributeError):
            value = ""
        if not self.admin_credentials.valid_password(value):
            self._record_failure(request)
            return self._login_error(request, "invalid_credential", 401, locale=locale)
        return self._new_session(RedirectResponse("/", status_code=303))

    async def _initial_setup(self, request: Request, *, locale: str = DEFAULT_LOCALE):
        if request.method == "GET":
            if self.admin_credentials.setup_pending:
                page, script_hash = render_setup_page(locale)
                return HTMLResponse(page), script_hash
            return HTMLResponse(render_setup_finished_page(locale), status_code=409), None
        if request.method != "POST":
            return JSONResponse({"detail": "method_not_allowed"}, status_code=405), None
        if request.headers.get("origin") != self.config.public_origin:
            return JSONResponse({"detail": "origin_required"}, status_code=403), None
        if not self.admin_credentials.setup_pending:
            return JSONResponse({"detail": "initial_setup_not_pending"}, status_code=409), None
        if self._login_limited(request):
            return JSONResponse({"detail": "login_rate_limited"}, status_code=429), None
        if (
            request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            != "application/json"
        ):
            return JSONResponse({"detail": "invalid_request"}, status_code=400), None
        body = await _read_auth_body(request)
        if body is None:
            return JSONResponse({"detail": "request_too_large"}, status_code=413), None
        if self._login_limited(request):
            return JSONResponse({"detail": "login_rate_limited"}, status_code=429), None
        try:
            value = json.loads(body)
        except (ValueError, UnicodeError):
            value = None
        if (
            not isinstance(value, dict)
            or set(value) != {"password", "proof", "new_credential", "confirm_credential"}
            or not all(isinstance(item, str) for item in value.values())
        ):
            return JSONResponse({"detail": "invalid_request"}, status_code=400), None
        if value["new_credential"] != value["confirm_credential"]:
            return JSONResponse({"detail": "invalid_new_credential"}, status_code=422), None
        try:
            self.admin_credentials.complete_initial_setup(
                value["password"], value["proof"], value["new_credential"]
            )
        except AdminCredentialError as error:
            if error.code == "invalid_initial_credential":
                self._record_failure(request)
            return JSONResponse({"detail": error.code}, status_code=error.status), None
        self.sessions = UISessionStore(instance_id=self.internal_token)
        return self._new_session(JSONResponse({"state": "initial_setup_completed"})), None

    def _set_lang_cookie(self, response, locale: str) -> None:
        response.set_cookie(
            LANG_COOKIE,
            locale,
            httponly=False,
            secure=self.config.secure_cookie,
            samesite="lax",
            max_age=365 * 24 * 3600,
            path="/",
        )

    def _new_session(self, response):
        code, _ = self.sessions.issue_exchange()
        session_id = self.sessions.consume_exchange(code)
        response.set_cookie(
            "cmh_session",
            session_id,
            httponly=True,
            secure=self.config.secure_cookie,
            samesite="strict",
            max_age=12 * 3600,
            path="/",
        )
        return response

    @staticmethod
    def _login_error(request: Request, detail: str, status: int, *, locale: str = DEFAULT_LOCALE):
        if request.headers.get("content-type", "").startswith("application/json"):
            return JSONResponse({"detail": detail}, status_code=status)
        if detail == "initial_setup_required":
            return HTMLResponse(render_setup_required_page(locale), status_code=status)
        # Only constant, trusted messages enter HTML; never echo submitted credentials.
        message = (
            '<p role="alert">' + html.escape(translate(locale, f"login.err.{detail}")) + "</p>"
        )
        return HTMLResponse(render_login_page(locale, error_html=message), status_code=status)

    @staticmethod
    async def _respond(response, scope, receive, send, *, script_hash=None) -> None:
        if response.status_code == 429:
            response.headers.setdefault("Retry-After", "60")
        response.headers["Cache-Control"] = "no-store"
        # same-origin, not no-referrer: Chrome sends `Origin: null` for form posts from a
        # no-referrer page, which the exact Origin check rejects. Same-origin still sends
        # nothing to other sites.
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; "
            "form-action 'self'; frame-ancestors 'none'"
        )
        if script_hash is not None:
            response.headers["Content-Security-Policy"] += (
                f"; script-src 'sha256-{script_hash}'; connect-src 'self'"
            )
        await response(scope, receive, send)

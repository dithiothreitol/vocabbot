"""The server's own OAuth 2.1 authorization server: clients, the sign-in page and tokens.

The MCP SDK handles the protocol (metadata, dynamic client registration, PKCE,
the token endpoint); this module keeps the records and signs the learner in.
A chat application registers itself, sends the learner to `/authorize`, and
the learner signs in or opens an account on `/login`. The application then
gets an access token for an hour and a refresh token that changes at every use.

Anyone may register an application here, so its name proves nothing: the sign-in page
shows the address the learner is sent back to, which the server does check.
"""

from __future__ import annotations

import secrets
import time
import uuid
from urllib.parse import quote, urlencode, urlsplit

import anyio.to_thread
from mcp.server.auth.handlers.authorize import AuthorizationHandler
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    OAuthAuthorizationServerProvider,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import InvalidRedirectUriError, OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from vocabbot import store
from vocabbot.server import pages
from vocabbot.server.accounts import (
    DEVICE_INTERVAL,
    DEVICE_TTL,
    Account,
    Registry,
    SignupError,
    TokenRow,
)
from vocabbot.server.config import LOOPBACK, SCOPE, Settings

ACCESS_TTL = 3600
REFRESH_TTL = 90 * 86400
CODE_TTL = 300
REQUEST_TTL = 900  # time to sign in or open an account
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
NO_STORE = {"Cache-Control": "no-store"}


def same_resource(given: str, ours: str) -> bool:
    def canonical(url: str) -> tuple[str, str, str]:
        parts = urlsplit(url)
        return parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/")

    try:
        return canonical(given) == canonical(ours)
    except ValueError:
        return False


def loopback(uri: str) -> bool:
    """The address of a program on the learner's own computer."""
    return (urlsplit(uri).hostname or "").lower() in LOOPBACK


def same_program(known: str, given: str) -> bool:
    """The same loopback address but for its port, which a program picks at every start
    (RFC 8252, section 7.3)."""
    one, two = urlsplit(known), urlsplit(given)
    return (
        one.scheme == two.scheme == "http"
        and loopback(known)
        and one.hostname == two.hostname
        and (one.path, one.query) == (two.path, two.query)
        and two.username is two.password is None
        and not two.fragment
    )


class Client(OAuthClientInformationFull):
    """A registered application; a program on a computer may come back on another port."""

    def validate_redirect_uri(self, redirect_uri: AnyUrl | None) -> AnyUrl:
        try:
            return super().validate_redirect_uri(redirect_uri)
        except InvalidRedirectUriError:
            known = [str(uri) for uri in self.redirect_uris or []]
            if redirect_uri is None or not any(
                same_program(uri, str(redirect_uri)) for uri in known
            ):
                raise
            return redirect_uri


class Provider(OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]):
    """The records behind the SDK's OAuth endpoints."""

    def __init__(self, registry: Registry, settings: Settings) -> None:
        self.registry = registry
        self.settings = settings

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        info = self.registry.client(client_id)
        return Client.model_validate_json(info) if info else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        uris = list(client_info.redirect_uris or [])
        if not uris:
            raise RegistrationError("invalid_redirect_uri", "a client needs a redirect URI")
        # an editor registers a web address beside the one on the computer: the server keeps
        # the addresses it sends sign-ins to and answers with those (RFC 7591, section 3.2.1)
        allowed = [uri for uri in uris if self.settings.redirect_allowed(str(uri))]
        if not allowed:
            raise RegistrationError(
                "invalid_redirect_uri", f"this server does not send sign-ins to {uris[0]}"
            )
        client_info.redirect_uris = allowed
        if not client_info.client_id:
            raise RegistrationError("invalid_client_metadata", "the client has no id")
        self.registry.save_client(client_info.client_id, client_info.model_dump_json())

    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        if params.resource is not None and not same_resource(
            params.resource, self.settings.resource
        ):
            raise AuthorizeError(
                "invalid_target", f"this server issues tokens for {self.settings.resource}"
            )
        request_id = self.registry.save_request(
            str(client.client_id), params.model_dump_json(), REQUEST_TTL
        )
        return f"{self.settings.url}/login?{urlencode({'request': request_id})}"

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        data = self.registry.code(authorization_code)
        if data is None:
            return None
        code = AuthorizationCode.model_validate_json(data)
        return code if code.client_id == client.client_id else None

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        if not self.registry.take_code(authorization_code.code):
            raise TokenError("invalid_grant", "the authorization code was used already")
        account = authorization_code.subject
        if not account or self.registry.account(account) is None:
            raise TokenError("invalid_grant", "the account no longer exists")
        return self._issue(
            str(client.client_id), account, authorization_code.scopes, uuid.uuid4().hex
        )

    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> RefreshToken | None:
        row = self.registry.token(refresh_token, "refresh")
        if row is None or row.client != client.client_id:
            return None
        return RefreshToken(
            token=refresh_token,
            client_id=row.client,
            scopes=row.scopes,
            expires_at=int(row.expires),
            resource=row.resource,
            subject=row.account,
        )

    async def exchange_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: RefreshToken,
        scopes: list[str],
    ) -> OAuthToken:
        row = self.registry.token(refresh_token.token, "refresh")
        used = self.registry.rotate(refresh_token.token) if row is not None else "unknown"
        if row is None or used == "unknown":
            raise TokenError("invalid_grant", "the refresh token is not valid")
        if used == "reused":
            # two holders of one token: the connection ends and the learner signs in again
            self.registry.drop_grant(row.grant)
            raise TokenError("invalid_grant", "the refresh token was used already")
        if self.registry.account(row.account) is None:
            raise TokenError("invalid_grant", "the account no longer exists")
        return self._issue(str(client.client_id), row.account, scopes or row.scopes, row.grant)

    async def load_access_token(self, token: str) -> AccessToken | None:
        row = self.registry.token(token, "access")
        if row is None:
            return None
        self.registry.use_grant(row.grant, time.time())
        return AccessToken(
            token=token,
            client_id=row.client,
            scopes=row.scopes,
            expires_at=int(row.expires),
            resource=row.resource,
            subject=row.account,
        )

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        for kind in ("access", "refresh"):
            row = self.registry.token(token.token, kind)
            if row is not None:
                self.registry.drop_grant(row.grant)

    def issue(self, client_id: str, account: str, scopes: list[str], grant: str) -> OAuthToken:
        """A new pair of tokens of one connection (`grant`), shown on the account page."""
        return self._issue(client_id, account, scopes, grant)

    def _issue(self, client_id: str, account: str, scopes: list[str], grant: str) -> OAuthToken:
        now = time.time()
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        resource = self.settings.resource
        self.registry.track_grant(grant, account, client_id, now)
        self.registry.save_token(
            access,
            TokenRow("access", client_id, account, scopes, resource, grant, now + ACCESS_TTL),
        )
        self.registry.save_token(
            refresh,
            TokenRow("refresh", client_id, account, scopes, resource, grant, now + REFRESH_TTL),
        )
        return OAuthToken(
            access_token=access,
            expires_in=ACCESS_TTL,
            scope=" ".join(scopes),
            refresh_token=refresh,
        )


def browser_zone(value: object) -> str:
    """The time zone a sign-in page read from the browser, when it is a known zone."""
    zone = str(value or "").strip()[:64]
    return zone if zone and store.zone_problem(zone) is None and store.zone(zone) else ""


class Devices:
    """The device flow (RFC 8628) on the server's own addresses.

    The program on a computer without a browser registers itself, asks
    `/device/authorize` for a short code, shows it, and asks `/device/token`
    until the learner confirms the code on `/device` (the page is in web.py).
    """

    def __init__(self, registry: Registry, settings: Settings, provider: Provider) -> None:
        self.registry = registry
        self.settings = settings
        self.provider = provider

    @staticmethod
    def _refuse(error: str, status: int = 400) -> JSONResponse:
        return JSONResponse({"error": error}, status_code=status, headers=NO_STORE)

    async def authorize(self, request: Request) -> Response:
        form = await request.form()
        client_id = str(form.get("client_id") or "")
        if not client_id or self.registry.client(client_id) is None:
            return self._refuse("invalid_client", 401)
        device_code, user_code = self.registry.start_device(client_id)
        return JSONResponse(
            {
                "device_code": device_code,
                "user_code": user_code,
                "verification_uri": f"{self.settings.url}/device",
                "verification_uri_complete": (
                    f"{self.settings.url}/device?{urlencode({'code': user_code})}"
                ),
                "expires_in": DEVICE_TTL,
                "interval": DEVICE_INTERVAL,
            },
            headers=NO_STORE,
        )

    async def token(self, request: Request) -> Response:
        form = await request.form()
        if form.get("grant_type") != DEVICE_GRANT:
            return self._refuse("unsupported_grant_type")
        client_id = str(form.get("client_id") or "")
        result = self.registry.poll_device(str(form.get("device_code") or ""), client_id)
        if result == "pending":
            return self._refuse("authorization_pending")
        if result == "slow_down":
            return self._refuse("slow_down")
        if result == "expired":
            return self._refuse("expired_token")
        if self.registry.account(result) is None:
            return self._refuse("access_denied")
        token = self.provider.issue(client_id, result, [SCOPE], uuid.uuid4().hex)
        return JSONResponse(token.model_dump(mode="json", exclude_none=True), headers=NO_STORE)


async def authorize(request: Request, provider: Provider, settings: Settings) -> Response:
    """`/authorize` of the SDK with two corrections.

    A refusal sent back to the application names the server too (`iss`, RFC 9207), as the
    metadata promises, and a person in a browser reads a page instead of a line of JSON when
    the application is not registered any more.
    """
    response = await AuthorizationHandler(provider).handle(request)
    target = response.headers.get("location")
    if target is None:
        if response.status_code >= 400 and "text/html" in request.headers.get("accept", ""):
            loc = pages.locale(request, secure=settings.secure, site=settings.url)
            return pages.respond(loc, pages.unknown_app(loc), response.status_code)
        return response
    if not target.startswith(f"{settings.url}/login?"):
        response.headers["location"] = construct_redirect_uri(target, iss=settings.url)
    return response


class Throttle:
    """Failed sign-ins within a quarter of an hour: from one address, from one address to one
    login, and to one login from everywhere, which is much higher, so a stranger's guesses do
    not keep the owner out."""

    WINDOW = 900.0
    PER_LOGIN = 10
    PER_ADDRESS = 30
    EVERYWHERE = 200

    def __init__(self) -> None:
        self._failures: dict[str, list[float]] = {}

    def _recent(self, key: str, now: float) -> list[float]:
        recent = [moment for moment in self._failures.get(key, []) if now - moment < self.WINDOW]
        if recent:
            self._failures[key] = recent
        else:
            self._failures.pop(key, None)
        return recent

    def blocked(self, address: str, login: str, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        limits = (self.PER_ADDRESS, self.PER_LOGIN, self.EVERYWHERE)
        keys = self._keys(address, login)
        return any(len(self._recent(key, now)) >= limits[at] for at, key in enumerate(keys))

    def fail(self, address: str, login: str, now: float | None = None) -> None:
        now = time.time() if now is None else now
        for key in self._keys(address, login):
            self._failures.setdefault(key, []).append(now)

    @staticmethod
    def _keys(address: str, login: str) -> tuple[str, str, str]:
        name = login.strip().lower()
        return f"address:{address}", f"pair:{address}|{name}", f"login:{name}"

    def sweep(self, now: float | None = None) -> None:
        """Forget the failures older than the window."""
        now = time.time() if now is None else now
        for key in list(self._failures):
            self._recent(key, now)


class SignIn:
    """`/login`: the page that signs the learner in and sends the chat application a code."""

    def __init__(
        self, registry: Registry, settings: Settings, throttle: Throttle | None = None
    ) -> None:
        self.registry = registry
        self.settings = settings
        self.throttle = throttle or Throttle()

    def _form(
        self,
        loc: pages.Locale,
        request_id: str,
        found: tuple[str, str],
        error: str | None = None,
        typed: pages.Typed | None = None,
    ) -> HTMLResponse:
        """The page of one sign-in; `found` is its application and the request it sent."""
        client_id, params = found
        # the address of this request, not the first one the application registered
        back = str(AuthorizationParams.model_validate_json(params).redirect_uri)
        host = urlsplit(back).hostname or ""
        info = self.registry.client(client_id)
        name = Client.model_validate_json(info).client_name if info else None
        page = pages.sign_in(
            loc.at(f"/login?request={quote(request_id)}"),
            request_id,
            name or host or client_id,
            host,
            self.settings.open_signup,
            error,
            typed or pages.Typed(),
            local=loopback(back),
            research=self.settings.research,
        )
        status = 429 if error == "throttled" else 400 if error else 200
        return pages.respond(loc, page, status)

    async def handle(self, request: Request) -> Response:
        loc = pages.locale(request, secure=self.settings.secure, site=self.settings.url)
        if request.method == "GET":
            request_id = request.query_params.get("request", "")
            found = self.registry.request(request_id) if request_id else None
            if found is None:
                return pages.respond(loc, pages.expired(loc), 400)
            return self._form(loc, request_id, found)
        form = await request.form()
        request_id = str(form.get("request") or "")
        found = self.registry.request(request_id) if request_id else None
        if found is None:
            return pages.respond(loc, pages.expired(loc), 400)
        client_id, params_json = found
        typed = pages.typed(form)
        login = typed.login
        password = str(form.get("password") or "")
        address = request.client.host if request.client else "unknown"
        if self.throttle.blocked(address, login):
            return self._form(loc, request_id, found, "throttled", typed)
        account: Account | None
        zone = browser_zone(form.get("tz"))
        if typed.tab == "signup":
            if password != str(form.get("password2") or ""):
                return self._form(loc, request_id, found, "password_mismatch", typed)
            try:
                account = await anyio.to_thread.run_sync(
                    self.registry.signup, login, password, typed.invite, self.settings.open_signup
                )
            except SignupError as exc:
                if exc.code == "bad_invite":
                    self.throttle.fail(address, login)
                return self._form(loc, request_id, found, exc.code, typed)
            self.registry.set_timezone(account.id, zone)
            self.registry.set_base(account.id, typed.base or loc.lang)
            if self.settings.research and typed.agreed:
                self.registry.set_research(account.id, True)
        else:
            account = await anyio.to_thread.run_sync(self.registry.verify, login, password)
            if account is None:
                self.throttle.fail(address, login)
                return self._form(loc, request_id, found, "wrong_credentials", typed)
            self.registry.set_timezone(account.id, zone, only_empty=True)
        if not self.registry.drop_request(request_id):
            return pages.respond(loc, pages.expired(loc), 400)
        params = AuthorizationParams.model_validate_json(params_json)
        code = AuthorizationCode(
            code=secrets.token_urlsafe(32),
            scopes=[SCOPE],
            expires_at=time.time() + CODE_TTL,
            client_id=client_id,
            code_challenge=params.code_challenge,
            redirect_uri=params.redirect_uri,
            redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
            resource=self.settings.resource,
            subject=account.id,
        )
        self.registry.save_code(code.code, code.model_dump_json(), code.expires_at)
        self.registry.use_client(client_id)
        target = construct_redirect_uri(
            str(params.redirect_uri), code=code.code, state=params.state, iss=self.settings.url
        )
        return RedirectResponse(target, status_code=303, headers={"Cache-Control": "no-store"})

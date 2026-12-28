"""The server: the MCP endpoint with VocabBot's tools, OAuth, the browser and /sync.

`/mcp` answers only with a valid access token; the token names the account, and
every tool (tools.py) works on that account's folder. `/sync` joins a learner's
folder linked to the account (`vocabbot login`), and web.py serves the session
page, the account page, password recovery and device codes.
"""

from __future__ import annotations

from mcp.server.apps import Apps, ResourceCsp
from mcp.server.auth.handlers.metadata import MetadataHandler, ProtectedResourceMetadataHandler
from mcp.server.auth.routes import build_metadata, cors_middleware
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.auth import ProtectedResourceMetadata
from mcp.types import Icon
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.routing import Route

from vocabbot import __version__
from vocabbot.server import guides, pages
from vocabbot.server.accounts import Registry
from vocabbot.server.config import SCOPE, Settings
from vocabbot.server.guard import Guard
from vocabbot.server.oauth import Devices, Provider, SignIn, Throttle, authorize
from vocabbot.server.service import Service
from vocabbot.server.tools import CARD, Tools, tools_of
from vocabbot.server.web import Web, sync_route

RECORDINGS = "https://upload.wikimedia.org"


def build(settings: Settings) -> Starlette:
    """The whole ASGI application of the server; every request passes guard.py first."""
    registry = Registry(settings.database)
    registry.purge()
    service = Service(settings, registry)
    provider = Provider(registry, settings)
    # strings, not URL objects: the models keep an issuer without a trailing slash, the
    # same string the sign-in returns as `iss`, and clients compare the two exactly
    auth = AuthSettings.model_validate(
        {
            "issuer_url": settings.url,
            "resource_server_url": settings.resource,
            "validate_token_resource": True,
            "required_scopes": [SCOPE],
            "client_registration_options": ClientRegistrationOptions(
                enabled=True, default_scopes=[SCOPE]
            ),
            "revocation_options": RevocationOptions(enabled=True),
            "service_documentation_url": settings.url + "/",
        }
    )
    apps = Apps()
    apps.add_html_resource(
        CARD,
        pages.card(),
        name="vocabbot-card",
        title=pages.card_title(),
        description="The session's card: the counter, the word with its recording, the question.",
        # the recordings come from Wikimedia Commons; nothing else leaves the frame
        csp=ResourceCsp(resource_domains=[RECORDINGS]),
        prefers_border=True,
    )
    server: MCPServer = MCPServer(
        name="vocabbot",
        title="VocabBot",
        instructions=guides.instructions(settings.url),
        website_url=settings.url,
        # the avatar the chat application may show beside the server's name
        icons=[Icon(src=f"{settings.url}{pages.ICON}", mime_type="image/png", sizes=["512x512"])],
        version=__version__,
        auth_server_provider=provider,
        auth=auth,
        extensions=[apps],
        tools=tools_of(Tools(service, registry)),
    )
    throttle = Throttle()
    sign_in = SignIn(registry, settings, throttle)
    resource_metadata = ProtectedResourceMetadata.model_validate(
        {
            "resource": settings.resource,
            "authorization_servers": [settings.url],
            "scopes_supported": [SCOPE],
            "resource_name": "VocabBot",
        }
    )

    def page_locale(request: Request) -> pages.Locale:
        return pages.locale(request, secure=settings.secure, site=settings.url)

    async def home(request: Request) -> Response:
        loc = page_locale(request)
        return pages.respond(loc, pages.home(loc, settings.resource))

    async def privacy(request: Request) -> Response:
        loc = page_locale(request)
        return pages.respond(loc, pages.privacy(loc, settings.research))

    async def health(request: Request) -> Response:
        return JSONResponse({"ok": True, "version": __version__})

    server.custom_route("/login", methods=["GET", "POST"])(sign_in.handle)
    server.custom_route("/", methods=["GET"])(home)
    server.custom_route("/privacy", methods=["GET"])(privacy)
    server.custom_route("/health", methods=["GET"])(health)
    typeface = pages.font()

    async def font(request: Request) -> Response:
        return Response(
            typeface,
            media_type="font/woff2",
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )

    server.custom_route(pages.FONT, methods=["GET"])(font)
    picture = pages.icon()

    async def icon(request: Request) -> Response:
        return Response(
            picture, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"}
        )

    # browsers and favicon services ask for /favicon.ico without reading the page
    server.custom_route(pages.ICON, methods=["GET"])(icon)
    server.custom_route("/favicon.ico", methods=["GET"])(icon)

    async def social(request: Request) -> Response:
        # /static/social-<lang>.png, the picture of a shared link
        return Response(
            pages.social(request.url.path.rsplit("-", 1)[-1][:2]),
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    # what crawlers read before the pages: the rules, the list of pages and a summary for models
    async def robots(request: Request) -> Response:
        return PlainTextResponse(
            pages.robots(settings.url), headers={"Cache-Control": "public, max-age=3600"}
        )

    async def sitemap(request: Request) -> Response:
        return Response(
            pages.sitemap(settings.url),
            media_type="application/xml",
            headers={"Cache-Control": "public, max-age=3600"},
        )

    async def llms(request: Request) -> Response:
        return Response(
            pages.llms(settings.url, settings.resource),
            media_type="text/markdown; charset=utf-8",
            headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"},
        )

    for lang in pages.LANGS:
        server.custom_route(pages.SOCIAL.format(lang=lang), methods=["GET"])(social)
    server.custom_route("/robots.txt", methods=["GET"])(robots)
    server.custom_route("/sitemap.xml", methods=["GET"])(sitemap)
    server.custom_route("/llms.txt", methods=["GET"])(llms)
    app = server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[settings.host, "127.0.0.1:*", "localhost:*", "[::1]:*"],
            allowed_origins=[
                settings.url,
                *(f"https://{host}" for host in settings.redirect_hosts),
                "http://127.0.0.1:*",
                "http://localhost:*",
            ],
        ),
        host="0.0.0.0",
    )
    # the authorization server's metadata also says that the sign-in returns `iss` (RFC 9207),
    # which lets ChatGPT use its stable redirect address
    metadata = build_metadata(
        auth.issuer_url,
        auth.service_documentation_url,
        auth.client_registration_options or ClientRegistrationOptions(),
        auth.revocation_options or RevocationOptions(),
    )
    metadata.authorization_response_iss_parameter_supported = True

    async def authorization(request: Request) -> Response:
        return await authorize(request, provider, settings)

    ours = {
        "/.well-known/oauth-authorization-server": Route(
            "/.well-known/oauth-authorization-server",
            endpoint=cors_middleware(MetadataHandler(metadata).handle, ["GET", "OPTIONS"]),
            methods=["GET", "OPTIONS"],
        ),
        "/authorize": Route("/authorize", endpoint=authorization, methods=["GET", "POST"]),
    }
    for index, route in enumerate(app.router.routes):
        if isinstance(route, Route) and route.path in ours:
            app.router.routes[index] = ours.pop(route.path)
    if ours:
        raise RuntimeError(f"the SDK no longer serves {', '.join(ours)}")
    # clients that look for the resource metadata at the root find the same document
    app.router.routes.append(
        Route(
            "/.well-known/oauth-protected-resource",
            endpoint=cors_middleware(
                ProtectedResourceMetadataHandler(resource_metadata).handle, ["GET", "OPTIONS"]
            ),
            methods=["GET", "OPTIONS"],
        )
    )
    # the browser (the session page, the account, recovery, device codes) and the folders
    web = Web(registry, settings, service, Devices(registry, settings, provider), throttle)
    app.router.routes.extend(web.routes())
    app.router.routes.append(sync_route(registry, settings, service, provider))
    app.state.web = web

    async def missing(request: Request, exc: Exception) -> Response:
        """An address the server does not have: a page for a person, a line for a program."""
        if "text/html" not in request.headers.get("accept", ""):
            return JSONResponse({"error": "not_found"}, status_code=404)
        loc = page_locale(request)
        return pages.respond(loc, pages.not_found(loc), 404)

    app.add_exception_handler(404, missing)

    def clean() -> None:
        registry.purge()
        throttle.sweep()
        web.recovery.sweep()

    app.add_middleware(Guard, clean=clean, secure=settings.secure)
    return app

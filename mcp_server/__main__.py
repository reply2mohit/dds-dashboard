"""Entry point.

  stdio (Claude Desktop):  DDS_MCP_TOKEN=<token> python -m mcp_server
  HTTP  (remote):          python -m mcp_server --transport http --host 0.0.0.0 --port 8090
                           clients send  Authorization: Bearer <token>
"""
import argparse
import os
import sys

from . import tokens


class BearerAuth:
    """ASGI middleware: every HTTP request must carry a valid bearer token."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = {k.lower(): v for k, v in scope["headers"]}
            auth = headers.get(b"authorization", b"").decode()
            if not (auth.lower().startswith("bearer ") and tokens.verify(auth[7:]) is not None):
                body = b'{"error":"unauthorized"}'
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json"),
                                        (b"www-authenticate", b"Bearer"),
                                        (b"content-length", str(len(body)).encode())]})
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)


def main() -> int:
    p = argparse.ArgumentParser(prog="python -m mcp_server")
    p.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8090)
    args = p.parse_args()

    from .server import mcp

    if args.transport == "stdio":
        # No HTTP headers over stdio, so the token comes from the environment, checked once at startup.
        if tokens.verify(os.environ.get("DDS_MCP_TOKEN", "")) is None:
            print("DDS MCP: missing or invalid DDS_MCP_TOKEN. "
                  "Create a key in the web portal (/account) or with: python -m mcp_server.tokens create --email you@x.com", file=sys.stderr)
            return 1
        mcp.run(transport="stdio")
    else:
        import uvicorn
        mcp.settings.host, mcp.settings.port = args.host, args.port
        uvicorn.run(BearerAuth(mcp.streamable_http_app()), host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Expose only the buyer verification form to a phone on the local network."""

import argparse
from typing import Annotated

from fastapi import FastAPI, HTTPException, Path, Request, Response
import httpx
import uvicorn

from backend.app.presentation_link import PAGE_HEADERS, TOKEN_PATTERN, local_ip


def relay(api_port):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.api_route("/presentation/verify/{token}", methods=["GET", "POST"])
    async def verify(token: Annotated[str, Path(pattern=TOKEN_PATTERN)], request: Request):
        body = None
        headers = {}
        if request.method == "POST":
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > 32:
                    raise HTTPException(413, "Phone reply is too large")
                body.extend(chunk)
            if body not in (b"choice=confirm", b"choice=cancel"):
                raise HTTPException(422, "Select Confirm or Cancel")
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=8) as client:
                upstream = await client.request(
                    request.method, f"http://127.0.0.1:{api_port}/presentation/verify/{token}",
                    content=bytes(body) if body is not None else None, headers=headers,
                )
        except httpx.HTTPError:
            raise HTTPException(502, "COD-Guard is unavailable on the presentation laptop") from None
        return Response(upstream.content, status_code=upstream.status_code,
                        headers=PAGE_HEADERS | {"Content-Type": upstream.headers.get("content-type", "text/plain")})

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", type=local_ip, required=True)
    parser.add_argument("--port", type=int, default=8011)
    parser.add_argument("--api-port", type=int, default=8000)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or not 1 <= args.api_port <= 65535:
        parser.error("Supply valid relay and API ports")
    uvicorn.run(relay(args.api_port), host=args.bind, port=args.port, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()

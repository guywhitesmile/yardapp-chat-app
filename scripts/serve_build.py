"""Serves a production build locally (http://localhost:<port>) with /api passed to the preview backend, for startup benchmarks.
  python scripts/serve_build.py <build_dir> <port>
"""
import sys
import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, Response
from pathlib import Path

ROOT, PORT = Path(sys.argv[1]), int(sys.argv[2])
app = FastAPI()
client = httpx.AsyncClient(base_url="http://localhost:8001", timeout=60)


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def proxy(path: str, request: Request):
    r = await client.request(request.method, f"/api/{path}", params=request.query_params, content=await request.body(),
                             headers={k: v for k, v in request.headers.items() if k.lower() not in ("host", "content-length")})
    return Response(r.content, r.status_code, {k: v for k, v in r.headers.items() if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")})


@app.get("/{path:path}")
async def static(path: str):
    f = ROOT / path
    if path and f.is_file():
        return FileResponse(f, headers={"Cache-Control": "no-cache"} if path in ("sw.js", "index.html") else {})
    return FileResponse(ROOT / "index.html", headers={"Cache-Control": "no-cache"})

uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning")

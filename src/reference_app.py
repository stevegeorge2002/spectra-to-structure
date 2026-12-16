"""Serve the Spectra to Structure reference-library app on localhost."""

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from .genai import build_rerank_prompt
    from .model_provider import ModelProvider, ModelProviderError
    from .reference_search import ReferenceSearch, parse_library
else:
    from genai import build_rerank_prompt
    from model_provider import ModelProvider, ModelProviderError
    from reference_search import ReferenceSearch, parse_library


ROOT = Path(__file__).resolve().parents[1]
MAX_REQUEST_BYTES = 16 * 1024 * 1024
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


class ReferenceAppServer(ThreadingHTTPServer):
    def __init__(self, address, library_path=None):
        self.demo_library = json.loads((ROOT / "examples/reference_demo.json").read_text(encoding="utf-8"))
        self.demo_query = json.loads((ROOT / "examples/query_demo.json").read_text(encoding="utf-8"))
        self.using_demo_library = library_path is None
        library = self.demo_library if self.using_demo_library else json.loads(
            library_path.read_text(encoding="utf-8-sig")
        )
        self.references = parse_library(library)
        self.model_provider = ModelProvider()
        super().__init__(address, ReferenceAppHandler)

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(15)
        return sock, address


class ReferenceAppHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # The app does not log request paths or submitted spectra.
        pass

    def respond(self, status, data, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def json_response(self, status, payload):
        data = json.dumps(payload, allow_nan=False).encode("utf-8")
        self.respond(status, data, "application/json; charset=utf-8")

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/demo":
            self.json_response(HTTPStatus.OK, {
                "query": self.server.demo_query,
                "library": self.server.demo_library,
                "example": True,
            })
        elif path == "/api/model/status":
            self.json_response(HTTPStatus.OK, self.server.model_provider.status())
        elif path == "/api/health":
            self.json_response(HTTPStatus.OK, {
                "status": "ok",
                "library_size": len(self.server.references),
                "example": self.server.using_demo_library,
            })
        elif path in STATIC_FILES:
            name, content_type = STATIC_FILES[path]
            self.respond(HTTPStatus.OK, (ROOT / "web" / name).read_bytes(), content_type)
        else:
            self.json_response(HTTPStatus.NOT_FOUND, {"error": "Route not found."})

    def do_POST(self):
        path = urlsplit(self.path).path
        if path not in ("/api/search", "/api/rerank-prompt", "/api/model/rerank"):
            self.json_response(HTTPStatus.NOT_FOUND, {"error": "Route not found."})
            return
        if self.headers.get_content_type() != "application/json":
            self.json_response(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Send application/json."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length < 1:
            self.json_response(HTTPStatus.BAD_REQUEST, {"error": "Request body is empty or invalid."})
            return
        if length > MAX_REQUEST_BYTES:
            self.json_response(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Request exceeds 16 MiB."})
            return
        try:
            payload = json.loads(self.rfile.read(length))
            if path == "/api/model/rerank":
                if not isinstance(payload, dict) or payload.get("consent_to_model") is not True:
                    self.json_response(HTTPStatus.FORBIDDEN, {
                        "error": "Explicit consent_to_model: true is required."
                    })
                    return
                if not self.server.model_provider.enabled:
                    self.json_response(HTTPStatus.SERVICE_UNAVAILABLE, {
                        "error": "Model reranking is not configured."
                    })
                    return
                search_payload = dict(payload)
                del search_payload["consent_to_model"]
                result = self.search(search_payload)
                candidates = result["candidates"]
                ranking = []
                if candidates:
                    prompt = build_rerank_prompt(payload["query"], candidates)
                    ranking = self.server.model_provider.rerank(
                        prompt,
                        [candidate["id"] for candidate in candidates],
                    )
                result = {"ranking": ranking, "candidate_count": len(candidates)}
            else:
                result = self.search(payload)
            if path == "/api/rerank-prompt":
                result = {
                    "prompt": build_rerank_prompt(payload["query"], result["candidates"]),
                    "candidate_count": len(result["candidates"]),
                }
        except ModelProviderError as error:
            self.json_response(error.status, {"error": str(error)})
            return
        except (ValueError, TypeError, OverflowError) as error:
            self.json_response(HTTPStatus.BAD_REQUEST, {"error": str(error)})
            return
        except TimeoutError:
            self.json_response(HTTPStatus.REQUEST_TIMEOUT, {"error": "Reading the request timed out."})
            return
        self.json_response(HTTPStatus.OK, result)

    def search(self, payload):
        if not isinstance(payload, dict) or not isinstance(payload.get("query"), dict):
            raise ValueError("Provide a query object with precursor_mz and peaks.")
        allowed = {"query", "library", "mass_tolerance_ppm", "fragment_tolerance_da", "limit", "use_demo_library"}
        if payload.keys() - allowed:
            raise ValueError("Search request contains an unrecognized field.")
        query = payload["query"]
        if query.keys() - {"precursor_mz", "peaks"}:
            raise ValueError("The query accepts only precursor_mz and peaks.")
        demo = payload.get("use_demo_library", False)
        if not isinstance(demo, bool) or (demo and "library" in payload):
            raise ValueError("Choose one reference library.")
        if demo:
            references = parse_library(self.server.demo_library)
            example = True
        elif "library" in payload:
            references = parse_library(payload["library"])
            example = payload["library"] == self.server.demo_library
        else:
            references = self.server.references
            example = self.server.using_demo_library
        parameters = dict(query)
        for api_name, engine_name in (
            ("mass_tolerance_ppm", "precursor_tolerance_ppm"),
            ("fragment_tolerance_da", "fragment_tolerance_da"),
            ("limit", "limit"),
        ):
            if api_name in payload:
                parameters[engine_name] = payload[api_name]
        result = ReferenceSearch(references).search(parameters)
        return {
            "candidates": result["matches"],
            "library_size": len(references),
            "mass_window_matches": result["candidate_count"],
            "example": example,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--library", type=Path, help="default reference library JSON")
    args = parser.parse_args()
    try:
        server = ReferenceAppServer(("127.0.0.1", args.port), args.library)
    except (OSError, ValueError, OverflowError) as error:
        parser.error(str(error))
    with server:
        print(f"Spectra to Structure is running at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

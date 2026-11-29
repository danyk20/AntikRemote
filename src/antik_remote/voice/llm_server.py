"""Local HTTP service for the Gemma command model.

Run it from the environment that has llama-cpp-python (the default is in .antik-remote/tools, see config.py),
from the project folder:
  <llm-python> -m antik_voice.llm_server --port 8790
It listens on 127.0.0.1 only and answers POST /generate with {"prompt": ...} -> {"text": ...}.
"""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from antik_remote.config import LLM_PORT, url_for
from antik_remote.voice.llm_backend import DEFAULT_MODEL, LlamaCppBackend


def make_handler(backend):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path != "/generate":
                self.send_error(404)
                return
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            text = backend.generate(str(body.get("prompt", "")))
            payload = json.dumps({"text": text}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format, *args):
            return

    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--port", type=int, default=LLM_PORT)
    args = parser.parse_args()
    backend = LlamaCppBackend(args.model)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(backend))
    print(f"llm server on {url_for(args.port)}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()

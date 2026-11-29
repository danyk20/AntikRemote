"""llama.cpp backend for the LLM fallback.

llama-cpp-python is not a project dependency: it is built separately on the iMac (CPU only, see the plan).
The import is lazy, so the rest of the project runs without it.
"""

from pathlib import Path

from antik_remote.config import LLM_URL
from antik_remote.paths import DATA_DIR

DEFAULT_MODEL = DATA_DIR / "models/gemma-4-E4B-it-UD-Q2_K_XL.gguf"


class LlamaCppBackend:
    def __init__(self, model_path: Path = DEFAULT_MODEL, threads: int = 4, context: int = 1024):
        from llama_cpp import Llama

        self._llm = Llama(model_path=str(model_path), n_ctx=context, n_threads=threads, verbose=False)

    def generate(self, prompt: str) -> str:
        response = self._llm.create_chat_completion(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=80,
            temperature=0,
            response_format={"type": "json_object"},
        )
        return response["choices"][0]["message"]["content"] or ""


class RemoteBackend:
    """Client for llm_server.py, which runs the model in its own environment. Keeps the voice app free of llama-cpp."""

    def __init__(self, url: str = LLM_URL, timeout: float = 60.0):
        self.url = url.rstrip("/") + "/generate"
        self.timeout = timeout

    def generate(self, prompt: str) -> str:
        import json
        import urllib.request

        request = urllib.request.Request(
            self.url, data=json.dumps({"prompt": prompt}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return json.loads(response.read())["text"]

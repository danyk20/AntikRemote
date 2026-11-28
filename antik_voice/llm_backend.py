"""llama.cpp backend for the LLM fallback.

llama-cpp-python is not a project dependency: it is built separately on the iMac (CPU only, see the plan).
The import is lazy, so the rest of the project runs without it.
"""

from pathlib import Path

DEFAULT_MODEL = Path(".antik-remote/models/gemma-4-E4B-it-UD-Q2_K_XL.gguf")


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

# Third-party notices

The project itself is licensed under the MIT License (see `LICENSE`).

ANTIK Remote uses the components below. Each keeps its own license. The full list of Python packages is in `uv.lock`.

## Speech and command models

| Component | Use | License | Source |
| --- | --- | --- | --- |
| Canary 1B v2 (NVIDIA) | Multilingual speech recognition | CC-BY-4.0 | [nvidia/canary-1b-v2](https://huggingface.co/nvidia/canary-1b-v2) |
| canary-1b-v2 GGUF conversion (handy-computer) | English-tuned speech model, `canary-1b-v2-F16.gguf` | CC-BY-4.0 | [handy-computer/canary-1b-v2-gguf](https://huggingface.co/handy-computer/canary-1b-v2-gguf) |
| Canary 1B v2 Slovak fine-tune (KInIT) | Slovak speech model, converted to GGUF locally | CC-BY-4.0 | [kinit/canary-1b-v2-sk](https://huggingface.co/kinit/canary-1b-v2-sk) |
| Gemma 4 E4B (Google), GGUF by Unsloth | Command model, `gemma-4-E4B-it-UD-Q2_K_XL.gguf` | Apache-2.0 (as listed on the Hugging Face repository) | [unsloth/gemma-4-E4B-it-GGUF](https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF) |
| openWakeWord (Apache-2.0) and its model format | Wake-word detection, the "Antik" model is trained for this project | Apache-2.0 | [dscripka/openWakeWord](https://github.com/dscripka/openWakeWord) |

Canary attribution: "Canary 1B v2 by NVIDIA, licensed under CC-BY-4.0." The Slovak fine-tune is by KInIT, also CC-BY-4.0.

## Native tools

| Component | License | Source |
| --- | --- | --- |
| transcribe.cpp (builds `transcribe-cli`) | MIT | [handy-computer/transcribe.cpp](https://github.com/handy-computer/transcribe.cpp) |
| llama.cpp, via llama-cpp-python 0.3.38 | MIT | [ggml-org/llama.cpp](https://github.com/ggml-org/llama.cpp) |
| ONNX Runtime 1.19.2 | MIT | [microsoft/onnxruntime](https://github.com/microsoft/onnxruntime) |

## Python libraries

Key libraries: FastAPI, Uvicorn, httpx, MCP, NumPy, sounddevice, Playwright 1.48.0, Selenium, openWakeWord 0.6.0. Their licenses are in the packages themselves, and `uv.lock` pins the exact versions.

## ANTIK

ANTIK WebTV is a service of its owner. This project is not affiliated with ANTIK and does not include its content. Check ANTIK's terms of use before you use the automation.

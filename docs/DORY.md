# Dory 2.0 at home

NVIDIA-Nemotron-Labs-Dory2.0-4B in full weights (BF16, 8.2 GB) as a storyteller of ValarRP (decision 356). It runs on your
own computer; the Synology only asks it over the home network.

**State on 2026-12-26: not good enough to tell the game.** One full turn in each language, two loops, without long thinking, on
a processor: both replies had the right form; the German was unintelligible, the English copied a description out of the prompt
and missed the question. Four loops and long thinking were not tried. Tested: the download with its checksum, the branch
built by hand on Linux without a graphics card, the start through the script, the chat page. Not tested: the script's own
build, a graphics card and its speed, WSL2, a Mac, a second model.

## What it needs

- A computer with an NVIDIA card (16 GB is enough: 8.2 GB of weights, the rest for the context) under Linux, or under Windows
  with WSL2; or a Mac with Apple Silicon.
- `git`, `cmake`, a C++ compiler, and on NVIDIA the CUDA toolkit.
- The released llama.cpp, vLLM, Ollama and LM Studio (Bionic) cannot load Dory 2.0 yet. `tools/dory.sh` builds the branch
  that NVIDIA's model card names, at the commit it names. This is code of a third party (`shan18/llama.cpp`), not a release of
  the llama.cpp project. Whoever does not want that waits for
  [ggml-org/llama.cpp#32766](https://github.com/ggml-org/llama.cpp/pull/32766).

## Steps

1. On the computer: `bash tools/dory.sh`. It fetches the weights, builds the server and starts it on port 8080.
2. In ValarRP under Settings, "Model at home": enter `http://<address of the computer>:8080/v1` and save. The page checks it.
3. Under Rotation choose `dory` for a slot. The other slots take over when the computer is off.

The server brings its own chat page: `http://localhost:8080` in the browser of that computer. Other models as GGUF files,
NVIDIA's or anyone's, go into `~/dory/models`; after a restart of the server the chat page offers them, and in ValarRP
"Load models" puts them into the rotation. One model is in memory at a time.

Under WSL2 the Synology only gets through with mirrored networking (`networkingMode=mirrored` in `.wslconfig`) and port 8080
open in the Windows firewall for the home network.

The server answers everyone in the home network. `DORY_KEY=<secret of 8 or more characters> bash tools/dory.sh` asks for a key;
enter the same under Settings, Keys. Never open the port to the internet.

## Dials

| Variable | Default | Meaning |
|---|---|---|
| `DORY_LOOPS` | 2 | 1 to 4 passes through the shared layers; more is more careful and slower. Fixed at the start: llama.cpp cannot change it per request |
| `DORY_CACHE` | per_loop | `last_loop` keeps one cache for all passes: less memory, nearly as accurate |
| `DORY_CONTEXT` | 32768 | Tokens of context; a turn needs about 10,000 |
| `DORY_HOST`, `DORY_PORT` | 0.0.0.0, 8080 | Where the server listens |
| `DORY_DIR` | `~/dory` | Where weights and server lie |

ValarRP asks without the model's long thinking (`enable_thinking: false`), with temperature 1.0 and top_p 0.95 as NVIDIA advises.

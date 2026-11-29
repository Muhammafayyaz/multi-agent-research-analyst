# LLM Provider Guide

Multi-Agent Research Analyst supports **four LLM providers** out of the box.
Switch providers by changing `LLM_PROVIDER` in your `.env` file — no code changes required.

---

## Provider Comparison

| Provider | Cost | Internet needed? | Privacy | Speed | Best for |
|---|---|---|---|---|---|
| **OpenAI** | Pay-per-token | Yes | Shared | Fast | Production quality, default |
| **OpenAI-Compatible** | Varies | Yes | Shared | Very fast (Groq) | Cheap / fast alternatives |
| **Ollama** | Free | No | 100% local | Varies by hardware | Offline / privacy-first |
| **Google Gemini** | Pay-per-token | Yes | Shared | Fast | Long-context, multimodal |

---

## 1. OpenAI (default)

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...
MODEL_NAME=gpt-4o
FALLBACK_MODEL=gpt-4o-mini
```

**Fallback chain:** `gpt-4o` → `gpt-4o-mini` → `claude-3-5-haiku-latest` (if Anthropic key set)

Get your key → https://platform.openai.com/api-keys

---

## 2. OpenAI-Compatible Endpoints

Any provider that speaks the OpenAI REST API can be used here.

```env
LLM_PROVIDER=openai_compatible
OPENAI_COMPATIBLE_BASE_URL=https://api.groq.com/openai/v1
OPENAI_COMPATIBLE_API_KEY=gsk_...
OPENAI_COMPATIBLE_MODEL=llama3-8b-8192
```

### Supported Providers

#### Groq — fastest inference
```env
OPENAI_COMPATIBLE_BASE_URL=https://api.groq.com/openai/v1
OPENAI_COMPATIBLE_API_KEY=gsk_...
OPENAI_COMPATIBLE_MODEL=llama3-8b-8192       # or llama3-70b-8192, mixtral-8x7b-32768
```
Sign up → https://console.groq.com

#### Together AI
```env
OPENAI_COMPATIBLE_BASE_URL=https://api.together.xyz/v1
OPENAI_COMPATIBLE_API_KEY=...
OPENAI_COMPATIBLE_MODEL=meta-llama/Llama-3-8b-chat-hf
```
Sign up → https://api.together.ai

#### DeepSeek
```env
OPENAI_COMPATIBLE_BASE_URL=https://api.deepseek.com/v1
OPENAI_COMPATIBLE_API_KEY=sk-...
OPENAI_COMPATIBLE_MODEL=deepseek-chat
```
Sign up → https://platform.deepseek.com

#### LM Studio (fully local)
```env
OPENAI_COMPATIBLE_BASE_URL=http://localhost:1234/v1
OPENAI_COMPATIBLE_API_KEY=lm-studio     # any non-empty string
OPENAI_COMPATIBLE_MODEL=<your-model-name-shown-in-LM-Studio>
```
Download → https://lmstudio.ai

#### Mistral AI
```env
OPENAI_COMPATIBLE_BASE_URL=https://api.mistral.ai/v1
OPENAI_COMPATIBLE_API_KEY=...
OPENAI_COMPATIBLE_MODEL=mistral-small-latest
```

---

## 3. Ollama (local, free)

Ollama runs LLMs completely on your machine — **no API key, no internet required**.

### Installation

```bash
# macOS / Linux
curl -fsSL https://ollama.com/install.sh | sh

# Windows
# Download installer from https://ollama.com/download
```

### Pull a model

```bash
ollama pull llama3.2          # 2 GB — good general-purpose model
ollama pull mistral           # 4 GB — strong instruction following
ollama pull phi3              # 2 GB — small but capable
ollama pull gemma2:9b         # 5 GB — Google Gemma 2
ollama pull qwen2.5:7b        # 4 GB — Qwen 2.5

# List available models
ollama list
```

### Configure

```env
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3.2
```

### Run with Ollama

```bash
# Start Ollama (runs as background service on most systems)
ollama serve

# Then start the research API
make run-api
# Or: uvicorn api.main:create_app --factory --host 0.0.0.0 --port 8000
```

> **Tip:** Research quality depends heavily on the model. For best results use a 7B+ parameter model.
> `llama3.2` (3B) is fast but may produce shorter reports. `llama3.1:8b` is a good balance.

---

## 4. Google Gemini

```env
LLM_PROVIDER=gemini
GOOGLE_API_KEY=AIza...
GEMINI_MODEL=gemini-2.0-flash
```

### Available Models

| Model | Context | Best for |
|---|---|---|
| `gemini-2.0-flash` | 1M tokens | Speed + cost (default) |
| `gemini-1.5-pro` | 2M tokens | Long research docs |
| `gemini-1.5-flash` | 1M tokens | Low-cost tasks |

### Setup

1. Go to [Google AI Studio](https://aistudio.google.com/app/apikey)
2. Create an API key
3. Install the extra dependency: `pip install langchain-google-genai`
4. Set `LLM_PROVIDER=gemini` and `GOOGLE_API_KEY` in your `.env`

---

## Fallback Chain Logic

When the primary provider's model call fails, the system automatically tries (in order):

1. **Primary provider** model (e.g., `llama3-8b-8192` on Groq)
2. **OpenAI gpt-4o-mini** — if `OPENAI_API_KEY` is set
3. **Anthropic claude-3-5-haiku-latest** — if `ANTHROPIC_API_KEY` is set

This means you get **graceful degradation** even when using non-OpenAI providers.
If none succeed, the job fails with a clear error message.

---

## Combining Providers

You can configure **multiple providers** simultaneously and use OpenAI/Anthropic as the safety net:

```env
# Primary: Groq (fast + cheap)
LLM_PROVIDER=openai_compatible
OPENAI_COMPATIBLE_BASE_URL=https://api.groq.com/openai/v1
OPENAI_COMPATIBLE_API_KEY=gsk_...
OPENAI_COMPATIBLE_MODEL=llama3-70b-8192

# Safety net fallbacks
OPENAI_API_KEY=sk-...            # used as fallback if Groq fails
ANTHROPIC_API_KEY=sk-ant-...    # tertiary fallback
```

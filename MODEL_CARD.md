# Model Card — Multi-Agent Research Analyst

## Model Overview

| Property | Value |
|---|---|
| **System Name** | Multi-Agent Research Analyst |
| **Version** | 1.0.0 |
| **Architecture** | LangGraph `StateGraph` with 4 LLM-powered nodes |
| **Primary Model** | `gpt-4o` (OpenAI) |
| **Secondary Fallback** | `gpt-4o-mini` (OpenAI) |
| **Tertiary Fallback** | `claude-3-5-haiku-latest` (Anthropic, optional) |
| **Retrieval Tool** | Firecrawl (`/search`, `/scrape`) |
| **Observability** | Langfuse (trace_id = job_id) |

## Intended Use

- **Primary use case:** Automated, evidence-grounded research reports on user-defined topics.
- **Supported domains:** General knowledge, technology, healthcare, finance, policy (bounded by what Firecrawl can retrieve).
- **Not intended for:** Real-time trading decisions, medical diagnosis, legal advice, or any high-stakes domain requiring professional human review.

## Token Budget & Costs

| Run Profile | Approx. Tokens | Approx. Cost (gpt-4o) |
|---|---|---|
| Minimal (1 iteration, 3 sources) | ~8,000 | ~\$0.04 |
| Standard (2 iterations, 15 sources) | ~25,000 | ~\$0.13 |
| Deep (5 iterations, 25 sources) | ~50,000 (budget cap) | ~\$0.25 |

> Costs are estimates and vary with topic verbosity, source length, and model pricing changes.

## Limitations

- **Source quality:** Report quality is bounded by Firecrawl's retrieval; paywalled, dynamically rendered, or non-public pages may not be scraped.
- **Hallucination:** The Critic cross-references claims against scraped content, but the LLM can still produce plausible-sounding unsupported text.
- **Language:** Prompts and report templates are in English; non-English topics may yield degraded results.
- **Recency:** The LLM's training cut-off applies to synthesised knowledge; Firecrawl provides recency for scraped facts.

## Bias & Fairness

Web sources retrieved by Firecrawl reflect the biases present on the public web. The Critic prompt explicitly flags contradictions and unsupported claims, but does not audit source diversity or ideological balance.

## Evaluation

Coverage and correctness are tracked via `confidence_score` (0–100, assigned by the Critic LLM) and Langfuse token-usage traces. No formal human-eval benchmark has been run on v1.0.0.

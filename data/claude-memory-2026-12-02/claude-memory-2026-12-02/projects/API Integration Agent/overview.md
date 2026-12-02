---
name: "overview"
description: "Purpose, architecture, current state, and tooling for the autonomous Stripe API integration agent — read first"
---

- Mazeen is building an Autonomous API Integration Agent — a developer tool that accepts natural language requests and returns verified, working API integration code
- MVP targets the Stripe API
- Core value proposition is end-to-end automation: understand intent → retrieve relevant docs → generate code → execute in sandbox → self-correct → return working output
- Mazeen prefers a concise, no-fluff ("caveman mode") communication style

## Current state
- RAG retrieval pipeline is built and confirmed working at high accuracy: 19/20 on the eval set, with the identified gap subsequently fixed via conditional query rewriting
- Stripe docs ingested, rechunked, and stored in Pinecone index `stripe-docs-768` (768-dim)
- Final index is ~681 vectors: 594 per-endpoint OpenAPI spec chunks plus ~87 markdown chunks
- Embedding model is `models/gemini-embedding-2` with `output_dimensionality=768`, which must match across ingestion and retrieval
- LLM is `gemini-3.7-flash` on the free tier, with a hard cap of 20 RPD on that model
- Confirmed-working script `stripe_rag_agent.py` is the main RAG pipeline, containing `retrieve_docs()`, `rewrite_query()` with conditional auto-trigger, and `ask()`
- Confirmed-working script `rechunk_openapi_spec.py` does per-endpoint OpenAPI chunking with SHA256 IDs, resumable via `rechunk_checkpoint.json`
- Other confirmed-working scripts: `diagnose_retrieval.py`, `run_eval.py`, `eval_questions.json`, `eval_results.md`
- Utility scripts: `check_raw_metadata.py`, `check_duplicates.py`, `delete_spec_chunks.py`
- Built and working: codegen layer (structured md output), static check (pyflakes), sandbox (`sandbox.py`, separate `.sandbox_venv`), self-correction loop (`agent_loop.py`, max 3 attempts), multi-step retrieval (`multi_query.py`)
- LLM now `gemini-3.8-flash` (new key can't use 2.5-flash)
- Pipeline components not yet built: standalone FastAPI retrieval API and frontend
- Done 2026-10-20: Flask sandbox support (signed-webhook check), widened multi-step gate, prompt rules 1/4/7 (top-level stripe exceptions, no bare except fallback), repair path proven via `force_repair.py` (VERIFIED, repairs 1)
- 2026-10-25: 20-task agent eval (`run_agent_eval.py`) done: 19/20 verified, 8 full PASS, 11 shape-only, Q17 was INCONCLUSIVE until the sandbox classifier fix, then repaired for real (VERIFIED, repairs 1)
- Remaining: SDK attribute-path validator (unreachable calls after placeholder IDs, e.g. Q14/Q16), signed webhook events per event-type literal, 20-question eval with pass-rate table, intent check, FastAPI retrieval API, frontend, README with diagram and demo; optional Docker sandbox, second API

## Tools & resources
- Vector DB: Pinecone (`stripe-docs-768`)
- Embeddings: Google Generative AI (`models/gemini-embedding-2`)
- Frameworks: LangChain — `MarkdownHeaderTextSplitter`, `RecursiveCharacterTextSplitter`, `GoogleGenerativeAIEmbeddings`
- Data sources: Stripe markdown docs plus `stripe_spec.json` (OpenAPI spec)

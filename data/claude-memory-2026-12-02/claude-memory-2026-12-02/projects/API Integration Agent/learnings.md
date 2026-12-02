---
name: "learnings"
description: "Hard-won retrieval-pipeline lessons and the development patterns that produced them — read before changing chunking, retrieval, or ingestion"
---

- Embedding model mismatch is silent and catastrophic — ingestion and retrieval must use identical models; mismatches produce plausible-looking but garbage results
- Raw JSON chunking is harmful — chunking `stripe_spec.json` as plain text produces meaningless mid-JSON fragments; per-endpoint semantic chunking is the correct approach
- MMR hurts on small corpora — with ~681 vectors, MMR (`lambda_mult=0.5`) reduced precision; plain similarity search outperforms it at this scale
- Conditional query rewriting is the right pattern — only trigger LLM rewrite when initial retrieval lacks `api_reference` type chunks, avoiding unnecessary API calls on already-correct queries
- System prompt rigidity kills usefulness — refusing to answer when no single chunk contains a verbatim complete answer is too conservative; cross-chunk synthesis should be allowed
- Resumable ingestion is essential under quota constraints — checkpoint files plus batched embedding with sleep intervals are necessary under tight RPD/RPM limits

## Approach & patterns
- Iterative diagnosis before rewriting: raw metadata inspection, retrieval scoring, and targeted eval sets used to isolate bugs precisely
- Deterministic chunk IDs (SHA256) to enable safe re-ingestion without duplication
- Eval-driven development: a 20-question eval set as ground truth for pipeline quality
- Metadata-aware retrieval: chunk `type` field (`api_reference` vs. markdown) used for conditional routing logic

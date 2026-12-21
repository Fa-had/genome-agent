# rag/

Paper retrieval and ranking (decision in T-18):

- No embedding model for now (8 GB RAM).
- Papers are ordered by PubMed relevance plus a simple deterministic score: gene or rsID in title/abstract, newer first.
- A free-LLM rerank can be added later if needed; the LLM budget is kept for the explain step.

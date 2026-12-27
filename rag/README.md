# rag/

Paper retrieval and ranking (decision in T-18):

- No embedding model for now (8 GB RAM).
- Papers are sorted only by a simple deterministic score (agents/literature_agent.py), then by PMID. The order returned by PubMed or Europe PMC is not used.
- Score (0-1): gene, rsID or HGVS in the title or abstract (title counts more), plus a small bonus for newer papers. Papers with no match are not saved.
- A free-LLM rerank can be added later if needed; the LLM budget is kept for the explain step.

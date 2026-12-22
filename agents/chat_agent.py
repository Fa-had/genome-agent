"""Chat agent (T-29), part 1: read-only tools that fetch one job's data. No LLM calls yet."""

import uuid

from psycopg import Connection

from agents.explain import MAX_ABSTRACT, MAX_FIELD, MAX_PAPERS, _clean
from bio.keys import normalize_chrom

MAX_VARIANTS = 10
MAX_CLAIMS = 5
MAX_CLAIM_BYTES = 600

# Every query starts from the job AND its owner, so another user's job simply has no rows.
_JOB_VARIANTS = "FROM jobs j JOIN variants v ON v.job_id = j.id "
_OWNED = "WHERE j.id = %s AND j.user_id = %s "


class ChatTools:
    """The data one user may ask about in one job.

    The job and user come from the logged-in request and are fixed here: no tool takes them as an
    argument, so neither a question nor an LLM answer can point a tool at another job. An unknown
    job and another user's job look the same: empty results.
    """

    def __init__(self, conn: Connection, job_id: uuid.UUID, user_id: uuid.UUID):
        self._conn = conn
        self._owner = (job_id, user_id)

    def find_variants(
        self,
        *,
        gene: str | None = None,
        chrom: str | None = None,
        pos: int | None = None,
        rank: int | None = None,
        limit: int = MAX_VARIANTS,
    ) -> list[dict]:
        """Variants that passed QC and match every given filter, best rank first."""
        where, args = "", [*self._owner]
        for condition, value in (
            # The whole name: a question about BRCA1 must not return BRCA10.
            ("lower(a.gene) = lower(%s)", gene),
            ("v.chrom = %s", normalize_chrom(chrom) if chrom is not None else None),
            ("v.pos = %s", pos),
            ("v.rank = %s", rank),
        ):
            if value is not None:
                where += f" AND {condition}"
                args.append(value)
        rows = self._conn.execute(
            "SELECT v.id, concat_ws(':', v.chrom, v.pos, v.ref, v.alt) AS key, v.rank, "
            "v.priority_score, a.gene, a.hgvs, a.consequence, a.gnomad_af, a.clinvar_id, "
            "a.clinvar_sig, a.clinvar_review "
            f"{_JOB_VARIANTS} LEFT JOIN annotations a ON a.variant_id = v.id "
            f"{_OWNED} AND v.passed_qc{where} "
            "ORDER BY v.rank NULLS LAST, v.chrom, v.pos, v.ref, v.alt LIMIT %s",
            [*args, _cap(limit, MAX_VARIANTS)],
        ).fetchall()
        # A long indel or HGVS name must not fill the prompt.
        return [
            {name: _clean(value, MAX_FIELD) if isinstance(value, str) else value
             for name, value in row.items()}
            for row in rows
        ]

    def get_claims(self, variant_id: uuid.UUID, limit: int = MAX_CLAIMS) -> list[dict]:
        """The variant's verified claims. Rejected and unchecked claims are never returned."""
        return self._conn.execute(
            "SELECT c.sentence, c.source_ids "
            f"{_JOB_VARIANTS} JOIN claims c ON c.variant_id = v.id AND c.job_id = j.id "
            f"{_OWNED} AND v.id = %s AND c.verified AND c.reject_reason IS NULL "
            # A cut sentence can lose its "not", so a too long claim is left out, not shortened.
            "AND octet_length(c.sentence) <= %s ORDER BY c.created_at, c.id LIMIT %s",
            (*self._owner, variant_id, MAX_CLAIM_BYTES, _cap(limit, MAX_CLAIMS)),
        ).fetchall()

    def get_papers(self, variant_id: uuid.UUID, limit: int = MAX_PAPERS) -> list[dict]:
        """The variant's best papers. Titles and abstracts are untrusted text, shortened here."""
        rows = self._conn.execute(
            "SELECT p.pmid, p.title, p.abstract "
            f"{_JOB_VARIANTS} JOIN variant_papers vp ON vp.variant_id = v.id "
            f"JOIN papers p ON p.id = vp.paper_id {_OWNED} AND v.id = %s "
            "ORDER BY vp.score DESC NULLS LAST, p.pmid LIMIT %s",
            (*self._owner, variant_id, _cap(limit, MAX_PAPERS)),
        ).fetchall()
        return [
            {
                "pmid": row["pmid"],
                "title": _clean(row["title"]),
                "abstract": _clean(row["abstract"], MAX_ABSTRACT),
            }
            for row in rows
        ]

    def get_summary(self) -> dict | None:
        """The job's state, build and counts; None if the job is not this user's."""
        # No filename: it may hold a person's name, and this text goes to an LLM provider.
        return self._conn.execute(
            "SELECT j.state, j.genome_build, count(v.id) AS variants, "
            "count(v.id) FILTER (WHERE v.passed_qc) AS passed_qc, "
            "count(v.id) FILTER (WHERE v.shortlisted) AS shortlisted, "
            "(SELECT count(*) FROM claims c WHERE c.job_id = j.id AND c.verified "
            "AND c.reject_reason IS NULL) AS verified_claims "
            "FROM jobs j LEFT JOIN variants v ON v.job_id = j.id "
            f"{_OWNED} GROUP BY j.id",
            self._owner,
        ).fetchone()


def _cap(limit: int, most: int) -> int:
    return max(0, min(limit, most))

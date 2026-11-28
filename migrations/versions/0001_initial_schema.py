"""initial schema: all 12 tables

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

UUID = pg.UUID(as_uuid=True)
NOW = sa.text("now()")
NEW_ID = sa.text("gen_random_uuid()")


def ts(name: str, **kw) -> sa.Column:
    return sa.Column(name, pg.TIMESTAMP(timezone=True), server_default=NOW, nullable=False, **kw)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", UUID, primary_key=True, server_default=NEW_ID),
        sa.Column("email", sa.Text, nullable=False, unique=True),
        sa.Column("password_hash", sa.Text, nullable=False),
        ts("created_at"),
    )

    op.create_table(
        "jobs",
        sa.Column("id", UUID, primary_key=True, server_default=NEW_ID),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("filename", sa.Text, nullable=False),
        sa.Column("file_path", sa.Text, nullable=False),
        sa.Column("genome_build", sa.Text),
        # lifecycle: queued | running | done | failed
        sa.Column("state", sa.Text, nullable=False, server_default="queued"),
        # last completed pipeline step, and the pipeline state saved after it (resume, X-06)
        sa.Column("step", sa.Text),
        sa.Column("state_json", pg.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("params", pg.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        # queue bookkeeping
        sa.Column("locked_by", sa.Text),
        sa.Column("heartbeat_at", pg.TIMESTAMP(timezone=True)),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("error", sa.Text),
        # usage (free LLM providers: requests and tokens, no dollars)
        sa.Column("llm_requests", sa.Integer, nullable=False, server_default="0"),
        sa.Column("tokens_in", sa.Integer, nullable=False, server_default="0"),
        sa.Column("tokens_out", sa.Integer, nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Numeric(10, 4), nullable=False, server_default="0"),
        ts("created_at"),
        ts("updated_at"),
        sa.Column("started_at", pg.TIMESTAMP(timezone=True)),
        sa.Column("finished_at", pg.TIMESTAMP(timezone=True)),
        sa.CheckConstraint("state IN ('queued','running','done','failed')", name="ck_jobs_state"),
    )
    op.create_index("ix_jobs_user_id", "jobs", ["user_id"])
    op.create_index("ix_jobs_claim", "jobs", ["state", "created_at"])

    op.create_table(
        "variants",
        sa.Column("id", UUID, primary_key=True, server_default=NEW_ID),
        sa.Column("job_id", UUID, sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chrom", sa.Text, nullable=False),
        sa.Column("pos", sa.Integer, nullable=False),
        sa.Column("ref", sa.Text, nullable=False),
        sa.Column("alt", sa.Text, nullable=False),
        sa.Column("qual", sa.Float),
        sa.Column("dp", sa.Integer),
        sa.Column("filter", sa.Text),
        sa.Column("passed_qc", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("priority_score", sa.Float),
        sa.Column("score_breakdown", pg.JSONB),
        sa.Column("flags", pg.JSONB),
        sa.Column("rank", sa.Integer),
        sa.Column("shortlisted", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("job_id", "chrom", "pos", "ref", "alt", name="uq_variants_key"),
    )
    op.create_index("ix_variants_job_rank", "variants", ["job_id", "rank"])

    op.create_table(
        "annotations",
        sa.Column(
            "variant_id", UUID, sa.ForeignKey("variants.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("gene", sa.Text),
        sa.Column("consequence", sa.Text),
        sa.Column("hgvs", sa.Text),
        sa.Column("gnomad_af", sa.Float),
        sa.Column("clinvar_id", sa.Text),
        sa.Column("clinvar_sig", sa.Text),
        sa.Column("clinvar_review", sa.Text),
        sa.Column("sift", sa.Float),
        sa.Column("polyphen", sa.Float),
        sa.Column("cadd", sa.Float),
        sa.Column("source", sa.Text),  # myvariant | vep
        sa.Column("raw", pg.JSONB),
    )

    op.create_table(
        "papers",
        sa.Column("id", UUID, primary_key=True, server_default=NEW_ID),
        sa.Column("pmid", sa.Text, nullable=False, unique=True),
        sa.Column("title", sa.Text),
        sa.Column("abstract", sa.Text),
        sa.Column("journal", sa.Text),
        sa.Column("year", sa.Integer),
        sa.Column("url", sa.Text),
        sa.Column("source", sa.Text),  # pubmed | europepmc
        ts("created_at"),
    )

    op.create_table(
        "variant_papers",
        sa.Column(
            "variant_id", UUID, sa.ForeignKey("variants.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "paper_id", UUID, sa.ForeignKey("papers.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("score", sa.Float),
        sa.Column("summary", sa.Text),
    )

    op.create_table(
        "claims",
        sa.Column("id", UUID, primary_key=True, server_default=NEW_ID),
        sa.Column("job_id", UUID, sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("variant_id", UUID, sa.ForeignKey("variants.id", ondelete="CASCADE")),
        sa.Column("sentence", sa.Text, nullable=False),
        sa.Column("source_ids", pg.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("verified", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("reject_reason", sa.Text),
        ts("created_at"),
    )
    op.create_index("ix_claims_job", "claims", ["job_id"])

    op.create_table(
        "job_events",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("job_id", UUID, sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("step", sa.Text),
        sa.Column("level", sa.Text, nullable=False, server_default="info"),
        sa.Column("message", sa.Text, nullable=False),
        ts("created_at"),
    )
    # the UI polls GET /events?after=<id>
    op.create_index("ix_job_events_job_id_id", "job_events", ["job_id", "id"])

    op.create_table(
        "chat_messages",
        sa.Column("id", UUID, primary_key=True, server_default=NEW_ID),
        sa.Column("job_id", UUID, sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.Text, nullable=False),  # user | assistant
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("source_ids", pg.JSONB),
        ts("created_at"),
    )
    op.create_index("ix_chat_job_created", "chat_messages", ["job_id", "created_at"])

    op.create_table(
        "reports",
        sa.Column("job_id", UUID, sa.ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("markdown", sa.Text),
        sa.Column("pdf_path", sa.Text),
        ts("created_at"),
    )

    op.create_table(
        "api_cache",
        sa.Column("key", sa.Text, primary_key=True),
        sa.Column("response", pg.JSONB, nullable=False),
        ts("created_at"),
        sa.Column("expires_at", pg.TIMESTAMP(timezone=True)),
    )

    op.create_table(
        "clinvar_local",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("build", sa.Text, nullable=False),  # GRCh37 | GRCh38
        sa.Column("chrom", sa.Text, nullable=False),
        sa.Column("pos", sa.Integer, nullable=False),
        sa.Column("ref", sa.Text, nullable=False),
        sa.Column("alt", sa.Text, nullable=False),
        sa.Column("variation_id", sa.Text),
        sa.Column("clnsig", sa.Text),
        sa.Column("review_status", sa.Text),
        sa.Column("gene", sa.Text),
        sa.UniqueConstraint("build", "chrom", "pos", "ref", "alt", name="uq_clinvar_key"),
    )


def downgrade() -> None:
    for table in (
        "clinvar_local",
        "api_cache",
        "reports",
        "chat_messages",
        "job_events",
        "claims",
        "variant_papers",
        "papers",
        "annotations",
        "variants",
        "jobs",
        "users",
    ):
        op.drop_table(table)

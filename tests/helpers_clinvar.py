"""Builds a small SYNTHETIC ClinVar-format VCF for tests (not real data)."""

from pathlib import Path


def info(sig, rev, vc, gene, af=None):
    parts = [f"CLNREVSTAT={rev}", f"CLNSIG={sig}", f"CLNVC={vc}", f"GENEINFO={gene}:1"]
    if af is not None:
        parts.append(f"AF_TGP={af}")
    return ";".join(parts)


def make_clinvar(path: Path) -> Path:
    expert = "reviewed_by_expert_panel"
    single = "criteria_provided,_single_submitter"
    snv, dele, ins = "single_nucleotide_variant", "Deletion", "Insertion"
    rows = []

    def add(n, ref, alt, **kw):
        for _ in range(n):
            i = len(rows)
            gene = f"G{i:03d}"
            chrom = str(i % 22 + 1)
            pos = 100_000 + i * 37
            rows.append((chrom, pos, str(1000 + i), ref, alt, info(gene=gene, **kw)))

    add(30, "A", "G", sig="Pathogenic", rev=expert, vc=snv)
    add(20, "C", "T", sig="Likely_pathogenic", rev=expert, vc=snv)
    add(10, "ACT", "A", sig="Pathogenic", rev=expert, vc=dele)
    add(30, "G", "A", sig="Uncertain_significance", rev=single, vc=snv)
    add(60, "T", "C", sig="Benign", rev=single, vc=snv, af=0.2)
    add(100, "G", "C", sig="Likely_benign", rev=single, vc=snv)
    add(10, "A", "AT", sig="Benign", rev=single, vc=ins)
    # noise that must be skipped
    add(1, "A", "<DEL>", sig="Pathogenic", rev=expert, vc=snv)
    add(1, "N", "A", sig="Pathogenic", rev=expert, vc=snv)
    add(1, "A", "G", sig="Pathogenic", rev=expert, vc="copy_number_gain")
    add(1, "A" * 60, "A", sig="Pathogenic", rev=expert, vc=dele)
    rows.append(("MT", 1234, "9999", "A", "G", info("Pathogenic", expert, snv, "MT-ND1")))

    lines = ["##fileformat=VCFv4.1", "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO"]
    lines += [f"{c}\t{p}\t{i}\t{r}\t{a}\t.\t.\t{inf}" for c, p, i, r, a, inf in rows]
    path.write_text("\n".join(lines) + "\n")
    return path

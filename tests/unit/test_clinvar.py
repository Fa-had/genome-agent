import gzip
from pathlib import Path

from bio import clinvar
from bio.clinvar import iter_records, parse_line
from bio.demo import COUNTS, GRCH38_LENGTHS, build_demo
from tests.helpers_clinvar import make_clinvar


def line(chrom="1", pos=100, ref="A", alt="G", vid="55", **info):
    base = {
        "CLNSIG": "Pathogenic",
        "CLNREVSTAT": "reviewed_by_expert_panel",
        "CLNVC": "single_nucleotide_variant",
        "GENEINFO": "BRCA1:672|NBR2:104",
    }
    base.update(info)
    inf = ";".join(f"{k}={v}" for k, v in base.items())
    return f"{chrom}\t{pos}\t{vid}\t{ref}\t{alt}\t.\t.\t{inf}\n"


def test_parse_snv():
    r = parse_line(line(), "GRCh38")
    assert (r.chrom, r.pos, r.ref, r.alt, r.variation_id) == ("1", 100, "A", "G", "55")
    assert r.gene == "BRCA1" and r.clnsig == "Pathogenic" and r.key == "1:100:A:G"


def test_parse_normalizes_chrom_and_reads_af():
    r = parse_line(line(chrom="chrM", AF_EXAC="0.002"), "GRCh37")
    assert r.chrom == "MT" and r.af == 0.002 and r.build == "GRCh37"


def test_parse_skips_what_is_out_of_scope():
    assert parse_line(line(alt="<DEL>"), "GRCh38") is None
    assert parse_line(line(ref="N"), "GRCh38") is None
    assert parse_line(line(CLNVC="copy_number_gain"), "GRCh38") is None
    assert parse_line(line(ref="A" * 60, alt="A", CLNVC="Deletion"), "GRCh38") is None
    assert parse_line("#CHROM\tPOS\n", "GRCh38") is None


def test_iter_records_reads_plain_and_gz_and_respects_limit(tmp_path: Path):
    src = make_clinvar(tmp_path / "mini.vcf")
    plain = list(iter_records(src, "GRCh38"))
    gz = tmp_path / "mini.vcf.gz"
    gz.write_bytes(gzip.compress(src.read_bytes()))
    assert (
        len(list(iter_records(gz, "GRCh38"))) == len(plain) == 261
    )  # 260 valid + 1 MT, noise skipped
    assert len(list(iter_records(src, "GRCh38", limit=5))) == 5


def test_download_takes_the_papu_file_from_the_same_folder(tmp_path, monkeypatch):
    urls = []

    def retrieve(url, path):
        urls.append(url)
        Path(path).write_text("x")

    monkeypatch.setattr(clinvar.urllib.request, "urlretrieve", retrieve)
    names = [clinvar.download("GRCh37", tmp_path, papu=papu).name for papu in (False, True)]
    assert names == ["clinvar_GRCh37.vcf.gz", "clinvar_GRCh37_papu.vcf.gz"]
    assert [url.rsplit("/", 2)[1:] for url in urls] == [
        ["vcf_GRCh37", "clinvar.vcf.gz"], ["vcf_GRCh37", "clinvar_papu.vcf.gz"]]


# ---- demo VCF -------------------------------------------------------------------------------


def build(tmp_path: Path, seed=42):
    clin = make_clinvar(tmp_path / "mini.vcf")
    vcf, truth = tmp_path / f"demo{seed}.vcf", tmp_path / f"truth{seed}.tsv"
    n = build_demo(clin, vcf, truth, seed)
    return n, vcf, truth


def data_lines(vcf: Path):
    return [l.split("\t") for l in vcf.read_text().splitlines() if not l.startswith("#")]


def test_demo_has_100_variants_and_grch38_header(tmp_path):
    n, vcf, _ = build(tmp_path)
    assert n == sum(COUNTS.values()) == 100 == len(data_lines(vcf))
    text = vcf.read_text()
    assert "##reference=GRCh38" in text
    assert (
        f"##contig=<ID=chr1,length={GRCH38_LENGTHS['1']}>" in text
    )  # 248,956,422: GRCh38, not GRCh37
    assert text.count("##contig=") == 24


def test_demo_is_deterministic_and_seed_changes_it(tmp_path):
    _, v1, _ = build(tmp_path, 42)
    again = tmp_path / "again"
    again.mkdir()
    _, v2, _ = build(again, 42)
    assert v1.read_bytes() == v2.read_bytes()
    _, v3, _ = build(tmp_path, 7)
    assert v1.read_bytes() != v3.read_bytes()


def test_demo_is_sorted_and_chromosomes_have_chr_prefix(tmp_path):
    _, vcf, _ = build(tmp_path)
    rows = data_lines(vcf)
    assert all(r[0].startswith("chr") for r in rows)
    order = [(int(r[0][3:]) if r[0][3:].isdigit() else 99, int(r[1])) for r in rows]
    assert order == sorted(order)


def test_exactly_10_variants_fail_qc_and_all_pathogenic_pass(tmp_path):
    _, vcf, truth = build(tmp_path)
    passed = 0
    for r in data_lines(vcf):
        qual, flt, fmt = float(r[5]), r[6], dict(zip(r[8].split(":"), r[9].split(":")))
        if flt == "PASS" and qual >= 30 and int(fmt["DP"]) >= 10:  # the FR-03 rule
            passed += 1
    assert passed == 90
    rows = [l.split("\t") for l in truth.read_text().splitlines()[1:]]
    assert sum(1 for r in rows if r[-1] == "pass") == 90
    assert all(r[-1] == "pass" for r in rows if "pathogenic" in r[9])


def test_truth_file_matches_vcf_and_has_clinvar_ids(tmp_path):
    _, vcf, truth = build(tmp_path)
    rows = [l.split("\t") for l in truth.read_text().splitlines()[1:]]
    vcf_rows = data_lines(vcf)
    assert len(rows) == len(vcf_rows) == 100
    assert [f"chr{r[1]}:{r[2]}" for r in rows] == [f"{v[0]}:{v[1]}" for v in vcf_rows]
    assert all(r[5].isdigit() for r in rows)  # ClinVar variation id for every variant
    cats = {}
    for r in rows:
        cats[r[9]] = cats.get(r[9], 0) + 1
    assert cats == COUNTS


def test_pathogenic_variants_come_from_distinct_genes(tmp_path):
    _, _, truth = build(tmp_path)
    rows = [l.split("\t") for l in truth.read_text().splitlines()[1:]]
    path_genes = [r[8] for r in rows if r[9].startswith(("pathogenic", "likely_pathogenic"))]
    assert len(path_genes) == len(set(path_genes)) == 15

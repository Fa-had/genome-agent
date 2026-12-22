"""E-02: the chart is made from a small fake table, offline."""

from evaluation.pipeline_chart import save_chart


def test_chart_is_a_print_size_png(tmp_path):
    row = {"recall@20": 0.5, "recall@30": 0.75, "precision@20": 0.0}
    path = tmp_path / "chart.png"
    save_chart({"clinvar_off": row, "full pipeline job": row}, 30, 1030, path)
    data = path.read_bytes()
    assert data.startswith(b"\x89PNG")
    assert int.from_bytes(data[16:20]) == 2000  # 10 inches at 200 dpi

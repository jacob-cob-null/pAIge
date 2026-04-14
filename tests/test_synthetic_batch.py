from decimal import Decimal
import json
import random
from faker import Faker

from app.models.schemas import DocumentManifest, DocumentElement, PageDimensions
from app.services.synthetic_batch import (
    MedicalService,
    _fill_layout_deterministically,
    _pick_services,
    _resolve_gt_key,
    generate_synthetic_billing_batch,
)
from app.services.template import LayoutElement, ReportLabLayout


def _simple_manifest() -> DocumentManifest:
    return DocumentManifest(
        dimensions=PageDimensions(width=595.27, height=841.89, units="pt"),
        elements=[
            DocumentElement(
                type="text",
                x=50,
                y=100,
                w=200,
                h=20,
                content_placeholder="patient_name",
                content="Patient Name",
                color="#000000",
            ),
            DocumentElement(
                type="text",
                x=50,
                y=140,
                w=200,
                h=20,
                content_placeholder="total_amount",
                content="Total Amount",
                color="#000000",
            ),
        ],
    )


def test_synthetic_batch_one_pass_inference(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    called = {"generate_schema": 0}

    def _mock_generate_schema(**kwargs):
        called["generate_schema"] += 1
        return _simple_manifest()

    def _mock_build_document(_layout):
        return b"%PDF-1.4 mock"

    def _mock_pdf_to_png(_pdf_bytes, output_png_path, dpi=200):
        with open(output_png_path, "wb") as f:
            f.write(b"png")

    monkeypatch.setattr("app.services.synthetic_batch.generate_schema", _mock_generate_schema)
    monkeypatch.setattr("app.services.synthetic_batch.build_document", _mock_build_document)
    monkeypatch.setattr("app.services.synthetic_batch._pdf_to_png", _mock_pdf_to_png)
    monkeypatch.setattr(
        "app.services.synthetic_batch._load_services_from_sql",
        lambda _path: [
            MedicalService(1, "CBC", "Hospital A", Decimal("250.00")),
            MedicalService(2, "ECG", "Hospital A", Decimal("600.00")),
        ],
    )

    result = generate_synthetic_billing_batch(
        sample_count=3,
        seed=42,
        prompt="medical billing",
        mode="online",
        reference_image=b"fake-image",
        benchmark_sql_path="databank/Benchmark_raw.sql",
    )

    assert called["generate_schema"] == 1
    assert result["generated_count"] == 3
    assert result["failed_count"] == 0


def test_synthetic_batch_failure_does_not_emit_orphans(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def _mock_generate_schema(**kwargs):
        return _simple_manifest()

    def _mock_build_document(_layout):
        return b"%PDF-1.4 mock"

    def _mock_pdf_to_png(_pdf_bytes, output_png_path, dpi=200):
        raise RuntimeError("png conversion failure")

    monkeypatch.setattr("app.services.synthetic_batch.generate_schema", _mock_generate_schema)
    monkeypatch.setattr("app.services.synthetic_batch.build_document", _mock_build_document)
    monkeypatch.setattr("app.services.synthetic_batch._pdf_to_png", _mock_pdf_to_png)
    monkeypatch.setattr(
        "app.services.synthetic_batch._load_services_from_sql",
        lambda _path: [MedicalService(1, "CBC", "Hospital A", Decimal("250.00"))],
    )

    result = generate_synthetic_billing_batch(
        sample_count=1,
        seed=7,
        prompt="medical billing",
        mode="online",
        reference_image=b"fake-image",
        benchmark_sql_path="databank/Benchmark_raw.sql",
    )

    assert result["generated_count"] == 0
    assert result["failed_count"] == 1

    pdf_dir = tmp_path / "synthetic" / "pdfs" / "train"
    img_dir = tmp_path / "synthetic" / "images" / "train"
    assert list(pdf_dir.glob("*.pdf")) == []
    assert list(img_dir.glob("*.png")) == []


def test_synthetic_batch_seeded_output_is_reproducible(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def _mock_generate_schema(**kwargs):
        return _simple_manifest()

    def _mock_build_document(_layout):
        return b"%PDF-1.4 mock"

    def _mock_pdf_to_png(_pdf_bytes, output_png_path, dpi=200):
        with open(output_png_path, "wb") as f:
            f.write(b"png")

    monkeypatch.setattr("app.services.synthetic_batch.generate_schema", _mock_generate_schema)
    monkeypatch.setattr("app.services.synthetic_batch.build_document", _mock_build_document)
    monkeypatch.setattr("app.services.synthetic_batch._pdf_to_png", _mock_pdf_to_png)
    monkeypatch.setattr(
        "app.services.synthetic_batch._load_services_from_sql",
        lambda _path: [
            MedicalService(1, "CBC", "Hospital A", Decimal("250.00")),
            MedicalService(2, "ECG", "Hospital A", Decimal("600.00")),
        ],
    )

    run1 = generate_synthetic_billing_batch(
        sample_count=2,
        seed=999,
        prompt="medical billing",
        mode="online",
        reference_image=b"fake-image",
        benchmark_sql_path="databank/Benchmark_raw.sql",
        reset_outputs=True,
    )

    with open(run1["jsonl_path"], "r", encoding="utf-8") as f:
        lines_after_run1 = [line.strip() for line in f.readlines() if line.strip()]

    run2 = generate_synthetic_billing_batch(
        sample_count=2,
        seed=999,
        prompt="medical billing",
        mode="online",
        reference_image=b"fake-image",
        benchmark_sql_path="databank/Benchmark_raw.sql",
        reset_outputs=True,
    )

    with open(run2["jsonl_path"], "r", encoding="utf-8") as f:
        lines_after_run2 = [line.strip() for line in f.readlines() if line.strip()]

    assert lines_after_run1[0] == lines_after_run2[0]
    assert lines_after_run1[1] == lines_after_run2[1]


def test_synthetic_batch_jsonl_line_has_required_contract(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def _mock_generate_schema(**kwargs):
        return _simple_manifest()

    def _mock_build_document(_layout):
        return b"%PDF-1.4 mock"

    def _mock_pdf_to_png(_pdf_bytes, output_png_path, dpi=200):
        with open(output_png_path, "wb") as f:
            f.write(b"png")

    monkeypatch.setattr("app.services.synthetic_batch.generate_schema", _mock_generate_schema)
    monkeypatch.setattr("app.services.synthetic_batch.build_document", _mock_build_document)
    monkeypatch.setattr("app.services.synthetic_batch._pdf_to_png", _mock_pdf_to_png)
    monkeypatch.setattr(
        "app.services.synthetic_batch._load_services_from_sql",
        lambda _path: [MedicalService(1, "CBC", "Hospital A", Decimal("250.00"))],
    )

    result = generate_synthetic_billing_batch(
        sample_count=1,
        seed=11,
        prompt="medical billing",
        mode="online",
        reference_image=b"fake-image",
        benchmark_sql_path="databank/Benchmark_raw.sql",
        run_id="run_20260412_001",
    )

    with open(result["jsonl_path"], "r", encoding="utf-8") as f:
        row = json.loads([line for line in f.readlines() if line.strip()][0])

    assert row["source_dataset"] == "paige_synthetic"
    assert row["split"] == "train"
    assert row["image_path"].startswith("synthetic/images/train/")
    assert row["metadata"]["source_reference_id"].startswith("run_20260412_001:")
    assert sorted(row["ground_truth"].keys()) == sorted(
        [
            "date",
            "patient_name",
            "philhealth_number",
            "diagnosis_code",
            "procedure_code",
            "total_amount",
            "philhealth_benefit",
            "balance_due",
        ]
    )


def test_synthetic_batch_resume_continues_sample_ids(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def _mock_generate_schema(**kwargs):
        return _simple_manifest()

    def _mock_build_document(_layout):
        return b"%PDF-1.4 mock"

    def _mock_pdf_to_png(_pdf_bytes, output_png_path, dpi=200):
        with open(output_png_path, "wb") as f:
            f.write(b"png")

    monkeypatch.setattr("app.services.synthetic_batch.generate_schema", _mock_generate_schema)
    monkeypatch.setattr("app.services.synthetic_batch.build_document", _mock_build_document)
    monkeypatch.setattr("app.services.synthetic_batch._pdf_to_png", _mock_pdf_to_png)
    monkeypatch.setattr(
        "app.services.synthetic_batch._load_services_from_sql",
        lambda _path: [MedicalService(1, "CBC", "Hospital A", Decimal("250.00"))],
    )

    generate_synthetic_billing_batch(
        sample_count=2,
        seed=77,
        prompt="medical billing",
        mode="online",
        reference_image=b"fake-image",
        benchmark_sql_path="databank/Benchmark_raw.sql",
        reset_outputs=True,
    )

    result = generate_synthetic_billing_batch(
        sample_count=2,
        seed=77,
        prompt="medical billing",
        mode="online",
        reference_image=b"fake-image",
        benchmark_sql_path="databank/Benchmark_raw.sql",
        resume=True,
    )

    assert result["generated_count"] == 2
    assert result["failed_count"] == 0

    with open(result["jsonl_path"], "r", encoding="utf-8") as f:
        rows = [json.loads(line) for line in f.readlines() if line.strip()]

    sample_ids = [row["sample_id"] for row in rows]
    assert sample_ids == [
        "paige_synth_000001",
        "paige_synth_000002",
        "paige_synth_000003",
        "paige_synth_000004",
    ]


def test_service_picker_prefers_single_category_mix():
    rng = random.Random(123)
    services = [
        MedicalService(1, "CBC", "Hospital A", Decimal("200.00")),
        MedicalService(2, "Urinalysis", "Hospital A", Decimal("80.00")),
        MedicalService(3, "Creatinine", "Hospital A", Decimal("150.00")),
        MedicalService(4, "Chest X-Ray", "Hospital A", Decimal("400.00")),
        MedicalService(5, "Amoxicillin 500 mg cap", "Hospital A", Decimal("3.50")),
        MedicalService(6, "Dental Panoramic X-ray", "Hospital A", Decimal("650.00")),
    ]

    picked = _pick_services(services, rng)
    assert 1 <= len(picked) <= 4

    # There should be at least one strongly represented category in a pick.
    names = " ".join([s.service_name.lower() for s in picked])
    lab_hits = sum([k in names for k in ["cbc", "urinalysis", "creatinine", "blood", "urine"]])
    imaging_hits = sum([k in names for k in ["x-ray", "radiograph", "view", "series", "scan"]])
    assert max(lab_hits, imaging_hits) >= 1


def test_resolve_gt_key_avoids_physician_name_collision():
    assert _resolve_gt_key("physician name") is None
    assert _resolve_gt_key("name of patient") == "patient_name"


def test_fill_layout_deterministically_populates_table_rows():
    layout = ReportLabLayout(
        width=595.27,
        height=841.89,
        elements=[
            LayoutElement(
                "table",
                50,
                200,
                300,
                180,
                "Helvetica",
                10,
                "normal",
                "#000000",
                False,
                "statement_table | columns: [65, 35]",
            )
        ],
    )

    gt = {
        "total_amount": "450.00",
        "_table_total_amount": "450.00",
        "_picked_services": [
            {"service_name": "CBC", "service_price": "250.00"},
            {"service_name": "ECG", "service_price": "200.00"},
        ],
    }

    filled = _fill_layout_deterministically(layout, gt, random.Random(11), Faker("en_PH"))
    rows = filled.elements[0].value

    assert rows[0] == ["Description", "Amount"]
    assert rows[1] == ["CBC", "250.00"]
    assert rows[2] == ["ECG", "200.00"]
    assert rows[-1] == ["TOTAL", "450.00"]


def test_synthetic_batch_applies_augraphy_when_enabled(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    called = {"render": 0}

    def _mock_generate_schema(**kwargs):
        return _simple_manifest()

    def _mock_build_document(_layout):
        return b"%PDF-1.4 raw"

    def _mock_render(pdf_bytes, filter_config, variability=0.5, dpi=None):
        called["render"] += 1
        assert filter_config == {"DirtyRollers": 0.4}
        assert variability == 0.6
        return b"%PDF-1.4 filtered"

    def _mock_pdf_to_png(_pdf_bytes, output_png_path, dpi=200):
        with open(output_png_path, "wb") as f:
            f.write(b"png")

    monkeypatch.setattr("app.services.synthetic_batch.generate_schema", _mock_generate_schema)
    monkeypatch.setattr("app.services.synthetic_batch.build_document", _mock_build_document)
    monkeypatch.setattr("app.services.synthetic_batch.render", _mock_render)
    monkeypatch.setattr("app.services.synthetic_batch._pdf_to_png", _mock_pdf_to_png)
    monkeypatch.setattr(
        "app.services.synthetic_batch._load_services_from_sql",
        lambda _path: [MedicalService(1, "CBC", "Hospital A", Decimal("250.00"))],
    )

    result = generate_synthetic_billing_batch(
        sample_count=2,
        seed=123,
        prompt="medical billing",
        mode="online",
        reference_image=b"fake-image",
        benchmark_sql_path="databank/Benchmark_raw.sql",
        apply_filter=True,
        filter_config={"DirtyRollers": 0.4},
        variability=0.6,
        reset_outputs=True,
    )

    assert result["generated_count"] == 2
    assert called["render"] == 2

import copy
import hashlib
import json
import os
import random
import re
import sqlite3
import tempfile
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

from faker import Faker

from app.models.schemas import DocumentManifest
from app.services.builder import build_document
from app.services.renderer import render
from app.services.template import ReportLabLayout, build_template

try:
    from pdf2image import convert_from_bytes

    PDF2IMAGE_AVAILABLE = True
except ImportError:
    PDF2IMAGE_AVAILABLE = False


REQUIRED_GT_KEYS = [
    "date",
    "patient_name",
    "philhealth_number",
    "diagnosis_code",
    "procedure_code",
    "total_amount",
    "philhealth_benefit",
    "balance_due",
]

TOKEN_ALIASES: Dict[str, List[str]] = {
    "patient_name": [
        "patient name",
        "name of patient",
        "member name",
        "beneficiary name",
        "patient",
    ],
    "philhealth_number": [
        "philhealth number",
        "philhealth no",
        "philhealth id",
        "phic number",
        "member id",
        "insurance id",
    ],
    "diagnosis_code": ["diagnosis code", "diagnosis", "icd 10", "icd10", "dx code", "dx"],
    "procedure_code": ["procedure code", "procedure done", "procedure", "cpt code", "service code"],
    "total_amount": ["total amount", "grand total", "total charge", "total charges"],
    "philhealth_benefit": ["philhealth benefit", "benefit amount", "claim amount", "coverage amount"],
    "balance_due": ["balance due", "net payable", "remaining balance", "amount due"],
    "date": ["service date", "billing date", "claim date", "date"],
    "service_name": ["service name", "procedure name", "item description", "materials used", "description"],
    "service_origin": ["hospital", "facility", "provider", "origin", "clinic"],
}


def generate_schema(*args, **kwargs):
    from app.services.schema_gen import generate_schema as _generate_schema

    return _generate_schema(*args, **kwargs)


@dataclass
class MedicalService:
    service_id: int
    service_name: str
    service_origin: str
    service_price: Decimal


def _service_category(service_name: str) -> str:
    name = (service_name or "").lower()
    if any(k in name for k in ["cbc", "blood", "urine", "urinalysis", "hba1c", "creatinine", "cholesterol", "triglycerides", "tsh", "ft3", "ft4", "crp"]):
        return "lab"
    if any(k in name for k in ["x-ray", "xray", "ct", "mri", "ultrasound", "mammo", "radiograph", "view", "series", "scan", "ivp", "fluoro", "cholangiogram"]):
        return "imaging"
    if any(k in name for k in ["tab", "tablet", "capsule", "vial", "ampule", "syrup", "drops", "sachet", "susp", "iv", "mg"]):
        return "pharmacy"
    if any(k in name for k in ["tooth", "dental", "oral prophylaxis", "pasta", "extraction", "crown"]):
        return "dental"
    if any(k in name for k in ["therapy", "ot", "pt", "rehab", "shockwave", "cryotherapy"]):
        return "rehab"
    if any(k in name for k in ["certificate", "summary", "abstract", "medico legal"]):
        return "admin"
    if any(k in name for k in ["whole blood", "plasma", "platelet", "packed red blood"]):
        return "bloodbank"
    if any(k in name for k in ["biopsy", "cytology", "papsmear", "slide review", "fnac"]):
        return "pathology"
    return "other"


def _categorize_services(services: List[MedicalService]) -> Dict[str, List[MedicalService]]:
    categorized: Dict[str, List[MedicalService]] = {}
    for service in services:
        category = _service_category(service.service_name)
        categorized.setdefault(category, []).append(service)
    return categorized


def _fmt_amount(amount: Decimal) -> str:
    return f"{amount.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}"


def _sample_id(idx: int) -> str:
    return f"paige_synth_{idx:06d}"


def _ensure_dirs() -> Dict[str, str]:
    paths = {
        "pdf_dir": os.path.join("synthetic", "pdfs", "train"),
        "image_dir": os.path.join("synthetic", "images", "train"),
        "jsonl_dir": os.path.join("synthetic", "jsonl"),
        "manifest_dir": os.path.join("synthetic", "manifests"),
    }
    for p in paths.values():
        os.makedirs(p, exist_ok=True)
    return paths


def _read_jsonl_rows(path: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if not os.path.exists(path):
        return rows
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            raw = line.strip()
            if not raw:
                continue
            try:
                rows.append(json.loads(raw))
            except json.JSONDecodeError:
                # Ignore malformed tail lines from interrupted writes.
                continue
    return rows


def _existing_sample_indices(paths: Dict[str, str], jsonl_path: str) -> List[int]:
    pattern = re.compile(r"^paige_synth_(\d{6})$")
    indices = set()

    for directory, ext in [(paths["pdf_dir"], ".pdf"), (paths["image_dir"], ".png")]:
        if not os.path.isdir(directory):
            continue
        for name in os.listdir(directory):
            if not name.lower().endswith(ext):
                continue
            stem = os.path.splitext(name)[0]
            m = pattern.match(stem)
            if m:
                indices.add(int(m.group(1)))

    for row in _read_jsonl_rows(jsonl_path):
        sid = str(row.get("sample_id", ""))
        m = pattern.match(sid)
        if m:
            indices.add(int(m.group(1)))

    return sorted(indices)


def _reset_output_artifacts(paths: Dict[str, str], jsonl_path: str, run_manifest_path: str) -> None:
    for directory in [paths["pdf_dir"], paths["image_dir"]]:
        if os.path.isdir(directory):
            for name in os.listdir(directory):
                if name.lower().endswith(".pdf") or name.lower().endswith(".png"):
                    os.remove(os.path.join(directory, name))

    for file_path in [jsonl_path, run_manifest_path]:
        if os.path.exists(file_path):
            os.remove(file_path)


def _load_services_from_sql(sql_path: str) -> List[MedicalService]:
    with open(sql_path, "r", encoding="utf-8") as f:
        sql_script = f.read()

    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(sql_script)
        rows = conn.execute(
            "SELECT service_ID, service_Name, service_Origin, service_Price FROM medical_services"
        ).fetchall()
    finally:
        conn.close()

    services: List[MedicalService] = []
    for sid, name, origin, price in rows:
        services.append(
            MedicalService(
                service_id=int(sid),
                service_name=str(name),
                service_origin=str(origin),
                service_price=Decimal(str(price)),
            )
        )
    if not services:
        raise ValueError("No services loaded from Benchmark_raw.sql")
    return services


def _philhealth_number(rng: random.Random) -> str:
    a = rng.randint(10, 99)
    b = rng.randint(100000000, 999999999)
    c = rng.randint(0, 9)
    return f"{a}-{b}-{c}"


def _icd10_code(rng: random.Random) -> str:
    letter = rng.choice(["I", "E", "J", "M", "N", "K"])
    major = rng.randint(1, 99)
    sub = rng.randint(0, 9)
    return f"{letter}{major:02d}.{sub}"


def _procedure_code(rng: random.Random) -> str:
    return f"{rng.randint(10000, 99999)}"


def _is_statement_template(prompt: Optional[str]) -> bool:
    p = (prompt or "").lower()
    return any(k in p for k in ["statement of account", "hospital bills", "amount due", "billing statement"])


REQUIRED_STATEMENT_LABELS = [
    "Patient No.",
    "SA",
    "Room No.",
    "Telephone No.",
    "Patient Name",
    "Address",
    "Date admitted",
    "Date discharge",
    "Responsible party",
    "Attending Physician",
]


def _statement_label_values(gt: Dict[str, Any], rng: random.Random, faker: Faker) -> Dict[str, str]:
    return {
        "Patient No.": str(rng.randint(1000000, 99999999)),
        "SA": f"P{rng.randint(100000000, 999999999)}",
        "Room No.": str(rng.randint(100, 999)),
        "Telephone No.": faker.numerify("###-####"),
        "Patient Name": str(gt.get("patient_name") or faker.name()),
        "Address": f"{faker.street_address()}, {faker.city()}",
        "Date admitted": faker.date_between(start_date="-40d", end_date="-5d").strftime("%b %d, %Y").upper(),
        "Date discharge": faker.date_between(start_date="-5d", end_date="today").strftime("%b %d, %Y").upper(),
        "Responsible party": faker.name(),
        "Attending Physician": f"Dr. {faker.last_name()}",
    }


def _is_statement_header_text(text: str) -> bool:
    if not isinstance(text, str):
        return False
    t = (text or "").strip().lower()
    if not t:
        return True
    return any(
        k in t
        for k in [
            "statement of account",
            "tin ",
            "vat exempt",
            "hospital bills",
            "charges",
            "amount due",
            "hospital",
            "logo",
        ]
    )


def _table_top_y(layout: ReportLabLayout) -> float:
    ys = [el.y for el in layout.elements if el.type.lower() == "table"]
    return min(ys) if ys else 700.0


def _enforce_statement_patient_block(
    layout: ReportLabLayout,
    gt: Dict[str, Any],
    rng: random.Random,
    faker: Faker,
) -> None:
    table_y = _table_top_y(layout)
    label_values = _statement_label_values(gt, rng, faker)

    candidates = [
        el
        for el in layout.elements
        if el.type.lower() in ["text", "string"]
        and 130 <= el.y <= max(130, table_y - 10)
        and not _is_statement_header_text(el.source_content or el.value or "")
    ]
    candidates.sort(key=lambda e: (e.y, e.x))

    # Index existing labeled rows.
    labeled = {label: [] for label in REQUIRED_STATEMENT_LABELS}
    for el in candidates:
        txt = (el.value or el.source_content or "").strip()
        for label in REQUIRED_STATEMENT_LABELS:
            if txt.lower().startswith((label + ":").lower()):
                labeled[label].append(el)

    # Keep first labeled row only; blank duplicates.
    for label, rows in labeled.items():
        if len(rows) > 1:
            for dup in rows[1:]:
                dup.value = ""

    unlabeled = [
        el
        for el in candidates
        if not any((el.value or "").strip().lower().startswith((label + ":").lower()) for label in REQUIRED_STATEMENT_LABELS)
    ]

    # Fill missing required labels by reusing unlabeled rows in reading order (graceful, not all-or-nothing).
    critical_labels = [
        "Patient No.",
        "Patient Name",
        "Address",
        "Date admitted",
        "Date discharge",
        "Responsible party",
    ]  # Prioritized core fields; fill remainder if space allows.
    
    unlabeled_idx = 0
    
    # First pass: fill critical labels only.
    for label in critical_labels:
        existing_count = len([el for el in candidates if (el.value or "").strip().lower().startswith((label + ":").lower())])
        if existing_count == 0 and unlabeled_idx < len(unlabeled):
            tgt = unlabeled[unlabeled_idx]
            tgt.value = f"{label}: {label_values[label]}"
            unlabeled_idx += 1
    
    # Second pass: fill remaining nice-to-have labels if space allows.
    remaining_labels = [l for l in REQUIRED_STATEMENT_LABELS if l not in critical_labels]
    for label in remaining_labels:
        existing_count = len([el for el in candidates if (el.value or "").strip().lower().startswith((label + ":").lower())])
        if existing_count == 0 and unlabeled_idx < len(unlabeled):
            tgt = unlabeled[unlabeled_idx]
            tgt.value = f"{label}: {label_values[label]}"
            unlabeled_idx += 1

    # Suppress any remaining unlabeled rows to avoid stray text artifacts.
    for el in unlabeled[unlabeled_idx:]:
        el.value = ""


def _validate_statement_patient_block(layout: ReportLabLayout, gt: Dict[str, Any]) -> List[str]:
    issues: List[str] = []
    table_y = _table_top_y(layout)

    patient_block = []
    for el in layout.elements:
        if el.type.lower() not in ["text", "string"]:
            continue
        if not (130 <= el.y <= max(130, table_y - 10)):
            continue
        txt = el.value if isinstance(el.value, str) else ""
        if not txt.strip():
            continue
        if _is_statement_header_text(txt):
            continue
        patient_block.append(el)

    # Allow 0 or 1 of each label (missing labels are acceptable, duplicates are not).
    for label in REQUIRED_STATEMENT_LABELS:
        count = sum(
            (el.value.strip().lower().startswith((label + ":").lower()) if isinstance(el.value, str) else False)
            for el in patient_block
        )
        if count > 1:
            issues.append(f"Duplicate label '{label}:' found {count} times, expected 0 or 1")

    # Reject excessive unlabeled text (more than 2 unlabeled lines suggests layout corruption).
    unlabeled_count = 0
    for el in patient_block:
        txt = el.value.strip() if isinstance(el.value, str) else ""
        if not any(txt.lower().startswith((label + ":").lower()) for label in REQUIRED_STATEMENT_LABELS):
            unlabeled_count += 1
    
    if unlabeled_count > 2:
        issues.append(f"Too many unlabeled rows in patient block: {unlabeled_count} > 2")

    # Patient name should not appear as a standalone exact duplicate (but allow it in addresses/context).
    patient_name = str(gt.get("patient_name") or "").strip().lower()
    if patient_name and len(patient_name) > 2:  # Skip very short names to avoid false positives.
        standalone_dups = 0
        for el in layout.elements:
            txt = el.value.strip().lower() if isinstance(el.value, str) else ""
            if not txt:
                continue
            # Only count if name stands alone (not part of "Patient Name: ..." or "Address: ...").
            if patient_name == txt:
                standalone_dups += 1
        
        if standalone_dups > 1:
            issues.append(f"Patient name appears as standalone duplicate {standalone_dups} times")

    return issues


def _clamp_statement_filters(filter_config: Optional[Dict[str, float]]) -> Dict[str, float]:
    base = dict(filter_config or {})
    # Keep only mild, OCR-safe effects for this template family.
    capped = {
        "DirtyRollers": min(float(base.get("DirtyRollers", 0.0)), 0.12),
        "LightingGradient": min(float(base.get("LightingGradient", 0.0)), 0.10),
        "BrightnessTexturize": min(float(base.get("BrightnessTexturize", 0.0)), 0.08),
    }
    # Ensure at least one subtle effect if caller enables filtering with empty config.
    if all(v <= 0 for v in capped.values()):
        capped["DirtyRollers"] = 0.08
    return {k: v for k, v in capped.items() if v > 0}


def _pick_services(
    services: List[MedicalService],
    rng: random.Random,
    min_count: int = 1,
    max_count: int = 4,
) -> List[MedicalService]:
    count = rng.randint(min_count, max(max_count, min_count))
    if not services:
        return []

    categorized = _categorize_services(services)
    categories = [k for k, v in categorized.items() if v]
    if not categories:
        return rng.sample(services, k=min(count, len(services)))

    # Weighted by available options to keep natural distribution.
    primary = rng.choices(categories, weights=[len(categorized[c]) for c in categories], k=1)[0]
    primary_pool = categorized[primary]

    picked: List[MedicalService] = []
    if primary_pool:
        take = min(count, len(primary_pool))
        picked.extend(rng.sample(primary_pool, k=take))

    # Fill remainder from secondary pools if primary category is exhausted.
    if len(picked) < count:
        remainder_pool = [s for s in services if s not in picked]
        if remainder_pool:
            needed = min(count - len(picked), len(remainder_pool))
            picked.extend(rng.sample(remainder_pool, k=needed))

    # Introduce bounded cross-category variation for realism without nonsense mixes.
    if len(picked) >= 3 and rng.random() < 0.2:
        secondary_choices = [s for s in services if _service_category(s.service_name) != primary and s not in picked]
        if secondary_choices:
            picked[-1] = rng.choice(secondary_choices)

    return picked


def _normalize_run_id(run_id: Optional[str], seed: Optional[int]) -> str:
    if run_id:
        return run_id
    if seed is not None:
        return f"run_seed_{seed}"
    return f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}"


def _make_ground_truth(
    sample_rng: random.Random,
    sample_faker: Faker,
    services: List[MedicalService],
    prompt: Optional[str] = None,
) -> Dict[str, Any]:
    is_statement = _is_statement_template(prompt)
    min_lines = 8 if is_statement else 2
    max_lines = 12 if is_statement else 5
    picked = _pick_services(services, sample_rng, min_count=min_lines, max_count=max_lines)
    total = sum([s.service_price for s in picked], Decimal("0.00"))
    benefit_ratio = Decimal(str(sample_rng.uniform(0.15, 0.55)))
    benefit = (total * benefit_ratio).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    balance = (total - benefit).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    main_service = picked[0]

    return {
        "date": sample_faker.date_between(start_date="-120d", end_date="today").strftime("%Y-%m-%d"),
        "patient_name": sample_faker.name(),
        "philhealth_number": _philhealth_number(sample_rng),
        "diagnosis_code": _icd10_code(sample_rng),
        "procedure_code": _procedure_code(sample_rng),
        "total_amount": _fmt_amount(total),
        "philhealth_benefit": _fmt_amount(benefit),
        "balance_due": _fmt_amount(balance),
        "service_name": main_service.service_name,
        "service_origin": main_service.service_origin,
        "_picked_services": [
            {
                "service_name": s.service_name,
                "service_price": _fmt_amount(s.service_price),
            }
            for s in picked
        ],
        "_table_total_amount": _fmt_amount(total),
    }


def _tokenize(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (text or "").lower())).strip()


def _resolve_gt_key(keyspace: str) -> Optional[str]:
    keyspace = _tokenize(keyspace)
    if not keyspace:
        return None

    key_tokens = set(keyspace.split())
    best_key: Optional[str] = None
    best_score = -1

    for gt_key, aliases in TOKEN_ALIASES.items():
        for alias in aliases:
            alias_norm = _tokenize(alias)
            if not alias_norm:
                continue

            alias_tokens = alias_norm.split()
            if len(alias_tokens) == 1:
                matched = alias_tokens[0] in key_tokens
            else:
                matched = alias_norm in keyspace

            if not matched:
                continue

            score = (len(alias_tokens) * 10) + len(alias_norm)
            if score > best_score:
                best_score = score
                best_key = gt_key

    return best_key


def _randomize_structural_text(
    source_content: str,
    rng: random.Random,
    faker: Faker,
    gt: Dict[str, Any],
) -> str:
    text = (source_content or "").strip()
    if not text:
        return text

    lowered = text.lower()
    if "name of patient" in lowered:
        return f"Name of Patient: {gt.get('patient_name') or faker.name()}"
    if "procedure done" in lowered:
        return f"Procedure done: {gt.get('service_name') or 'Medical Service'}"

    if ":" in text and "date" in lowered and gt.get("date"):
        label = text.split(":", 1)[0].strip()
        return f"{label}: {gt['date']}"

    replacements = [
        (
            r"\bPatient\s*No\.?\s*:\s*[^\n]+",
            lambda _m: f"Patient No.: {rng.randint(1000000, 99999999)}",
        ),
        (
            r"\bSA\s*:\s*[A-Za-z0-9\-]+",
            lambda _m: f"SA: P{rng.randint(100000000, 999999999)}",
        ),
        (
            r"\bRoom\s*No\.?\s*:\s*\d+",
            lambda _m: f"Room No.: {rng.randint(100, 999)}",
        ),
        (
            r"\bTelephone\s*No\.?\s*:\s*[^\n]+",
            lambda _m: f"Telephone No.: {faker.numerify('###-####')}",
        ),
        (
            r"\bTIME\s*:\s*[^\n]+",
            lambda _m: f"TIME: {rng.randint(1, 12)}:{rng.choice(['00', '15', '30', '45'])}{rng.choice(['AM', 'PM'])}",
        ),
        (
            r"\bPatient\s*Name\s*:\s*[^\n]+",
            lambda _m: f"Patient Name: {gt.get('patient_name') or faker.name()}",
        ),
        (
            r"\bAddress\s*:\s*[^\n]+",
            lambda _m: f"Address: {faker.street_address()}, {faker.city()}",
        ),
        (
            r"\bDate\s*admitted\s*:\s*[^\n]+",
            lambda _m: f"Date admitted: {faker.date_between(start_date='-40d', end_date='-5d').strftime('%b %d, %Y').upper()}",
        ),
        (
            r"\bDate\s*discharge\s*:\s*[^\n]+",
            lambda _m: f"Date discharge: {faker.date_between(start_date='-5d', end_date='today').strftime('%b %d, %Y').upper()}",
        ),
        (
            r"\bAttending\s*Physician\s*:\s*[^\n]+",
            lambda _m: f"Attending Physician: Dr. {faker.last_name()}",
        ),
        (
            r"\bResponsible\s*party\s*:\s*[^\n]+",
            lambda _m: f"Responsible party: {faker.name()}",
        ),
        (
            r"\bTIN\b[:\s]*[0-9\-]+",
            lambda _m: f"TIN {faker.numerify('###-###-###-000')}",
        ),
    ]

    updated = text
    for pattern, repl in replacements:
        updated = re.sub(pattern, repl, updated, flags=re.IGNORECASE)
    return updated


def _is_detached_numeric(source_content: str, keyspace: str) -> bool:
    text = (source_content or "").strip()
    if not text:
        return False
    if ":" in text:
        return False
    if any(k in keyspace for k in ["amount", "total", "balance", "due", "table", "charges"]):
        return False
    # orphaned values like 466.24 or 2025-12-20
    if re.fullmatch(r"\d{1,6}\.\d{2}", text):
        return True
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return True
    return False


def _fallback_value_for_unmapped(
    keyspace: str,
    rng: random.Random,
    faker: Faker,
    gt: Dict[str, Any],
) -> str:
    if "name" in keyspace:
        return faker.name()
    if "date" in keyspace:
        return str(gt.get("date") or faker.date_this_year().strftime("%Y-%m-%d"))
    if "amount" in keyspace or "total" in keyspace or "balance" in keyspace:
        val = Decimal(str(rng.uniform(100, 15000))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return _fmt_amount(val)
    if "code" in keyspace:
        return str(rng.randint(10000, 99999))
    if "hospital" in keyspace or "provider" in keyspace:
        return gt.get("service_origin") or faker.company()
    if any(k in keyspace for k in ["statement", "account", "bill"]):
        return "STATEMENT OF ACCOUNT"
    if any(k in keyspace for k in ["charges", "service", "item", "description"]):
        return "HOSPITAL SERVICE CHARGE"
    if any(k in keyspace for k in ["amount", "total", "balance", "due"]):
        return gt.get("total_amount") or "0.00"
    if "doctor" in keyspace or "physician" in keyspace:
        return "Attending Physician"
    if "patient" in keyspace:
        return gt.get("patient_name") or faker.name()
    return "Billing Detail"


def _fill_layout_deterministically(
    layout: ReportLabLayout,
    gt: Dict[str, Any],
    sample_rng: random.Random,
    sample_faker: Faker,
    strict_statement: bool = False,
) -> ReportLabLayout:
    table_boxes: List[Dict[str, float]] = []

    for el in layout.elements:
        if el.type.lower() == "table":
            picked_services = gt.get("_picked_services") or []
            table_rows = [["Description", "Amount"]]

            # Fit rows to table height to avoid clipping at the bottom.
            row_height = max((el.size or 10.0) * 1.6, 14.0)
            total_capacity = max(3, int((el.h or 0) / row_height))
            max_service_rows = max(1, total_capacity - 2)  # header + total
            if isinstance(picked_services, list):
                picked_services = picked_services[:max_service_rows]

            if isinstance(picked_services, list):
                for svc in picked_services:
                    if not isinstance(svc, dict):
                        continue
                    table_rows.append(
                        [
                            str(svc.get("service_name") or "Service Item"),
                            str(svc.get("service_price") or "0.00"),
                        ]
                    )

            if len(table_rows) == 1:
                table_rows.append([str(gt.get("service_name") or "Service Item"), str(gt.get("total_amount") or "0.00")])

            table_rows.append(["TOTAL", str(gt.get("_table_total_amount") or gt.get("total_amount") or "0.00")])
            el.value = table_rows
            table_boxes.append({"x": el.x, "y": el.y, "w": el.w, "h": el.h})
            continue

        placeholder = _tokenize(el.placeholder or "")
        source_text = _tokenize(el.source_content or "")
        keyspace = f"{placeholder} {source_text}".strip()

        gt_key = _resolve_gt_key(keyspace)
        if gt_key and gt.get(gt_key) is not None:
            el.value = str(gt[gt_key])
            continue

        # Preserve observed structural labels from the reference layout when no mapping is found.
        if not (el.value or "").strip() and el.type.lower() in ["text", "string"]:
            if _is_detached_numeric(str(el.source_content or ""), keyspace):
                # Explicitly suppress detached numeric fragments outside bill rows/totals.
                el.value = ""
                continue
            if (el.source_content or "").strip():
                el.value = _randomize_structural_text(str(el.source_content), sample_rng, sample_faker, gt)
            else:
                # Use billing-safe fallback text; avoid lorem-like random words.
                el.value = _fallback_value_for_unmapped(keyspace, sample_rng, sample_faker, gt)

    # Remove stray text overlays that fall inside table bounding boxes.
    for el in layout.elements:
        if el.type.lower() not in ["text", "string"]:
            continue
        if not (el.value or "").strip():
            continue
        cx = el.x + (el.w or 0) / 2
        cy = el.y + (el.h or 0) / 2
        inside_table = any(
            (box["x"] <= cx <= box["x"] + box["w"]) and (box["y"] <= cy <= box["y"] + box["h"])
            for box in table_boxes
        )
        if inside_table:
            el.value = ""

    if strict_statement:
        _enforce_statement_patient_block(layout, gt, sample_rng, sample_faker)

    return layout


def _stable_sample_seed(base_seed: Optional[int], run_key: str, sample_index: int) -> int:
    if base_seed is not None:
        return base_seed + sample_index
    digest = hashlib.sha256(f"{run_key}:{sample_index}".encode("utf-8")).hexdigest()
    return int(digest[:8], 16)


def _run_level_validate(jsonl_path: str) -> List[str]:
    issues: List[str] = []
    rows = _read_jsonl_rows(jsonl_path)
    ids = set()

    for row in rows:
        sid = row.get("sample_id")
        if sid in ids:
            issues.append(f"Duplicate sample_id in JSONL: {sid}")
        ids.add(sid)

        image_path = row.get("image_path")
        if image_path and not os.path.exists(image_path):
            issues.append(f"Missing image_path target: {image_path}")

    return issues


def _validate_json_row(row: Dict[str, Any], image_abs_path: str) -> None:
    required_top = [
        "sample_id",
        "source_dataset",
        "split",
        "is_synthetic",
        "seed",
        "image_path",
        "metadata",
        "ground_truth",
    ]
    missing_top = [k for k in required_top if k not in row]
    if missing_top:
        raise ValueError(f"Missing top-level keys: {missing_top}")

    gt = row["ground_truth"]
    missing_gt = [k for k in REQUIRED_GT_KEYS if k not in gt]
    if missing_gt:
        raise ValueError(f"Missing ground_truth keys: {missing_gt}")

    for k in ["total_amount", "philhealth_benefit", "balance_due"]:
        if gt[k] is not None and not re.match(r"^\d+\.\d{2}$", str(gt[k])):
            raise ValueError(f"Invalid decimal amount in ground_truth.{k}: {gt[k]}")

    if not os.path.exists(image_abs_path):
        raise ValueError(f"image_path target missing: {image_abs_path}")


def _atomic_append_json_line(path: str, payload: Dict[str, Any]) -> None:
    line = json.dumps(payload, ensure_ascii=False)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(line + "\n")
        f.flush()
        os.fsync(f.fileno())


def _atomic_write_manifest(path: str, rows: List[Dict[str, Any]]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix="manifest_", suffix=".json", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def _pdf_to_png(pdf_bytes: bytes, output_png_path: str, dpi: int = 200) -> None:
    if not PDF2IMAGE_AVAILABLE:
        raise RuntimeError("pdf2image is required to derive PNG from generated PDF")

    pages = convert_from_bytes(pdf_bytes, dpi=dpi)
    if not pages:
        raise RuntimeError("PDF to image conversion returned zero pages")
    pages[0].save(output_png_path, format="PNG")


def generate_synthetic_billing_batch(
    sample_count: int,
    seed: Optional[int],
    prompt: Optional[str],
    mode: str,
    reference_image: bytes,
    benchmark_sql_path: str,
    apply_filter: bool = False,
    filter_config: Optional[Dict[str, float]] = None,
    variability: float = 0.5,
    template_cycle: Optional[List[int]] = None,
    run_id: Optional[str] = None,
    resume: bool = False,
    reset_outputs: bool = False,
) -> Dict[str, Any]:
    if sample_count <= 0:
        raise ValueError("sample_count must be >= 1")
    if not reference_image:
        raise ValueError("reference_image is required for one-pass inference flow")

    paths = _ensure_dirs()
    jsonl_path = os.path.join(paths["jsonl_dir"], "train.raw.jsonl")
    run_manifest_path = os.path.join(paths["manifest_dir"], "run_manifest.json")

    if reset_outputs:
        _reset_output_artifacts(paths, jsonl_path, run_manifest_path)

    existing_indices = _existing_sample_indices(paths, jsonl_path)
    if existing_indices and not resume and not reset_outputs:
        raise ValueError(
            "Existing synthetic outputs detected. Use resume=true to continue or reset_outputs=true to start fresh."
        )

    start_index = (max(existing_indices) + 1) if (resume and existing_indices) else 1

    resolved_run_id = _normalize_run_id(run_id, seed)
    services = _load_services_from_sql(benchmark_sql_path)
    statement_template = _is_statement_template(prompt)
    qc_gate_target = 5 if statement_template and sample_count > 5 else 0
    qc_failed = False

    # One inference pass only.
    inferred_manifest: DocumentManifest = generate_schema(
        prompt=prompt or "Generate medical billing layout",
        reference_image=reference_image,
        mode=mode,
        field_bank=None,
    )

    generated = 0
    failed = 0
    skipped = 0
    failed_samples: List[Dict[str, Any]] = []
    manifest_rows: List[Dict[str, Any]] = []
    seen_sample_ids = set()

    for offset in range(sample_count):
        if qc_failed:
            skipped += 1
            continue
        i = start_index + offset
        sid = _sample_id(i)
        if sid in seen_sample_ids:
            failed += 1
            failed_samples.append({"sample_id": sid, "error": "duplicate sample_id"})
            continue
        if i in existing_indices:
            skipped += 1
            manifest_rows.append(
                {
                    "sample_id": sid,
                    "status": "skipped",
                    "reason": "already exists",
                }
            )
            continue
        seen_sample_ids.add(sid)

        sample_seed = _stable_sample_seed(seed, resolved_run_id, i)
        sample_rng = random.Random(sample_seed)
        sample_faker = Faker("en_PH")
        sample_faker.seed_instance(sample_seed)

        rel_pdf_path = os.path.join("synthetic", "pdfs", "train", f"{sid}.pdf").replace("\\", "/")
        rel_img_path = os.path.join("synthetic", "images", "train", f"{sid}.png").replace("\\", "/")
        abs_pdf_path = os.path.join(paths["pdf_dir"], f"{sid}.pdf")
        abs_img_path = os.path.join(paths["image_dir"], f"{sid}.png")

        gt = _make_ground_truth(sample_rng, sample_faker, services, prompt=prompt)
        template_id = 1
        if template_cycle:
            template_id = template_cycle[(i - 1) % len(template_cycle)]

        row = {
            "sample_id": sid,
            "source_dataset": "paige_synthetic",
            "split": "train",
            "is_synthetic": True,
            "seed": sample_seed,
            "image_path": rel_img_path,
            "metadata": {
                "template_id": template_id,
                "generator": "faker_fil_PH+nemotron_mini_4b_q4+reportlab+augraphy",
                "source_reference_id": f"{resolved_run_id}:{i}",
                "notes": "Synthetic sample generated in paired mode.",
            },
            "ground_truth": {
                "date": gt.get("date"),
                "patient_name": gt.get("patient_name"),
                "philhealth_number": gt.get("philhealth_number"),
                "diagnosis_code": gt.get("diagnosis_code"),
                "procedure_code": gt.get("procedure_code"),
                "total_amount": gt.get("total_amount"),
                "philhealth_benefit": gt.get("philhealth_benefit"),
                "balance_due": gt.get("balance_due"),
            },
        }

        # Atomic sample generation: write temp artifacts first.
        tmp_pdf = abs_pdf_path + ".tmp"
        tmp_png = abs_img_path + ".tmp"

        try:
            sample_manifest = copy.deepcopy(inferred_manifest)
            layout = build_template(sample_manifest)
            filled_layout = _fill_layout_deterministically(
                layout,
                gt,
                sample_rng,
                sample_faker,
                strict_statement=statement_template,
            )

            if statement_template:
                quality_issues = _validate_statement_patient_block(filled_layout, gt)
                if quality_issues:
                    raise ValueError("; ".join(quality_issues))

            pdf_bytes = build_document(filled_layout)

            if apply_filter:
                actual_filters = filter_config or {"DirtyRollers": 0.3}
                effective_variability = variability
                if statement_template:
                    # Keep this template mild and OCR-safe.
                    effective_variability = max(0.25, min(0.35, float(variability)))
                    actual_filters = _clamp_statement_filters(actual_filters)
                pdf_bytes = render(
                    pdf_bytes=pdf_bytes,
                    filter_config=actual_filters,
                    variability=effective_variability,
                )

            with open(tmp_pdf, "wb") as f:
                f.write(pdf_bytes)
                f.flush()
                os.fsync(f.fileno())

            _pdf_to_png(pdf_bytes, tmp_png, dpi=200)

            os.replace(tmp_pdf, abs_pdf_path)
            os.replace(tmp_png, abs_img_path)

            _validate_json_row(row, abs_img_path)
            _atomic_append_json_line(jsonl_path, row)

            manifest_rows.append(
                {
                    "sample_id": sid,
                    "seed": sample_seed,
                    "pdf_path": rel_pdf_path,
                    "image_path": rel_img_path,
                    "status": "generated",
                }
            )
            generated += 1
        except Exception as e:
            failed += 1
            failed_samples.append({"sample_id": sid, "error": str(e)})
            for cleanup in [tmp_pdf, tmp_png, abs_pdf_path, abs_img_path]:
                if os.path.exists(cleanup):
                    try:
                        os.remove(cleanup)
                    except OSError:
                        pass
            manifest_rows.append(
                {
                    "sample_id": sid,
                    "seed": sample_seed,
                    "status": "failed",
                    "error": str(e),
                }
            )

            # QC gate: for large statement-template runs, fail-fast if first 5 samples are not clean.
            if statement_template and qc_gate_target and offset < qc_gate_target:
                qc_failed = True

    _atomic_write_manifest(run_manifest_path, manifest_rows)

    pdf_count = len([n for n in os.listdir(paths["pdf_dir"]) if n.lower().endswith(".pdf")])
    image_count = len([n for n in os.listdir(paths["image_dir"]) if n.lower().endswith(".png")])
    run_issues = _run_level_validate(jsonl_path)
    status = "completed" if failed == 0 and len(run_issues) == 0 and generated == sample_count else "partial"

    return {
        "status": status,
        "generated_count": generated,
        "skipped_count": skipped,
        "failed_count": failed,
        "failed_samples": failed_samples,
        "run_issues": run_issues,
        "jsonl_path": jsonl_path,
        "pdf_count": pdf_count,
        "image_count": image_count,
        "output_paths": {
            "pdf_dir": paths["pdf_dir"],
            "image_dir": paths["image_dir"],
            "jsonl_path": jsonl_path,
            "run_manifest_path": run_manifest_path,
        },
    }
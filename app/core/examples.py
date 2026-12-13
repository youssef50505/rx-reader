"""مكتبة التصحيحات (القسم 8 من المواصفات).

دي أهم حاجة في النظام: النظام بيتحسن من تصحيحات المستخدم، مش من تدريب موديل.
كل روشتة تتصحح بتتخزن كمثال، والفرق (diff) هو اللي بيوجه اختيار الأمثلة.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.contract import FIELDS, Medicine, Reading, dump_contract
from app.core.normalize import field_key

MAX_LIBRARY = 500
IMAGE_CONSENTS = {"synthetic", "written_by_colleague"}
ALLOWED_CONSENTS = IMAGE_CONSENTS | {"none"}

_ARABIC_LETTERS = re.compile(r"[\u0600-\u06FF]")
_LATIN_LETTERS = re.compile(r"[A-Za-z]")

FINAL_LINE = "Now read the attached image and return the block."
FEWSHOT_HEADER = (
    "Here are correct answers for similar pages. "
    "Follow the same format and the same level of caution."
)


@dataclass
class ExampleStore:
    directory: Path
    max_library: int = MAX_LIBRARY

    def __post_init__(self) -> None:
        self.directory = Path(self.directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    # --- التخزين ---
    def _paths(self) -> list[Path]:
        return sorted(p for p in self.directory.glob("ex-*.json") if p.is_file())

    def records(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for path in self._paths():
            try:
                out.append(json.loads(path.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, OSError):
                continue
        return out

    def next_id(self) -> str:
        highest = 0
        for path in self._paths():
            match = re.match(r"ex-(\d+)", path.stem)
            if match:
                highest = max(highest, int(match.group(1)))
        return f"ex-{highest + 1:06d}"

    def save(self, record: dict[str, Any]) -> dict[str, Any]:
        path = self.directory / f"{record['id']}.json"
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        self._enforce_cap()
        return record

    def _enforce_cap(self) -> None:
        """سقف المكتبة: الأقدم اللي اتغطى بأمثلة أحدث بيتشال."""
        paths = self._paths()
        if len(paths) <= self.max_library:
            return
        removable = []
        for path in paths:
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                path.unlink(missing_ok=True)
                continue
            removable.append((record.get("created_at", ""), path))
        removable.sort(key=lambda item: item[0])
        for _created, path in removable[: len(paths) - self.max_library]:
            # السجل وصورته بيشيلوا مع بعض: صورة أسئلتها اتمسحت بيانات ملهاش لازمة
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                record = {}
            self._remove_image(record.get("image_path"))
            path.unlink(missing_ok=True)

    def _remove_image(self, image_path: Any) -> None:
        """بيمسح صورة المثال بس لو جوّه مجلد المكتبة (مش أي مسار على الجهاز)."""
        if not image_path:
            return
        try:
            candidate = Path(str(image_path))
            if not candidate.is_absolute():
                # المسار في السجل ممكن يكون نسبي لمجلد المكتبة
                candidate = self.directory / candidate
            candidate = candidate.resolve()
            root = self.directory.resolve()
        except OSError:
            return
        if candidate.parent != root:
            return
        candidate.unlink(missing_ok=True)


def arabic_ratio(text: str) -> float:
    arabic = len(_ARABIC_LETTERS.findall(text))
    latin = len(_LATIN_LETTERS.findall(text))
    total = arabic + latin
    return round(arabic / total, 3) if total else 0.0


def compute_features(
    reading: Reading,
    layout: str = "unknown",
    doctor_style: str | None = None,
) -> dict[str, Any]:
    """features بتتحسب تلقائيًا: عدد السطور، نسبة العربي، شكل الورقة، أسلوب الدكتور."""
    text = " ".join(
        " ".join(m.as_dict().values()) for m in reading.medicines
    ) + " " + " ".join(reading.unclear) + " " + reading.notes
    return {
        "lines": len(reading.medicines),
        "arabic_ratio": arabic_ratio(text),
        "layout": layout,
        "doctor_style": doctor_style,
    }


def diff_results(model_result: dict, corrected_result: dict) -> list[dict[str, Any]]:
    """الفرق بين قراءة النظام وقراءة المستخدم: أهم جزء في السجل."""
    rows: list[dict[str, Any]] = []
    model_medicines = model_result.get("medicines") or []
    corrected_medicines = corrected_result.get("medicines") or []
    for index in range(max(len(model_medicines), len(corrected_medicines))):
        before = model_medicines[index] if index < len(model_medicines) else {}
        after = corrected_medicines[index] if index < len(corrected_medicines) else {}
        for field in FIELDS:
            old = (before.get(field) or "").strip()
            new = (after.get(field) or "").strip()
            if old != new:
                rows.append({"line": index + 1, "field": field, "from": old, "to": new})
    old_unclear = {field_key(x) for x in (model_result.get("unclear") or [])}
    new_unclear = {field_key(x) for x in (corrected_result.get("unclear") or [])}
    for text in sorted(new_unclear - old_unclear):
        rows.append({"line": 0, "field": "unclear", "from": "", "to": text})
    for text in sorted(old_unclear - new_unclear):
        rows.append({"line": 0, "field": "unclear", "from": text, "to": ""})
    old_notes = (model_result.get("notes") or "").strip()
    new_notes = (corrected_result.get("notes") or "").strip()
    if old_notes != new_notes:
        rows.append({"line": 0, "field": "notes", "from": old_notes, "to": new_notes})
    return rows


def select_examples(
    records: list[dict[str, Any]],
    features: dict[str, Any],
    max_examples: int = 3,
    use_features: bool = True,
) -> list[dict[str, Any]]:
    """اختيار الأمثلة للصورة الجديدة (القسم 8).

    1. الأمثلة اللي فيها تصحيح (diff مش فاضي) الأول، لأن الأمثلة اللي النظام
       كان صح فيها أصلاً مش بتعلّم حاجة.
    2. نفس الدكتور/العيادة، بعدين نفس نسبة العربي، بعدين نفس عدد السطور.
    3. ممنوع مثالين من نفس الدكتور في نفس الطلب.
    """
    if not records:
        return []

    with_diff = [r for r in records if r.get("diff")]
    pool = with_diff or records

    if not use_features:
        # مفيش تشابه معروف قبل القراءة: آخر الأمثلة اللي فيها تصحيح (خطوة 3)
        ordered = sorted(pool, key=_recency)
        return ordered[:max_examples]

    doctor = features.get("doctor_style")
    target_ratio = float(features.get("arabic_ratio") or 0)
    target_lines = int(features.get("lines") or 0)

    def sort_key(record: dict[str, Any]) -> tuple:
        rec_features = record.get("features") or {}
        same_doctor = 0 if (doctor and rec_features.get("doctor_style") == doctor) else 1
        ratio_gap = abs(float(rec_features.get("arabic_ratio") or 0) - target_ratio)
        lines_gap = abs(int(rec_features.get("lines") or 0) - target_lines)
        return (same_doctor, round(ratio_gap, 3), lines_gap, _recency(record))

    ranked = sorted(pool, key=sort_key)

    chosen: list[dict[str, Any]] = []
    used_doctors: set[str] = set()
    for record in ranked:
        style = (record.get("features") or {}).get("doctor_style")
        if style and style in used_doctors:
            continue
        chosen.append(record)
        if style:
            used_doctors.add(style)
        if len(chosen) >= max_examples:
            break
    return chosen


def _recency(record: dict[str, Any]) -> float:
    """الأحدث الأول عند التعادل."""
    created = record.get("created_at") or ""
    try:
        return -datetime.fromisoformat(created).timestamp()
    except ValueError:
        return 0.0


def build_fewshot_block(examples: list[dict[str, Any]], store: ExampleStore | None = None) -> tuple[str, list[bytes]]:
    """بلوك الأمثلة اللي بيتحط قبل آخر سطر في الـ prompt.

    بيرجع (النص، صور الأمثلة اللي مسموح تتبعت). مثال consent=none بيتبعت
    نصه بس من غير صورته.
    """
    lines: list[str] = [FEWSHOT_HEADER, ""]
    images: list[bytes] = []
    for index, record in enumerate(examples, start=1):
        consent = record.get("consent") or "none"
        image_path = record.get("image_path")
        image_bytes: bytes | None = None
        if consent in IMAGE_CONSENTS and image_path and store is not None:
            # الصورة بتتبعت بس لو جوّه مجلد المكتبة: مسار برّه المجلد مش محل ثقة
            path = Path(image_path)
            if not path.is_absolute():
                path = store.directory / path.name
            try:
                resolved = path.resolve()
                if resolved.parent == store.directory.resolve() and resolved.exists():
                    image_bytes = resolved.read_bytes()
            except OSError:
                image_bytes = None
        label = "image attached" if image_bytes is not None else "no image, text only"
        lines.append(f"EXAMPLE {index} ({label})")
        lines.append(dump_contract(_reading_from(record.get("corrected_result") or {})))
        lines.append("")
        if image_bytes is not None:
            images.append(image_bytes)
    lines.append(FINAL_LINE)
    return "\n".join(lines), images


def _reading_from(result: dict[str, Any]) -> Reading:
    medicines = [
        Medicine(**{field: (item.get(field) or "") for field in FIELDS})
        for item in (result.get("medicines") or [])
    ]
    return Reading(
        medicines=medicines,
        unclear=[str(x) for x in (result.get("unclear") or [])],
        notes=str(result.get("notes") or ""),
    )


def build_prompt(base_prompt: str, examples: list[dict[str, Any]], store: ExampleStore | None = None) -> tuple[str, list[bytes]]:
    """الـ prompt الأساسي زي ما هو، وبلوك الأمثلة بس هو اللي بيتغير."""
    if not examples:
        return base_prompt, []
    block, images = build_fewshot_block(examples, store)
    index = base_prompt.rfind(FINAL_LINE)
    if index == -1:
        return base_prompt.rstrip() + "\n\n" + block + "\n", images
    return base_prompt[:index].rstrip() + "\n\n" + block + "\n", images


def stats(records: list[dict[str, Any]]) -> dict[str, Any]:
    by_consent: dict[str, int] = {}
    by_layout: dict[str, int] = {}
    by_doctor: dict[str, int] = {}
    with_diff = 0
    last: str | None = None
    for record in records:
        consent = record.get("consent") or "none"
        by_consent[consent] = by_consent.get(consent, 0) + 1
        features = record.get("features") or {}
        layout = features.get("layout") or "unknown"
        by_layout[layout] = by_layout.get(layout, 0) + 1
        style = features.get("doctor_style")
        if style:
            by_doctor[style] = by_doctor.get(style, 0) + 1
        if record.get("diff"):
            with_diff += 1
        created = record.get("created_at")
        if created and (last is None or created > last):
            last = created
    return {
        "count": len(records),
        "with_diff": with_diff,
        "by_consent": by_consent,
        "by_layout": by_layout,
        "by_doctor_style": by_doctor,
        "last_corrected_at": last,
        "cap": MAX_LIBRARY,
    }


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

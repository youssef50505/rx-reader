"""عقد الـ JSON (القسم 5 من المواصفات).

كل provider بيرجع نفس الشكل. أي استجابة مش بتطابق الشكل ده بتتحسب فاشلة.
ممنوع نصحح بالتخمين: مفتاح ناقص = فشل، مفتاح زيادة = يتشال ويتسجل في اللوج.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

BEGIN = "RX_BEGIN"
END = "RX_END"

FIELDS = ("name", "strength", "form", "dose", "frequency", "duration")

# الشكل الدوائي: قايمة مقفولة زي ما المواصفات بتقول
FORM_CODES = (
    "Tab",
    "Cap",
    "Syr",
    "Susp",
    "Oint",
    "Creme",
    "Drops",
    "Inj",
    "Supp",
    "Inh",
)


class ContractError(ValueError):
    """استجابة مش بتطابق العقد."""


@dataclass(frozen=True)
class Medicine:
    name: str = ""
    strength: str = ""
    form: str = ""
    dose: str = ""
    frequency: str = ""
    duration: str = ""

    def as_dict(self) -> dict[str, str]:
        return {f: getattr(self, f) for f in FIELDS}


@dataclass
class Reading:
    medicines: list[Medicine] = field(default_factory=list)
    unclear: list[str] = field(default_factory=list)
    notes: str = ""
    stripped_keys: list[str] = field(default_factory=list)
    raw: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "medicines": [m.as_dict() for m in self.medicines],
            "unclear": list(self.unclear),
            "notes": self.notes,
        }

    @property
    def is_empty(self) -> bool:
        return not self.medicines


_FENCE_LINE = re.compile(r"(?m)^[ \t]*```[A-Za-z0-9_+.-]*[ \t]*$")


def _strip_fences(text: str) -> str:
    """يشيل سطور ``` و```json. الشبكة (fence) مش جزء من الـ JSON."""
    return _FENCE_LINE.sub("", text)


def _json_objects(text: str) -> list[str]:
    """كل كائن JSON على المستوى الأعلى، بترتيب ظهوره، من غير ما يتأثر بأقواس جوه النصوص."""
    objects: list[str] = []
    depth = 0
    start = -1
    in_string = False
    escaped = False
    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            if depth == 0:
                start = index
            depth += 1
        elif char == "}" and depth:
            depth -= 1
            if depth == 0 and start >= 0:
                objects.append(text[start : index + 1])
                start = -1
    return objects


def _candidates(raw: str) -> list[str]:
    """الأشكال اللي بنقبل نلاقي فيها العقد، بالأولوية.

    الشكل المطلوب في الـ prompt هو RX_BEGIN..RX_END، بس الموديلات بترجع كمان
    JSON عريان (خصوصًا لما نشغّل JSON mode)، أو JSON جوه ```json، أو كلام
    حوالين الـ JSON. كل دول عقد صالح، والفرق شكل مش معنى.
    """
    text = _strip_fences((raw or "").replace("\ufeff", "")).strip()
    found: list[str] = []
    if BEGIN in text:
        after = text.split(BEGIN, 1)[1]
        # RX_END ممكن يكون ناقص (رد مقطوع أو موديل نسيه): نجرب اللي بعد BEGIN
        found.append(after.split(END, 1)[0].strip() if END in after else after.strip())
    found.extend(_json_objects(text))
    found.append(text)
    unique: list[str] = []
    seen: set[str] = set()
    for item in found:
        if item and item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def describe_shape(raw: str) -> str:
    """وصف شكل الرد من غير أي محتوى روشتة، عشان يتسجل في اللوج بأمان."""
    text = raw or ""
    return (
        f"len={len(text)}, has_begin={BEGIN in text}, has_end={END in text}, "
        f"fenced={'```' in text}, json_objects={len(_json_objects(text))}, "
        f"first_brace={text.find('{')}"
    )


def extract_block(raw: str) -> str:
    """يرجّع نص الـ JSON من الرد، سواء كان جوه العلامات أو عريان أو في ```."""
    if not raw or not raw.strip():
        raise ContractError("empty response")
    for candidate in _candidates(raw):
        try:
            if isinstance(json.loads(candidate), dict):
                return candidate
        except json.JSONDecodeError:
            continue
    raise ContractError(f"no JSON object in reply ({describe_shape(raw)})")


def _require_str(obj: dict[str, Any], key: str, where: str) -> str:
    if key not in obj:
        raise ContractError(f"{where}: missing key {key!r}")
    value = obj[key]
    if value is None:
        raise ContractError(f"{where}: key {key!r} is null, must be a string")
    if not isinstance(value, str):
        raise ContractError(f"{where}: key {key!r} is not a string")
    return value.strip()


def _reading_from_dict(data: dict[str, Any], raw: str) -> Reading:
    """التحقق الصارم من الحمولة نفسها (القسم 5): مفتاح ناقص = فشل."""
    for key in ("medicines", "unclear", "notes"):
        if key not in data:
            raise ContractError(f"missing top-level key {key!r}")

    raw_medicines = data["medicines"]
    if not isinstance(raw_medicines, list):
        raise ContractError("'medicines' is not a list")

    stripped: list[str] = []
    medicines: list[Medicine] = []
    for index, item in enumerate(raw_medicines):
        where = f"medicines[{index}]"
        if not isinstance(item, dict):
            raise ContractError(f"{where} is not an object")
        extra = sorted(set(item) - set(FIELDS))
        if extra:
            stripped.extend(f"{where}.{k}" for k in extra)
        values = {f: _require_str(item, f, where) for f in FIELDS}
        medicines.append(Medicine(**values))

    unclear_raw = data["unclear"]
    if not isinstance(unclear_raw, list) or any(
        not isinstance(x, str) for x in unclear_raw
    ):
        raise ContractError("'unclear' is not a list of strings")

    notes = data["notes"]
    if not isinstance(notes, str):
        raise ContractError("'notes' is not a string")

    extra_top = sorted(set(data) - {"medicines", "unclear", "notes"})
    if extra_top:
        stripped.extend(extra_top)

    return Reading(
        medicines=medicines,
        unclear=[u.strip() for u in unclear_raw if u.strip()],
        notes=notes.strip(),
        stripped_keys=stripped,
        raw=raw,
    )


def parse_reading(raw: str) -> Reading:
    """يحوّل نص الـ provider لـ Reading صالح، أو يرفع ContractError.

    الشكل مش شرط: علامات RX_BEGIN/RX_END أو JSON عريان أو ```json كلهم
    مقبولين. اللي مش مقبول هو حمولة ناقصة أو مفيش JSON خالص.
    """
    if not raw or not raw.strip():
        raise ContractError("empty response")

    reasons: list[str] = []
    for candidate in _candidates(raw):
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError as exc:
            reasons.append(f"invalid JSON: {exc.msg}")
            continue
        if not isinstance(data, dict):
            reasons.append("top level is not an object")
            continue
        try:
            return _reading_from_dict(data, raw)
        except ContractError as exc:
            reasons.append(str(exc))

    detail = reasons[0] if reasons else "no JSON object found"
    raise ContractError(f"{detail} ({describe_shape(raw)})")


def reading_from_dict(data: dict[str, Any], raw: str = "") -> Reading:
    """يعيد بناء قراءة من JSON متحلّل (الكاش) بنفس التحقق الصارم.

    الكاش ملف على الديسك، فأي شكل تاني (ملف قديم، ملف اتعدّل) بيتحسب فاشل
    وبيتعاد السؤال بدل ما يتلبس على القراءة.
    """
    if not isinstance(data, dict):
        raise ContractError("cached reading is not an object")
    return _reading_from_dict(data, raw)


def coerce_reading(data: dict[str, Any]) -> Reading:
    """للتصحيحات اللي جاية من المستخدم: نفس الشكل، من غير RX block.

    هنا بس بنسمح بخانة ناقصة تتفسر كنص فاضي، لأن ده تصحيح بني آدم مش رد
    provider: رد الـ provider الناقص بيتحسب فاشل زي ما القسم 5 بيقول.
    """
    medicines_raw = data.get("medicines") or []
    if not isinstance(medicines_raw, list):
        raise ContractError("'medicines' is not a list")
    medicines: list[Medicine] = []
    for index, item in enumerate(medicines_raw):
        if not isinstance(item, dict):
            raise ContractError(f"medicines[{index}] is not an object")
        values = {}
        for field in FIELDS:
            value = item.get(field, "")
            if value is None:
                value = ""
            if not isinstance(value, str):
                raise ContractError(f"medicines[{index}].{field} is not a string")
            values[field] = value.strip()
        medicines.append(Medicine(**values))

    unclear_raw = data.get("unclear") or []
    if not isinstance(unclear_raw, list):
        raise ContractError("'unclear' is not a list of strings")
    notes = data.get("notes") or ""
    if not isinstance(notes, str):
        raise ContractError("'notes' is not a string")
    return Reading(
        medicines=medicines,
        unclear=[str(x).strip() for x in unclear_raw if str(x).strip()],
        notes=notes.strip(),
    )


def dump_contract(reading: Reading) -> str:
    body = json.dumps(reading.as_dict(), ensure_ascii=False)
    return f"{BEGIN}\n{body}\n{END}"

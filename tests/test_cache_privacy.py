"""الكاش: قراءة متحللة مش نص الـ provider، ومفتاحه بيتبع الـ prompt كامل.

التراجع اللي اتصحح: الكاش كان بيخزن نص الرد الخام ٣٠ يوم (و`STORE_RAW=false`
مش بيمنعه، لأنه بيتحكم في الرد بس)، ومفتاحه مكانش فيه الأمثلة، فأول ما تصحيح
يتحفظ الـ prompt يتغير والكاش يرجّع قراءة اتعملت بغير الأمثلة الجديدة.
"""

from __future__ import annotations

import json

from tests.conftest import make_image


def _read(api, image: bytes):
    return api.post("/api/v1/read", files={"image": ("rx.png", image, "image/png")})


def _correction(image_id: str) -> dict:
    return {
        "image_id": image_id,
        "corrected_result": {
            "medicines": [
                {
                    "name": "Augmentin",
                    "strength": "1 gm",
                    "form": "Tab",
                    "dose": "1 tablet",
                    "frequency": "1-0-2",
                    "duration": "7 days",
                }
            ],
            "unclear": [],
            "notes": "",
        },
        "consent": "synthetic",
    }


def test_cache_keeps_the_reading_not_the_raw_provider_text(client, tmp_path):
    with client("agree") as api:
        first = _read(api, make_image())
        assert first.status_code == 200
        second = _read(api, make_image())
        assert second.json()["cached"] is True

    files = list((tmp_path / "cache").glob("*.json"))
    assert files, "المفروض الكاش كتب ملف"
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "RX_BEGIN" not in text  # نص الـ provider الخام مش متخزن
        value = json.loads(text)["value"]
        assert "raw" not in value
        assert value["reading"]["medicines"]


def test_store_raw_still_can_keep_the_raw_reply(client, tmp_path, monkeypatch):
    monkeypatch.setenv("STORE_RAW", "true")
    with client("agree") as api:
        assert _read(api, make_image()).status_code == 200

    values = [json.loads(p.read_text(encoding="utf-8"))["value"] for p in (tmp_path / "cache").glob("*.json")]
    assert values and all("RX_BEGIN" in value.get("raw", "") for value in values)


def test_a_new_correction_changes_the_cache_key(client):
    image = make_image()
    with client("agree") as api:
        first = _read(api, image)
        assert first.status_code == 200
        assert first.json()["cached"] is False
        assert first.json()["examples_used"] == []

        correction = api.post("/api/v1/corrections", json=_correction(first.json()["image_id"]))
        assert correction.status_code == 201

        # نفس الصورة بالظبط، بس الـ prompt بقى فيه مثال جديد: ممنوع ترجع من الكاش
        second = _read(api, image)
        assert second.status_code == 200
        assert second.json()["cached"] is False
        assert len(second.json()["examples_used"]) == 1

        # وبعد ما الـ prompt ثبت، نفس الصورة بترجع من الكاش
        third = _read(api, image)
        assert third.json()["cached"] is True

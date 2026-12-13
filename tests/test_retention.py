"""الاحتفاظ: الجلسات والصور المعلّقة والكاش مش بتفضل على الديسك للأبد.

من غير التنظيف، كل قراءة بتسيب `sessions/<id>.json` للأبد، وكل صورة قبل
تصحيح بتسيب نسخة في `pending/`، والكاش بيحتفظ بالقراءة ٣٠ يوم.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from app.core.examples import ExampleStore
from app.core.retention import (
    sweep_orphan_images,
    sweep_pending,
    sweep_sessions,
)
from tests.conftest import make_image

OLD = time.time() - 40 * 24 * 3600


def _touch(path: Path, *, age_s: float = 0, content: bytes = b"{}") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    os.utime(path, (time.time() - age_s, time.time() - age_s))
    return path


def test_old_sessions_are_removed_and_fresh_ones_kept(client, tmp_path):
    sessions = tmp_path / "sessions"
    old = _touch(sessions / ("a" * 32 + ".json"), age_s=8 * 24 * 3600)
    fresh = _touch(sessions / ("b" * 32 + ".json"))

    with client("agree") as api:
        assert api.get("/api/v1/health").status_code == 200

    assert not old.exists()
    assert fresh.exists()


def test_abandoned_pending_images_are_removed(client, tmp_path):
    pending = tmp_path / "examples" / "pending"
    old = _touch(pending / "old.jpg", age_s=48 * 3600, content=b"jpeg")
    fresh = _touch(pending / "new.jpg", content=b"jpeg")

    with client("agree") as api:
        assert api.get("/api/v1/health").status_code == 200

    assert not old.exists()
    assert fresh.exists()


def test_example_images_without_a_record_are_removed(client, tmp_path):
    examples = tmp_path / "examples"
    orphan = _touch(examples / "ex-000002.jpg", content=b"jpeg")
    paired = _touch(examples / "ex-000003.jpg", content=b"jpeg")
    _touch(
        examples / "ex-000003.json",
        content=json.dumps({"id": "ex-000003", "image_path": "ex-000003.jpg"}).encode(),
    )

    with client("agree") as api:
        assert api.get("/api/v1/health").status_code == 200

    assert not orphan.exists()
    assert paired.exists()


def test_a_real_read_still_leaves_its_session(client, tmp_path):
    with client("agree") as api:
        body = api.post(
            "/api/v1/read", files={"image": ("rx.png", make_image(), "image/png")}
        ).json()
    assert (tmp_path / "sessions" / f"{body['image_id']}.json").exists()


def test_sweep_functions_work_without_a_running_app(tmp_path):
    sessions = tmp_path / "sessions"
    old = _touch(sessions / "x.json", age_s=10 * 24 * 3600)
    assert sweep_sessions(sessions, max_age_days=7) == 1
    assert not old.exists()

    pending = tmp_path / "examples" / "pending"
    stale = _touch(pending / "y.jpg", age_s=30 * 3600)
    assert sweep_pending(tmp_path / "examples", max_age_hours=24) == 1
    assert not stale.exists()

    examples = tmp_path / "examples"
    orphan = _touch(examples / "ex-000009.jpg")
    assert sweep_orphan_images(examples) == 1
    assert not orphan.exists()


def test_library_cap_removes_the_image_with_the_record(tmp_path):
    store = ExampleStore(tmp_path / "examples", max_library=1)
    first_image = _touch(store.directory / "ex-000001.jpg", content=b"jpeg")
    store.save(
        {
            "id": "ex-000001",
            "created_at": "2026-12-01T10:00:00+02:00",
            "image_path": "ex-000001.jpg",
            "consent": "synthetic",
        }
    )
    second_image = _touch(store.directory / "ex-000002.jpg", content=b"jpeg")
    store.save(
        {
            "id": "ex-000002",
            "created_at": "2026-12-02T10:00:00+02:00",
            "image_path": "ex-000002.jpg",
            "consent": "synthetic",
        }
    )
    assert not first_image.exists()  # السجل الأقدم وصورته اتشالوا مع بعض
    assert second_image.exists()


def test_prompt_ignores_an_image_path_outside_the_library(tmp_path):
    from app.core.examples import build_fewshot_block

    store = ExampleStore(tmp_path / "examples")
    outside = _touch(tmp_path / "elsewhere.jpg", content=b"jpeg")
    record = {
        "id": "ex-000001",
        "consent": "synthetic",
        "image_path": str(outside),
        "corrected_result": {"medicines": [], "unclear": [], "notes": ""},
    }
    _text, images = build_fewshot_block([record], store)
    assert images == []

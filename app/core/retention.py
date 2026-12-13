"""الاحتفاظ: الجلسات والصور المعلّقة والكاش مش بتفضل على الديسك للأبد.

كل قراءة بتكتب `sessions/<id>.json`، وكل صورة اتسابت قبل تصحيح بتفضل في
`pending/`، والكاش بيحتفظ بالقراءة ٣٠ يوم. من غير تنظيف، الديسك بيكبر بلا
حد، وبيانات روشتات قديمة تفضل موجودة بعد ما المستخدم نسيها.

القواعد هنا بسيطة ومقروءة: العمر بيتقاس بـ mtime، والتنظيف بيشتغل عند
التشغيل وبعدها كل `RETENTION_SWEEP_HOURS` ساعة.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class SweepReport:
    sessions_removed: int = 0
    pending_removed: int = 0
    orphan_images_removed: int = 0
    cache_removed: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def removed(self) -> int:
        return (
            self.sessions_removed
            + self.pending_removed
            + self.orphan_images_removed
            + self.cache_removed
        )

    def as_dict(self) -> dict:
        return {
            "sessions_removed": self.sessions_removed,
            "pending_removed": self.pending_removed,
            "orphan_images_removed": self.orphan_images_removed,
            "cache_removed": self.cache_removed,
            "removed": self.removed,
            "errors": list(self.errors),
        }


def _unlink(path: Path) -> bool:
    try:
        path.unlink()
        return True
    except OSError:
        return False


def sweep_sessions(directory: Path, max_age_days: int, now: float | None = None) -> int:
    """جلسات أقدم من `max_age_days` بتتشال. جلسة قديمة = تصحيحها بقى 404."""
    moment = time.time() if now is None else float(now)
    cutoff = moment - max(0, int(max_age_days)) * 24 * 3600
    removed = 0
    for path in Path(directory).glob("*.json"):
        try:
            if path.stat().st_mtime >= cutoff:
                continue
        except OSError:
            continue
        if _unlink(path):
            removed += 1
    return removed


def sweep_pending(store_dir: Path, max_age_hours: int, now: float | None = None) -> int:
    """صور `pending/` اللي اتسابت من غير تصحيح بتتشال بعد `max_age_hours`."""
    moment = time.time() if now is None else float(now)
    cutoff = moment - max(0, int(max_age_hours)) * 3600
    pending = Path(store_dir) / "pending"
    if not pending.is_dir():
        return 0
    removed = 0
    for path in pending.iterdir():
        if not path.is_file():
            continue
        try:
            if path.stat().st_mtime >= cutoff:
                continue
        except OSError:
            continue
        if _unlink(path):
            removed += 1
    return removed


def sweep_orphan_images(store_dir: Path) -> int:
    """صور الأمثلة اللي سجلها اتشال (سقف المكتبة) بتتشال هي كمان.

    من غير كده المكتبة بتحتفظ بصور أسئلتها اتمسحت، والصور دي بيانات روشتة
    ملهاش لازمة على الديسك.
    """
    directory = Path(store_dir)
    removed = 0
    for path in directory.glob("ex-*.jpg"):
        if (directory / f"{path.stem}.json").exists():
            continue
        if _unlink(path):
            removed += 1
    return removed


def sweep(
    sessions_dir: Path,
    store_dir: Path,
    cache,
    session_retention_days: int,
    pending_retention_hours: int,
    now: float | None = None,
) -> SweepReport:
    report = SweepReport()
    report.sessions_removed = sweep_sessions(sessions_dir, session_retention_days, now)
    report.pending_removed = sweep_pending(store_dir, pending_retention_hours, now)
    report.orphan_images_removed = sweep_orphan_images(store_dir)
    try:
        report.cache_removed = cache.purge_expired()
    except OSError as exc:
        report.errors.append(f"cache: {exc.__class__.__name__}")
    return report

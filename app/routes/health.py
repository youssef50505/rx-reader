"""GET /api/v1/health: حالة كل provider، والقاعدة، ومكتبة الأمثلة."""

from __future__ import annotations

from fastapi import APIRouter, Request

router = APIRouter(tags=["health"])


@router.get("/api/v1/health")
async def health(request: Request):
    state = request.app.state
    settings = state.settings
    db = state.db
    store = state.store

    providers = [provider.health() for provider in state.providers]
    examples = store.records()
    return {
        "ok": bool(providers) and any(provider["available"] for provider in providers),
        "mode": "mock" if all(p["name"].startswith("mock") for p in providers) else "live",
        "prompt_version": settings.prompt_version,
        "providers": providers,
        "database": {
            "path": str(settings.meds_db_path),
            "available": db is not None,
            "products": db.size if db is not None else 0,
            "gaps": db.data_gaps() if db is not None else [],
        },
        "examples": {"count": len(examples)},
        "limits": {
            "consensus_min": settings.consensus_min,
            "max_examples": settings.max_examples,
            "request_timeout_s": settings.request_timeout_s,
            "total_timeout_s": settings.total_timeout_s,
            "image_max_mb": settings.image_max_mb,
            "image_max_side": settings.image_max_side,
        },
        "privacy": {
            "store_raw": settings.store_raw,
            "cache_enabled": settings.cache_enabled,
            "delete_image_after": settings.delete_image_after,
        },
        "retention": {
            "session_days": settings.session_retention_days,
            "pending_hours": settings.pending_retention_hours,
            "cache_days": settings.cache_ttl_days,
            "sweep_hours": settings.retention_sweep_hours,
        },
    }

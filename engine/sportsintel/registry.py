"""Model registry: versioned artifacts, champion/challenger status, rollback."""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
from pathlib import Path

import joblib
from sqlalchemy import select

from .config import get_settings
from .db.schema import ModelVersion
from .db.session import session_scope

log = logging.getLogger(__name__)
_CACHE: dict[str, object] = {}


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def save_bundle(fb, sport: str, role: str, champions: dict, evidence: dict) -> dict[str, str]:
    """Persist a fitted FoldBundle and register one model_versions row per target."""
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S")
    path = Path(get_settings().artifact_dir) / f"{sport}_{role}_S{fb.season}_{ts}.joblib"
    joblib.dump(fb, path, compress=3)
    sha = _sha(path)
    ids = {}
    with session_scope() as s:
        for target, info in champions.items():
            vid = f"{sport}-{target}-{ts}"
            parent = None
            if role == "champion":
                for old in s.execute(select(ModelVersion).where(ModelVersion.sport_id == sport,
                                                                ModelVersion.target == target,
                                                                ModelVersion.status == "champion")).scalars():
                    old.status, old.retired_at = "retired", dt.datetime.now(dt.timezone.utc)
                    parent = old.id
            s.add(ModelVersion(
                id=vid, sport_id=sport, target=target, model_type=info["champion"], status=role,
                feature_set=fb.feature_sets[target], params={"ensemble_weights": fb.weights.get(target),
                                                             "calibration": {k: v["chosen"] for k, v in fb.calib_report.items()}
                                                             if target == "home_win" else None,
                                                             "live_season": fb.season},
                train_seasons=fb.trained_on.get("train_seasons"), validation_metrics=info,
                artifact_path=str(path), artifact_sha256=sha, parent_version_id=parent,
                promotion_evidence=evidence, promoted_at=dt.datetime.now(dt.timezone.utc) if role == "champion" else None))
            ids[target] = vid
    _CACHE.clear()
    return ids


def active_versions(sport: str, status: str = "champion") -> dict[str, ModelVersion]:
    with session_scope() as s:
        rows = s.execute(select(ModelVersion).where(ModelVersion.sport_id == sport, ModelVersion.status == status)
                         .order_by(ModelVersion.created_at.desc())).scalars().all()
        out = {}
        for r in rows:
            out.setdefault(r.target, r)
        return out


def load_bundle(version: ModelVersion):
    key = version.artifact_path
    if key not in _CACHE:
        p = Path(version.artifact_path)
        if not p.exists():
            raise FileNotFoundError(f"model artifact missing: {p}")
        if _sha(p) != version.artifact_sha256:
            raise RuntimeError(f"artifact checksum mismatch for {version.id} — refusing to load")
        _CACHE[key] = joblib.load(p)
    return _CACHE[key]


def history(sport: str | None = None) -> list[dict]:
    with session_scope() as s:
        q = select(ModelVersion).order_by(ModelVersion.created_at.desc())
        if sport:
            q = q.where(ModelVersion.sport_id == sport)
        return [{"id": r.id, "sport": r.sport_id, "target": r.target, "model_type": r.model_type, "status": r.status,
                 "created_at": r.created_at, "promoted_at": r.promoted_at, "retired_at": r.retired_at,
                 "train_seasons": r.train_seasons, "artifact_sha256": r.artifact_sha256,
                 "parent_version_id": r.parent_version_id} for r in s.execute(q).scalars()]


def rollback(version_id: str) -> dict:
    """Re-activate a retired version as champion (current champion is retired)."""
    with session_scope() as s:
        v = s.get(ModelVersion, version_id)
        if v is None:
            raise KeyError(version_id)
        if not Path(v.artifact_path).exists():
            raise FileNotFoundError("artifact for that version no longer exists")
        now = dt.datetime.now(dt.timezone.utc)
        for cur in s.execute(select(ModelVersion).where(ModelVersion.sport_id == v.sport_id, ModelVersion.target == v.target,
                                                        ModelVersion.status == "champion")).scalars():
            cur.status, cur.retired_at = "retired", now
        v.status, v.promoted_at, v.retired_at = "champion", now, None
        v.promotion_evidence = {**(v.promotion_evidence or {}), "rollback_at": now.isoformat()}
    _CACHE.clear()
    return {"rolled_back_to": version_id}

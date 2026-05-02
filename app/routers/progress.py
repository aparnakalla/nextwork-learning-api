from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from pydantic import BaseModel
from typing import List, Optional
from uuid import UUID
from datetime import datetime
import logging

from app.db.session import get_db
from app.models.models import UserProgress, User, Project, ProgressStatus
from app.services.cache import cache_get, cache_set, cache_delete

logger = logging.getLogger(__name__)
router = APIRouter()


class ProgressOut(BaseModel):
    id: UUID
    user_id: UUID
    project_id: UUID
    status: ProgressStatus
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    last_active_at: Optional[datetime]

    class Config:
        from_attributes = True


class ProgressUpdate(BaseModel):
    status: ProgressStatus


class UserStats(BaseModel):
    total_started: int
    total_completed: int
    completion_rate: float


@router.post("/{user_id}/{project_id}", response_model=ProgressOut, status_code=201)
async def start_project(user_id: UUID, project_id: UUID, db: AsyncSession = Depends(get_db)):
    """
    Mark a project as started for a user.
    Idempotent — calling twice returns the existing record.
    """
    # Validate both exist
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    project = (await db.execute(select(Project).where(Project.id == project_id))).scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    # Idempotency check
    existing = (await db.execute(
        select(UserProgress).where(
            UserProgress.user_id == user_id,
            UserProgress.project_id == project_id
        )
    )).scalar_one_or_none()

    if existing:
        return existing

    progress = UserProgress(
        user_id=user_id,
        project_id=project_id,
        status=ProgressStatus.in_progress,
        started_at=datetime.utcnow(),
    )
    db.add(progress)
    await db.flush()
    await db.refresh(progress)

    # Invalidate user stats cache
    await cache_delete(f"stats:user:{user_id}")
    return progress


@router.patch("/{user_id}/{project_id}", response_model=ProgressOut)
async def update_progress(
    user_id: UUID,
    project_id: UUID,
    payload: ProgressUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update progress status — e.g. mark as completed."""
    result = await db.execute(
        select(UserProgress).where(
            UserProgress.user_id == user_id,
            UserProgress.project_id == project_id
        )
    )
    progress = result.scalar_one_or_none()
    if not progress:
        raise HTTPException(status_code=404, detail="Progress record not found. Start the project first.")

    progress.status = payload.status
    progress.last_active_at = datetime.utcnow()
    if payload.status == ProgressStatus.completed and not progress.completed_at:
        progress.completed_at = datetime.utcnow()

    await cache_delete(f"stats:user:{user_id}")
    logger.info(f"Progress updated: user={user_id} project={project_id} status={payload.status}")
    return progress


@router.get("/{user_id}/stats", response_model=UserStats)
async def get_user_stats(user_id: UUID, db: AsyncSession = Depends(get_db)):
    """
    Aggregated learning stats for a user.
    Cached per user — TTL 2 minutes. Invalidated on any progress update.
    """
    cache_key = f"stats:user:{user_id}"
    cached = await cache_get(cache_key)
    if cached:
        return cached

    total_started = (await db.execute(
        select(func.count()).select_from(UserProgress).where(UserProgress.user_id == user_id)
    )).scalar_one()

    total_completed = (await db.execute(
        select(func.count()).select_from(UserProgress).where(
            UserProgress.user_id == user_id,
            UserProgress.status == ProgressStatus.completed
        )
    )).scalar_one()

    completion_rate = round(total_completed / total_started, 2) if total_started > 0 else 0.0

    stats = UserStats(
        total_started=total_started,
        total_completed=total_completed,
        completion_rate=completion_rate,
    )
    await cache_set(cache_key, stats.model_dump(), ttl_seconds=120)
    return stats

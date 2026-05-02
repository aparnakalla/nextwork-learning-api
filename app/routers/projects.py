from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update
from sqlalchemy.orm import selectinload
from pydantic import BaseModel, Field
from typing import Optional, List
from uuid import UUID
import logging

from app.db.session import get_db
from app.models.models import Project, DifficultyLevel
from app.services.cache import cache_get, cache_set, cache_delete_pattern

logger = logging.getLogger(__name__)
router = APIRouter()

# ── Schemas ──────────────────────────────────────────────────────────────────

class ProjectOut(BaseModel):
    id: UUID
    slug: str
    title: str
    description: Optional[str]
    difficulty: DifficultyLevel
    estimated_minutes: int
    tech_stack: Optional[str]
    view_count: int

    class Config:
        from_attributes = True


class ProjectCreate(BaseModel):
    slug: str = Field(..., min_length=3, max_length=100)
    title: str = Field(..., min_length=3, max_length=200)
    description: Optional[str] = None
    difficulty: DifficultyLevel
    estimated_minutes: int = Field(default=30, ge=5, le=480)
    tech_stack: Optional[str] = None


class PaginatedProjects(BaseModel):
    items: List[ProjectOut]
    total: int
    page: int
    page_size: int
    has_next: bool


# ── Routes ───────────────────────────────────────────────────────────────────

@router.get("/", response_model=PaginatedProjects)
async def list_projects(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    difficulty: Optional[DifficultyLevel] = None,
    tech: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """
    List published projects with pagination and optional filtering.
    Results are cached per unique filter combo — TTL 5 minutes.
    At 15% weekly growth, this endpoint takes the most traffic.
    """
    cache_key = f"projects:list:p{page}:ps{page_size}:d{difficulty}:t{tech}"
    cached = await cache_get(cache_key)
    if cached:
        logger.info(f"Cache HIT: {cache_key}")
        return cached

    query = select(Project).where(Project.is_published == True)
    count_query = select(func.count()).select_from(Project).where(Project.is_published == True)

    if difficulty:
        query = query.where(Project.difficulty == difficulty)
        count_query = count_query.where(Project.difficulty == difficulty)
    if tech:
        query = query.where(Project.tech_stack.ilike(f"%{tech}%"))
        count_query = count_query.where(Project.tech_stack.ilike(f"%{tech}%"))

    total = (await db.execute(count_query)).scalar_one()
    offset = (page - 1) * page_size
    result = await db.execute(query.offset(offset).limit(page_size).order_by(Project.created_at.desc()))
    projects = result.scalars().all()

    response = PaginatedProjects(
        items=[ProjectOut.model_validate(p) for p in projects],
        total=total,
        page=page,
        page_size=page_size,
        has_next=(offset + page_size) < total,
    )

    await cache_set(cache_key, response.model_dump(), ttl_seconds=300)
    return response


@router.get("/{slug}", response_model=ProjectOut)
async def get_project(slug: str, db: AsyncSession = Depends(get_db)):
    """
    Fetch a single project by slug. Cached individually — TTL 10 minutes.
    Also increments view count asynchronously (fire-and-forget pattern).
    """
    cache_key = f"projects:slug:{slug}"
    cached = await cache_get(cache_key)
    if cached:
        # Increment view count without blocking the response
        await db.execute(
            update(Project).where(Project.slug == slug).values(view_count=Project.view_count + 1)
        )
        return cached

    result = await db.execute(select(Project).where(Project.slug == slug, Project.is_published == True))
    project = result.scalar_one_or_none()

    if not project:
        raise HTTPException(status_code=404, detail=f"Project '{slug}' not found.")

    project.view_count += 1
    await cache_set(cache_key, ProjectOut.model_validate(project).model_dump(), ttl_seconds=600)
    return project


@router.post("/", response_model=ProjectOut, status_code=201)
async def create_project(payload: ProjectCreate, db: AsyncSession = Depends(get_db)):
    """Create a new project. Invalidates list cache on write."""
    existing = await db.execute(select(Project).where(Project.slug == payload.slug))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail=f"Slug '{payload.slug}' already exists.")

    project = Project(**payload.model_dump(), is_published=True)
    db.add(project)
    await db.flush()
    await db.refresh(project)

    # Invalidate all paginated list caches
    await cache_delete_pattern("projects:list:*")
    logger.info(f"Created project: {project.slug} — list cache invalidated.")
    return project

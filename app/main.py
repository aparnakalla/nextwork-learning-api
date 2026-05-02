from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from app.db.session import init_db
from app.routers import projects, users, progress
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting up NextWork Learning API...")
    await init_db()
    yield
    logger.info("Shutting down...")


app = FastAPI(
    title="NextWork Learning Platform API",
    description="Scalable backend for serving 190K+ learners with real-time project tracking, progress analytics, and content delivery.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(users.router, prefix="/api/v1/users", tags=["users"])
app.include_router(projects.router, prefix="/api/v1/projects", tags=["projects"])
app.include_router(progress.router, prefix="/api/v1/progress", tags=["progress"])


@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "nextwork-learning-api"}

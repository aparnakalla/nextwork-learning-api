import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from app.main import app
from app.db.session import get_db, Base

# Use in-memory SQLite for tests
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"

test_engine = create_async_engine(TEST_DATABASE_URL, echo=False)
TestSessionLocal = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)


async def override_get_db():
    async with TestSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


app.dependency_overrides[get_db] = override_get_db


@pytest_asyncio.fixture(autouse=True)
async def setup_db():
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.mark.asyncio
async def test_health_check(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


@pytest.mark.asyncio
async def test_register_user(client):
    response = await client.post("/api/v1/users/", json={
        "email": "aparna@nextwork.org",
        "username": "aparna",
        "password": "securepass123"
    })
    assert response.status_code == 201
    data = response.json()
    assert data["email"] == "aparna@nextwork.org"
    assert data["username"] == "aparna"
    assert "hashed_password" not in data


@pytest.mark.asyncio
async def test_duplicate_user_rejected(client):
    payload = {"email": "aparna@nextwork.org", "username": "aparna", "password": "securepass123"}
    await client.post("/api/v1/users/", json=payload)
    response = await client.post("/api/v1/users/", json=payload)
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_create_and_fetch_project(client):
    create_resp = await client.post("/api/v1/projects/", json={
        "slug": "build-rag-api-fastapi",
        "title": "Build a RAG API with FastAPI",
        "description": "Learn to build production RAG pipelines",
        "difficulty": "intermediate",
        "estimated_minutes": 60,
        "tech_stack": "FastAPI,PostgreSQL,pgvector,Redis"
    })
    assert create_resp.status_code == 201

    fetch_resp = await client.get("/api/v1/projects/build-rag-api-fastapi")
    assert fetch_resp.status_code == 200
    assert fetch_resp.json()["title"] == "Build a RAG API with FastAPI"


@pytest.mark.asyncio
async def test_project_list_pagination(client):
    # Create 3 projects
    for i in range(3):
        await client.post("/api/v1/projects/", json={
            "slug": f"project-{i}",
            "title": f"Project {i}",
            "difficulty": "beginner",
        })
    response = await client.get("/api/v1/projects/?page=1&page_size=2")
    assert response.status_code == 200
    data = response.json()
    assert len(data["items"]) == 2
    assert data["total"] == 3
    assert data["has_next"] is True

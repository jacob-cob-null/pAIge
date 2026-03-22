import pytest
from sqlmodel import SQLModel, Session, create_engine
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

from app.main import app
from app.db import get_session
from app.models.domain import JobRecord

sqlite_url = "sqlite:///:memory:"
engine = create_engine(sqlite_url, connect_args={"check_same_thread": False}, poolclass=StaticPool)

def get_session_override():
    with Session(engine) as session:
        yield session

app.dependency_overrides[get_session] = get_session_override

@pytest.fixture(name="client")
def client_fixture():
    SQLModel.metadata.create_all(engine)
    yield TestClient(app)
    SQLModel.metadata.drop_all(engine)

def test_database_job_record_crud(client: TestClient):
    with Session(engine) as session:
        job = JobRecord(prompt="test prompt", file_paths=["mock.pdf"])
        session.add(job)
        session.commit()
        session.refresh(job)
        assert job.prompt == "test prompt"
        assert "mock.pdf" in job.file_paths

def test_read_manifests_api(client: TestClient):
    with Session(engine) as session:
        job = JobRecord(id="db-uuid-1234", prompt="api prompt", file_paths=["api.pdf"])
        session.add(job)
        session.commit()

    response = client.get("/manifests")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["prompt"] == "api prompt"

def test_read_manifest_api(client: TestClient):
    with Session(engine) as session:
        job = JobRecord(id="db-uuid-4321", prompt="api prompt 2", file_paths=["api2.pdf"])
        session.add(job)
        session.commit()

    response = client.get("/manifest/db-uuid-4321")
    assert response.status_code == 200
    assert response.json()["file_paths"] == ["api2.pdf"]

    response_missing = client.get("/manifest/missing-uuid")
    assert response_missing.status_code == 404

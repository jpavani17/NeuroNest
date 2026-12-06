import io
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import database as db_module
from app import main as main_module
from app import rag_service
from app.config import settings
from app.database import Base, get_db


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Use isolated temporary DB, upload, and vector directories per test."""
    upload_dir = tmp_path / "uploads"
    vector_dir = tmp_path / "vector_store"
    upload_dir.mkdir(parents=True, exist_ok=True)
    vector_dir.mkdir(parents=True, exist_ok=True)

    test_db_path = tmp_path / "test_hyundai.db"
    test_engine = create_engine(
        f"sqlite:///{test_db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    monkeypatch.setattr(settings, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(settings, "VECTOR_STORE_DIR", vector_dir)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(settings, "get_gemini_api_key", lambda: settings.GEMINI_API_KEY)
    monkeypatch.setattr(db_module, "engine", test_engine)
    monkeypatch.setattr(db_module, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(main_module, "engine", test_engine)
    monkeypatch.setattr(main_module, "SessionLocal", TestingSessionLocal)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    main_module.app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=test_engine)
    try:
        yield
    finally:
        main_module.app.dependency_overrides.clear()
        test_engine.dispose()


def _create_pdf_bytes(pages_text):
    """Generate a real multi-page PDF in memory using PyMuPDF."""
    doc = pymupdf.open()
    for text in pages_text:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text, fontsize=11)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _deterministic_embed(texts, task_type="RETRIEVAL_DOCUMENT"):
    """Deterministic keyword-hashed embeddings for testing FAISS retrieval without live API calls."""
    keywords = [
        "alcazar",
        "creta",
        "i20",
        "aura",
        "panoramic",
        "sunroof",
        "adas",
        "6-seater",
        "7-seater",
        "sedan",
        "hatchback",
        "diesel",
        "petrol",
        "turbo",
        "variant",
        "signature",
        "prestige",
        "airbags",
    ]
    vectors = []
    for text in texts:
        lower = text.lower()
        vec = np.zeros(len(keywords) + 4, dtype="float32")
        for i, kw in enumerate(keywords):
            if kw in lower:
                vec[i] = float(lower.count(kw))
        vec[-1] = 0.1
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec = vec / norm
        vectors.append(vec)
    return np.array(vectors, dtype="float32")


def test_auth_flow_and_token_revocation():
    client = TestClient(main_module.app)

    # Register
    res = client.post(
        "/api/auth/register",
        json={"full_name": "Pavani Test", "email": "pavani@example.com", "password": "password123"},
    )
    assert res.status_code == 201
    data = res.json()
    assert data["user"]["email"] == "pavani@example.com"
    token = data["access_token"]

    # Duplicate registration fails
    dup = client.post(
        "/api/auth/register",
        json={"full_name": "Pavani Test", "email": "pavani@example.com", "password": "password123"},
    )
    assert dup.status_code == 409

    # Wrong password fails
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "pavani@example.com", "password": "wrongpassword"},
    )
    assert bad_login.status_code == 401

    # Valid login works
    login_res = client.post(
        "/api/auth/login",
        json={"email": "pavani@example.com", "password": "password123"},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]

    # Protected route works
    me_res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_res.status_code == 200
    assert me_res.json()["full_name"] == "Pavani Test"

    # Logout revokes token
    logout_res = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert logout_res.status_code == 200

    after_logout = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert after_logout.status_code == 401


def test_upload_validation_and_missing_api_key_error():
    client = TestClient(main_module.app)
    reg = client.post(
        "/api/auth/register",
        json={"full_name": "User One", "email": "user1@example.com", "password": "password123"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Reject non-PDF file
    non_pdf = client.post(
        "/api/documents/upload",
        headers=headers,
        files=[("files", ("notes.txt", io.BytesIO(b"hello world"), "text/plain"))],
    )
    assert non_pdf.status_code == 400

    # Reject empty PDF file
    empty_pdf = client.post(
        "/api/documents/upload",
        headers=headers,
        files=[("files", ("empty.pdf", io.BytesIO(b""), "application/pdf"))],
    )
    assert empty_pdf.status_code == 400

    # Reject fake PDF header
    fake_pdf = client.post(
        "/api/documents/upload",
        headers=headers,
        files=[("files", ("fake.pdf", io.BytesIO(b"not-a-pdf"), "application/pdf"))],
    )
    assert fake_pdf.status_code == 400

    # Asking chat without GEMINI_API_KEY returns 503 with clear message
    chat_res = client.post(
        "/api/chat/ask",
        headers=headers,
        json={"question": "What are the features of Hyundai Alcazar?"},
    )
    assert chat_res.status_code == 503
    assert "GEMINI_API_KEY" in chat_res.json()["detail"]


def test_blank_pdf_marks_document_failed():
    client = TestClient(main_module.app)
    reg = client.post(
        "/api/auth/register",
        json={"full_name": "User Blank", "email": "blank@example.com", "password": "password123"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    blank_pdf = _create_pdf_bytes([""])
    up = client.post(
        "/api/documents/upload",
        headers=headers,
        files=[("files", ("blank_brochure.pdf", io.BytesIO(blank_pdf), "application/pdf"))],
    )
    assert up.status_code == 201
    doc_id = up.json()["documents"][0]["id"]

    detail = client.get(f"/api/documents/{doc_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["status"] == "Failed"
    assert "No readable text" in detail.json()["error_message"]


def test_end_to_end_rag_pipeline_and_user_isolation(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-fake-key")
    monkeypatch.setattr(rag_service, "embed_texts", _deterministic_embed)

    class FakeModels:
        def generate_content(self, model, contents, config=None):
            assert "Hyundai Alcazar" in contents
            assert "Hyundai Creta" in contents
            return SimpleNamespace(
                text=(
                    "| Feature | Hyundai Alcazar | Hyundai Creta |\n"
                    "| --- | --- | --- |\n"
                    "| Seating | 6-seater / 7-seater | 5-seater |\n"
                    "| Roof | Panoramic sunroof | Panoramic sunroof |\n\n"
                    "Sources: (Alcazar_Brochure.pdf, Page 1), (Creta_Brochure.pdf, Page 1)"
                )
            )

    monkeypatch.setattr(
        rag_service,
        "_get_genai_client",
        lambda: SimpleNamespace(models=FakeModels()),
    )

    client = TestClient(main_module.app)

    # User A registers and uploads two brochures
    reg_a = client.post(
        "/api/auth/register",
        json={"full_name": "User A", "email": "usera@example.com", "password": "password123"},
    )
    headers_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}

    alcazar_pdf = _create_pdf_bytes(
        [
            "Hyundai Alcazar Brochure. Available in 6-seater and 7-seater configurations with Prestige and Signature variants, panoramic sunroof, ADAS, and turbo petrol or diesel engines."
        ]
    )
    creta_pdf = _create_pdf_bytes(
        [
            "Hyundai Creta Brochure. 5-seater SUV with panoramic sunroof, ADAS, 6 airbags, petrol and diesel powertrain options."
        ]
    )

    up_res = client.post(
        "/api/documents/upload",
        headers=headers_a,
        files=[
            ("files", ("Alcazar_Brochure.pdf", io.BytesIO(alcazar_pdf), "application/pdf")),
            ("files", ("Creta_Brochure.pdf", io.BytesIO(creta_pdf), "application/pdf")),
        ],
    )
    assert up_res.status_code == 201
    uploaded = up_res.json()["documents"]
    assert len(uploaded) == 2

    docs_list = client.get("/api/documents", headers=headers_a).json()
    assert all(d["status"] == "Completed" for d in docs_list)

    # Retrieve chunks directly
    retrieve_res = client.post(
        "/api/chat/retrieve",
        headers=headers_a,
        json={"query": "Compare Hyundai Alcazar and Hyundai Creta", "top_k": 4},
    )
    assert retrieve_res.status_code == 200
    retrieved_names = {c["document_name"] for c in retrieve_res.json()["chunks"]}
    assert "Alcazar_Brochure.pdf" in retrieved_names
    assert "Creta_Brochure.pdf" in retrieved_names

    # Full RAG chat question
    chat_res = client.post(
        "/api/chat/ask",
        headers=headers_a,
        json={"question": "Compare the Hyundai Alcazar and Hyundai Creta."},
    )
    assert chat_res.status_code == 200
    chat_data = chat_res.json()
    assert "Hyundai Alcazar" in chat_data["answer"]
    assert len(chat_data["sources"]) >= 2

    # User B cannot access or delete User A's document
    reg_b = client.post(
        "/api/auth/register",
        json={"full_name": "User B", "email": "userb@example.com", "password": "password123"},
    )
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}
    doc_a_id = docs_list[0]["id"]

    assert client.get(f"/api/documents/{doc_a_id}", headers=headers_b).status_code == 404
    assert client.delete(f"/api/documents/{doc_a_id}", headers=headers_b).status_code == 404

    # User A deletes Alcazar brochure -> removed from SQLite and FAISS index
    alcazar_id = next(d["id"] for d in docs_list if d["filename"] == "Alcazar_Brochure.pdf")
    del_res = client.delete(f"/api/documents/{alcazar_id}", headers=headers_a)
    assert del_res.status_code == 200

    remaining_chunks = client.post(
        "/api/chat/retrieve",
        headers=headers_a,
        json={"query": "Hyundai Alcazar", "top_k": 6},
    ).json()["chunks"]
    assert all(c["document_name"] != "Alcazar_Brochure.pdf" for c in remaining_chunks)

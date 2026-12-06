import re
import uuid
from pathlib import Path
from typing import List

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from .auth import (
    create_access_token,
    get_current_user,
    hash_password,
    revoke_token,
    security_scheme,
    verify_password,
)
from .config import settings
from .database import Base, SessionLocal, engine, get_db
from .models import Document, User
from .pdf_processor import (
    PDFProcessingError,
    chunk_pages,
    extract_pages_from_pdf,
    infer_vehicle_model,
)
from .rag_service import (
    RAGConfigurationError,
    RAGServiceError,
    generate_rag_answer,
    get_document_chunks_preview,
    index_document_chunks,
    remove_document_from_store,
    retrieve_relevant_chunks,
)
from .schemas import (
    ChatRequest,
    ChatResponse,
    DocumentChunkPreview,
    DocumentDetailResponse,
    DocumentResponse,
    RetrieveRequest,
    RetrieveResponse,
    SourceReference,
    TokenResponse,
    UploadResponse,
    UserLogin,
    UserRegister,
    UserResponse,
)

# Create SQLite tables on startup
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title=settings.APP_NAME,
    description="RAG-powered Hyundai Automotive Assistant using FastAPI, SQLite, PyMuPDF, FAISS, and Gemini.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _sanitize_filename(filename: str) -> str:
    base = Path(filename).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    return cleaned or "brochure.pdf"


def process_document_pipeline(document_id: int) -> None:
    """
    Process an uploaded PDF brochure:
    1. Validate & extract text page-by-page using PyMuPDF
    2. Split text into overlapping chunks
    3. Generate Gemini embeddings and store in user's FAISS vector store
    4. Update document metadata and status in SQLite
    """
    db = SessionLocal()
    try:
        doc = db.query(Document).filter(Document.id == document_id).first()
        if not doc:
            return

        doc.status = "Processing"
        doc.error_message = None
        db.commit()

        file_path = Path(doc.stored_path)
        page_count, pages = extract_pages_from_pdf(file_path)

        # Auto-infer vehicle model from PDF text if user left it as general/empty
        if not doc.vehicle_model or doc.vehicle_model == "Hyundai General":
            sample_text = " ".join(text for _, text in pages[:2])
            doc.vehicle_model = infer_vehicle_model(doc.filename, sample_text)

        raw_chunks = chunk_pages(pages)
        indexed_count = index_document_chunks(
            user_id=doc.user_id,
            document_id=doc.id,
            document_name=doc.filename,
            vehicle_model=doc.vehicle_model,
            raw_chunks=raw_chunks,
        )

        doc.page_count = page_count
        doc.chunk_count = indexed_count
        doc.status = "Completed"
        doc.error_message = None
        db.commit()

    except (PDFProcessingError, RAGConfigurationError, RAGServiceError) as exc:
        db.rollback()
        doc = db.query(Document).filter(Document.id == document_id).first()
        if doc:
            doc.status = "Failed"
            doc.error_message = str(exc)
            db.commit()
    except Exception as exc:
        db.rollback()
        doc = db.query(Document).filter(Document.id == document_id).first()
        if doc:
            doc.status = "Failed"
            doc.error_message = f"Unexpected error while processing PDF: {exc}"
            db.commit()
    finally:
        db.close()


# --- Health Check ---

@app.get("/api/health")
def health_check():
    api_key = settings.get_gemini_api_key()
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "api_key_configured": bool(api_key),
    }


# --- Authentication Routes ---

@app.post("/api/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegister, db: Session = Depends(get_db)):
    normalized_email = payload.email.strip().lower()
    existing = db.query(User).filter(User.email == normalized_email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        full_name=payload.full_name.strip(),
        email=normalized_email,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user_id=user.id, email=user.email)
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))


@app.post("/api/auth/login", response_model=TokenResponse)
def login(payload: UserLogin, db: Session = Depends(get_db)):
    normalized_email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == normalized_email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    token = create_access_token(user_id=user.id, email=user.email)
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))


@app.post("/api/auth/logout")
def logout(
    credentials: HTTPAuthorizationCredentials = Depends(security_scheme),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if credentials and credentials.credentials:
        revoke_token(credentials.credentials, db)
    return {"message": "Logged out successfully."}


@app.get("/api/auth/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return current_user


# --- Document Management Routes ---

@app.post("/api/documents/upload", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_documents(
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(...),
    vehicle_model: str = Form(default=""),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please select at least one PDF brochure to upload.",
        )

    validated_files = []
    for upload in files:
        original_name = upload.filename or "brochure.pdf"
        if not original_name.lower().endswith(".pdf"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid file '{original_name}'. Only PDF (.pdf) brochures are supported.",
            )

        content = await upload.read()
        if len(content) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"The uploaded file '{original_name}' is empty.",
            )
        if len(content) > settings.MAX_UPLOAD_SIZE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"'{original_name}' exceeds the 25 MB upload limit.",
            )
        if not content.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"'{original_name}' is not a valid PDF file.",
            )

        validated_files.append((original_name, content))

    user_upload_dir = settings.UPLOAD_DIR / f"user_{current_user.id}"
    user_upload_dir.mkdir(parents=True, exist_ok=True)

    created_docs: List[Document] = []
    explicit_model = vehicle_model.strip()

    for original_name, content in validated_files:
        safe_name = _sanitize_filename(original_name)
        stored_name = f"{uuid.uuid4().hex}_{safe_name}"
        stored_path = user_upload_dir / stored_name

        with open(stored_path, "wb") as f:
            f.write(content)

        chosen_model = explicit_model if explicit_model else infer_vehicle_model(original_name)

        doc = Document(
            user_id=current_user.id,
            filename=Path(original_name).name,
            stored_path=str(stored_path),
            vehicle_model=chosen_model,
            file_size=len(content),
            page_count=0,
            chunk_count=0,
            status="Processing",
            error_message=None,
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)
        created_docs.append(doc)

        background_tasks.add_task(process_document_pipeline, doc.id)

    return UploadResponse(
        message=f"Uploaded {len(created_docs)} brochure(s). Processing started.",
        documents=[DocumentResponse.model_validate(d) for d in created_docs],
    )


@app.get("/api/documents", response_model=List[DocumentResponse])
def list_documents(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    docs = (
        db.query(Document)
        .filter(Document.user_id == current_user.id)
        .order_by(Document.uploaded_at.desc())
        .all()
    )
    return docs


@app.get("/api/documents/{document_id}", response_model=DocumentDetailResponse)
def get_document_detail(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == current_user.id)
        .first()
    )
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    chunks = get_document_chunks_preview(user_id=current_user.id, document_id=doc.id, limit=10)
    previews = [
        DocumentChunkPreview(
            page_number=c["page_number"],
            chunk_index=c["chunk_index"],
            text=c["text"],
        )
        for c in chunks
    ]

    doc_data = DocumentResponse.model_validate(doc).model_dump()
    return DocumentDetailResponse(**doc_data, chunks_preview=previews)


@app.get("/api/documents/{document_id}/download")
def download_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == current_user.id)
        .first()
    )
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )
    file_path = Path(doc.stored_path)
    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stored PDF file is missing on disk.",
        )
    return FileResponse(
        path=str(file_path),
        media_type="application/pdf",
        filename=doc.filename,
    )


@app.post("/api/documents/{document_id}/process", response_model=DocumentResponse)
def reprocess_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == current_user.id)
        .first()
    )
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    process_document_pipeline(doc.id)
    db.refresh(doc)
    return doc


@app.delete("/api/documents/{document_id}")
def delete_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == current_user.id)
        .first()
    )
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    remove_document_from_store(user_id=current_user.id, document_id=doc.id)

    file_path = Path(doc.stored_path)
    if file_path.exists():
        file_path.unlink()

    db.delete(doc)
    db.commit()
    return {"message": f"Deleted '{doc.filename}' successfully."}


# --- RAG & AI Chat Routes ---

@app.post("/api/chat/retrieve", response_model=RetrieveResponse)
def retrieve_chunks(
    payload: RetrieveRequest,
    current_user: User = Depends(get_current_user),
):
    query = payload.query.strip()
    if not query:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Query cannot be empty.",
        )

    try:
        chunks = retrieve_relevant_chunks(
            user_id=current_user.id,
            query=query,
            top_k=payload.top_k,
        )
    except RAGConfigurationError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    except RAGServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    refs = [
        SourceReference(
            document_id=c["document_id"],
            document_name=c["document_name"],
            vehicle_model=c["vehicle_model"],
            page_number=c["page_number"],
            excerpt=c["text"][:260] + ("..." if len(c["text"]) > 260 else ""),
            score=c["score"],
        )
        for c in chunks
    ]
    return RetrieveResponse(query=query, chunks=refs)


@app.post("/api/chat/ask", response_model=ChatResponse)
def ask_assistant(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    question = payload.question.strip()
    if not question:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please enter a question.",
        )

    completed_count = (
        db.query(Document)
        .filter(Document.user_id == current_user.id, Document.status == "Completed")
        .count()
    )

    try:
        result = generate_rag_answer(
            user_id=current_user.id,
            question=question,
            history=[m.model_dump() for m in payload.history],
            has_completed_docs=completed_count > 0,
            top_k=payload.top_k,
        )
        return ChatResponse(**result)
    except RAGConfigurationError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    except RAGServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

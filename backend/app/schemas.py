from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, EmailStr, Field


# --- Auth Schemas ---

class UserRegister(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=128)


class UserLogin(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class UserResponse(BaseModel):
    id: int
    full_name: str
    email: EmailStr
    created_at: datetime

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


# --- Document Schemas ---

class DocumentResponse(BaseModel):
    id: int
    filename: str
    vehicle_model: str
    file_size: int
    page_count: int
    chunk_count: int
    status: str
    error_message: Optional[str] = None
    uploaded_at: datetime

    model_config = {"from_attributes": True}


class DocumentChunkPreview(BaseModel):
    page_number: int
    chunk_index: int
    text: str


class DocumentDetailResponse(DocumentResponse):
    chunks_preview: List[DocumentChunkPreview] = []


class UploadResponse(BaseModel):
    message: str
    documents: List[DocumentResponse]


# --- Chat / RAG Schemas ---

class ChatHistoryMessage(BaseModel):
    role: str  # "user" or "assistant"
    content: str


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    history: List[ChatHistoryMessage] = []
    top_k: int = Field(default=8, ge=1, le=20)


class SourceReference(BaseModel):
    document_id: int
    document_name: str
    vehicle_model: str
    page_number: int
    excerpt: str
    score: float


class ChatResponse(BaseModel):
    answer: str
    sources: List[SourceReference]
    retrieved_count: int


class RetrieveRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    top_k: int = Field(default=6, ge=1, le=20)


class RetrieveResponse(BaseModel):
    query: str
    chunks: List[SourceReference]

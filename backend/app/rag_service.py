import json
import re
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import faiss
import numpy as np
from google import genai
from google.genai import types

from .config import settings
from .pdf_processor import HYUNDAI_MODELS


class RAGConfigurationError(Exception):
    """Raised when required LLM / embedding configuration (like API key) is missing."""


class RAGServiceError(Exception):
    """Raised when embedding generation or LLM response generation fails."""


_user_locks: Dict[int, threading.Lock] = {}
_locks_guard = threading.Lock()


def _get_user_lock(user_id: int) -> threading.Lock:
    with _locks_guard:
        if user_id not in _user_locks:
            _user_locks[user_id] = threading.Lock()
        return _user_locks[user_id]


def _user_store_dir(user_id: int) -> Path:
    store_dir = settings.VECTOR_STORE_DIR / f"user_{user_id}"
    store_dir.mkdir(parents=True, exist_ok=True)
    return store_dir


def _get_genai_client() -> genai.Client:
    api_key = settings.get_gemini_api_key()
    if not api_key:
        raise RAGConfigurationError(
            "GEMINI_API_KEY is not configured. Please add a valid Gemini API key to backend/.env."
        )
    return genai.Client(api_key=api_key)


def _normalize_vectors(vectors: np.ndarray) -> np.ndarray:
    """L2-normalize embedding vectors so FAISS IndexFlatIP computes cosine similarity."""
    if vectors.size == 0:
        return vectors.astype("float32")
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (vectors / norms).astype("float32")


def embed_texts(texts: List[str], task_type: str = "RETRIEVAL_DOCUMENT") -> np.ndarray:
    """Generate normalized embeddings for a list of strings using Gemini Embeddings API."""
    if not texts:
        return np.empty((0, 0), dtype="float32")

    client = _get_genai_client()
    all_embeddings: List[List[float]] = []
    batch_size = 40

    try:
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            response = client.models.embed_content(
                model=settings.GEMINI_EMBED_MODEL,
                contents=batch,
                config=types.EmbedContentConfig(task_type=task_type),
            )
            if not response.embeddings:
                raise RAGServiceError("Gemini embedding API returned no embeddings.")
            for item in response.embeddings:
                all_embeddings.append(list(item.values))
    except RAGConfigurationError:
        raise
    except Exception as exc:
        raise RAGServiceError(f"Failed to generate embeddings via Gemini API: {exc}") from exc

    arr = np.array(all_embeddings, dtype="float32")
    return _normalize_vectors(arr)


def _load_user_store(user_id: int) -> Tuple[List[Dict], Optional[np.ndarray], Optional[faiss.Index]]:
    store_dir = _user_store_dir(user_id)
    chunks_path = store_dir / "chunks.json"
    emb_path = store_dir / "embeddings.npy"
    index_path = store_dir / "index.faiss"

    if not chunks_path.exists() or not emb_path.exists() or not index_path.exists():
        return [], None, None

    with open(chunks_path, "r", encoding="utf-8") as f:
        chunks = json.load(f)
    embeddings = np.load(emb_path)
    index = faiss.read_index(str(index_path))
    return chunks, embeddings, index


def _save_user_store(user_id: int, chunks: List[Dict], embeddings: Optional[np.ndarray]) -> None:
    store_dir = _user_store_dir(user_id)
    chunks_path = store_dir / "chunks.json"
    emb_path = store_dir / "embeddings.npy"
    index_path = store_dir / "index.faiss"

    if not chunks or embeddings is None or len(chunks) == 0:
        for p in (chunks_path, emb_path, index_path):
            if p.exists():
                p.unlink()
        return

    embeddings = embeddings.astype("float32")
    dim = embeddings.shape[1]
    index = faiss.IndexFlatIP(dim)
    index.add(embeddings)

    with open(chunks_path, "w", encoding="utf-8") as f:
        json.dump(chunks, f, ensure_ascii=False, indent=2)
    np.save(emb_path, embeddings)
    faiss.write_index(index, str(index_path))


def index_document_chunks(
    user_id: int,
    document_id: int,
    document_name: str,
    vehicle_model: str,
    raw_chunks: List[Dict],
) -> int:
    """
    Embed chunks for a document and add them to the user's FAISS vector store.
    Replaces any older chunks belonging to the same document_id.
    """
    if not raw_chunks:
        return 0

    texts = [
        f"Document: {document_name} | Vehicle: {vehicle_model} | Page {c['page_number']}\n{c['text']}"
        for c in raw_chunks
    ]
    new_embeddings = embed_texts(texts, task_type="RETRIEVAL_DOCUMENT")

    new_records = [
        {
            "document_id": document_id,
            "document_name": document_name,
            "vehicle_model": vehicle_model,
            "page_number": c["page_number"],
            "chunk_index": c["chunk_index"],
            "text": c["text"],
        }
        for c in raw_chunks
    ]

    lock = _get_user_lock(user_id)
    with lock:
        existing_chunks, existing_embeddings, _ = _load_user_store(user_id)

        if existing_chunks and existing_embeddings is not None:
            keep_indices = [
                i for i, ch in enumerate(existing_chunks) if ch["document_id"] != document_id
            ]
            filtered_chunks = [existing_chunks[i] for i in keep_indices]
            filtered_embeddings = (
                existing_embeddings[keep_indices] if keep_indices else np.empty((0, new_embeddings.shape[1]), dtype="float32")
            )
            if len(filtered_chunks) > 0 and filtered_embeddings.shape[1] != new_embeddings.shape[1]:
                raise RAGServiceError(
                    "Embedding dimension mismatch with existing vector store. "
                    "Please delete existing brochures or keep the same embedding model."
                )
            combined_chunks = filtered_chunks + new_records
            combined_embeddings = (
                np.vstack([filtered_embeddings, new_embeddings])
                if len(filtered_chunks) > 0
                else new_embeddings
            )
        else:
            combined_chunks = new_records
            combined_embeddings = new_embeddings

        _save_user_store(user_id, combined_chunks, combined_embeddings)

    return len(new_records)


def remove_document_from_store(user_id: int, document_id: int) -> None:
    """Remove all indexed chunks for a deleted document and rebuild the user's FAISS index."""
    lock = _get_user_lock(user_id)
    with lock:
        existing_chunks, existing_embeddings, _ = _load_user_store(user_id)
        if not existing_chunks or existing_embeddings is None:
            return

        keep_indices = [
            i for i, ch in enumerate(existing_chunks) if ch["document_id"] != document_id
        ]
        if len(keep_indices) == len(existing_chunks):
            return

        remaining_chunks = [existing_chunks[i] for i in keep_indices]
        remaining_embeddings = existing_embeddings[keep_indices] if keep_indices else None
        _save_user_store(user_id, remaining_chunks, remaining_embeddings)


def get_document_chunks_preview(user_id: int, document_id: int, limit: int = 8) -> List[Dict]:
    """Return the first few indexed chunks for a document detail view."""
    lock = _get_user_lock(user_id)
    with lock:
        chunks, _, _ = _load_user_store(user_id)
    doc_chunks = [c for c in chunks if c["document_id"] == document_id]
    return doc_chunks[:limit]


def _detect_mentioned_models(query: str) -> List[str]:
    q = query.lower()
    mentioned: List[str] = []
    for canonical, keywords in HYUNDAI_MODELS:
        for kw in keywords:
            if re.search(rf"\b{re.escape(kw)}\b", q):
                mentioned.append(f"Hyundai {canonical}".lower())
                break
    return mentioned


def retrieve_relevant_chunks(
    user_id: int,
    query: str,
    top_k: int = 8,
    min_score: float = 0.25,
) -> List[Dict]:
    """
    Search the user's FAISS index for the most relevant brochure chunks.
    Balances results across mentioned Hyundai models when comparing multiple cars.
    """
    lock = _get_user_lock(user_id)
    with lock:
        chunks, _, index = _load_user_store(user_id)

    if not chunks or index is None:
        return []

    query_vec = embed_texts([query], task_type="RETRIEVAL_QUERY")
    search_k = min(len(chunks), max(top_k * 4, 24))
    scores, indices = index.search(query_vec, search_k)

    candidates: List[Dict] = []
    for score, idx in zip(scores[0], indices[0]):
        if idx < 0 or idx >= len(chunks):
            continue
        numeric_score = float(score)
        if numeric_score < min_score:
            continue
        chunk = chunks[idx]
        candidates.append(
            {
                "document_id": chunk["document_id"],
                "document_name": chunk["document_name"],
                "vehicle_model": chunk["vehicle_model"],
                "page_number": chunk["page_number"],
                "chunk_index": chunk["chunk_index"],
                "text": chunk["text"],
                "score": round(numeric_score, 4),
            }
        )

    if not candidates:
        return []

    # If the user asked to compare two or more specific Hyundai models,
    # ensure each mentioned model gets representation if present in the candidates.
    mentioned_models = _detect_mentioned_models(query)
    if len(mentioned_models) >= 2:
        selected: List[Dict] = []
        seen_keys = set()
        per_model_quota = max(2, top_k // len(mentioned_models))

        for model_name in mentioned_models:
            count = 0
            for item in candidates:
                key = (item["document_id"], item["chunk_index"])
                model_match = model_name in item["vehicle_model"].lower() or model_name.replace("hyundai ", "") in item["document_name"].lower()
                if model_match and key not in seen_keys:
                    selected.append(item)
                    seen_keys.add(key)
                    count += 1
                    if count >= per_model_quota:
                        break

        for item in candidates:
            if len(selected) >= top_k:
                break
            key = (item["document_id"], item["chunk_index"])
            if key not in seen_keys:
                selected.append(item)
                seen_keys.add(key)

        selected.sort(key=lambda x: x["score"], reverse=True)
        return selected[:top_k]

    return candidates[:top_k]


SYSTEM_INSTRUCTION = """You are the Hyundai Automotive Assistant, a helpful and strictly factual AI assistant that answers questions using ONLY the retrieved excerpts from the user's uploaded Hyundai vehicle brochures.

Follow these strict rules:
1. GROUNDING ONLY: Base every fact, specification, feature, variant detail, dimension, engine figure, safety feature, and recommendation strictly on the provided brochure excerpts.
2. NEVER INVENT SPECIFICATIONS: Never guess, extrapolate, or fill in vehicle specifications, prices, mileage, or variant features from general knowledge if they are not explicitly stated in the provided excerpts.
3. MISSING INFORMATION: If the provided brochure excerpts do not contain enough information to answer part or all of the question, clearly state that the information is not available in the uploaded brochures and ask the user to upload the relevant Hyundai brochure or clarify their question.
4. CITATIONS: Cite the source document name and page number (for example: `(Alcazar_Brochure.pdf, Page 4)`) for the facts you provide. When information comes from multiple brochures, cite all relevant sources.
5. COMPARISONS: When comparing Hyundai vehicles (such as Alcazar vs Creta, or i20 vs Aura) or comparing variants, present the comparison using a clean, readable Markdown table followed by a concise summary of key differences. If a specification is available for one vehicle/variant and missing for another in the excerpts, mark it as "Not specified in uploaded brochure".
6. RECOMMENDATIONS: When recommending a vehicle (e.g., based on budget, family size, city/highway usage, fuel preference, or customer requirements), explain clearly why the recommended Hyundai model fits those requirements using facts from the brochures.
"""


def generate_rag_answer(
    user_id: int,
    question: str,
    history: List[Dict],
    has_completed_docs: bool,
    top_k: int = 8,
) -> Dict:
    """
    Full RAG pipeline:
    1. Ensure API key is configured and user has processed documents.
    2. Retrieve relevant chunks from FAISS.
    3. Generate a grounded response using Gemini with strict citation instructions.
    """
    # Validate API key early so configuration errors are always reported clearly.
    client = _get_genai_client()

    if not has_completed_docs:
        return {
            "answer": (
                "No processed Hyundai brochures are currently available in your workspace. "
                "Please upload one or more Hyundai PDF brochures on the Documents page and wait for processing to complete before asking questions."
            ),
            "sources": [],
            "retrieved_count": 0,
        }

    retrieved = retrieve_relevant_chunks(user_id=user_id, query=question, top_k=top_k)

    if not retrieved:
        return {
            "answer": (
                "I could not find relevant information for your question in the uploaded Hyundai brochures. "
                "Please upload the relevant vehicle brochure or try rephrasing your question with the Hyundai model name."
            ),
            "sources": [],
            "retrieved_count": 0,
        }

    context_blocks = []
    for idx, chunk in enumerate(retrieved, start=1):
        context_blocks.append(
            f"[Source {idx} | Document: {chunk['document_name']} | Model: {chunk['vehicle_model']} | Page: {chunk['page_number']}]\n"
            f"{chunk['text']}"
        )
    context_text = "\n\n---\n\n".join(context_blocks)

    history_lines = []
    for msg in history[-6:]:
        role_label = "User" if msg.get("role") == "user" else "Assistant"
        content = (msg.get("content") or "").strip()
        if content:
            history_lines.append(f"{role_label}: {content}")
    history_text = "\n".join(history_lines)

    user_prompt = (
        f"Retrieved Hyundai Brochure Excerpts:\n\n{context_text}\n\n"
        + (f"Recent Conversation:\n{history_text}\n\n" if history_text else "")
        + f"Current User Question:\n{question}\n\n"
        "Answer using ONLY the retrieved brochure excerpts above, and include document name and page number citations."
    )

    try:
        response = client.models.generate_content(
            model=settings.GEMINI_CHAT_MODEL,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                temperature=0.2,
            ),
        )
        answer_text = (response.text or "").strip()
        if not answer_text:
            raise RAGServiceError("The Gemini API returned an empty response.")
    except RAGConfigurationError:
        raise
    except Exception as exc:
        raise RAGServiceError(f"Failed to generate AI response via Gemini API: {exc}") from exc

    sources = [
        {
            "document_id": item["document_id"],
            "document_name": item["document_name"],
            "vehicle_model": item["vehicle_model"],
            "page_number": item["page_number"],
            "excerpt": item["text"][:260] + ("..." if len(item["text"]) > 260 else ""),
            "score": item["score"],
        }
        for item in retrieved
    ]

    return {
        "answer": answer_text,
        "sources": sources,
        "retrieved_count": len(retrieved),
    }

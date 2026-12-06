# Hyundai Automotive Assistant (RAG-Powered Web Application)

A full-stack Retrieval-Augmented Generation (RAG) web application built for the Cyepro Solutions assignment. Authenticated users can upload Hyundai vehicle PDF brochures, automatically extract and index their contents in a FAISS vector store, and ask questions, compare models or variants, and get vehicle recommendations strictly grounded in the uploaded brochures with document and page-number citations.

---

## Features

- **User Authentication**: Email and password registration, login, logout (with server-side JWT revocation), bcrypt password hashing, and protected routes.
- **Dashboard**: Welcome view, assistant introduction, quick brochure upload form, recent uploaded documents table, and a direct button to start a conversation.
- **Document Management**:
  - Upload single or multiple Hyundai PDF brochures.
  - Automatic PDF validation, page-by-page text extraction using PyMuPDF, overlapping chunking, Gemini embedding generation, and FAISS vector indexing.
  - Live status tracking (`Processing`, `Completed`, `Failed`), document detail preview (metadata + extracted chunks), PDF download, retry/reprocess, and delete (removes from SQLite, disk, and FAISS index).
  - Strict per-user document isolation so users can only access and delete their own brochures.
- **AI Chat Interface (RAG)**:
  - Conversational interface with clickable example questions, loading indicator, clear chat button, and Markdown table rendering for vehicle/variant comparisons.
  - Strict grounding prompt: answers only from retrieved brochure chunks, never invents vehicle specifications, and displays expandable source references with document name, vehicle model, page number, relevance score, and excerpt.
- **Error Handling**: Clear user-facing errors for invalid login credentials, invalid/empty/encrypted PDFs, missing API keys, failed LLM/embedding requests, empty retrieval results, and network failures.

---

## Technologies Used

- **Frontend**: React.js, Vite, React Router, `react-markdown`, `remark-gfm`, `lucide-react`, CSS
- **Backend**: Python, FastAPI, Uvicorn, SQLAlchemy
- **Database**: SQLite (`hyundai_assistant.db`)
- **Authentication**: JWT (`PyJWT`) + `bcrypt` password hashing
- **PDF Processing**: PyMuPDF (`fitz`)
- **Vector Database & RAG**: FAISS (`faiss-cpu`) + custom RAG pipeline
- **LLM & Embeddings**: Google Gemini API (`google-genai`)

---

## Project Structure

```text
hyundai-rag-assistant/
├── .env.example
├── README.md
├── backend/
│   ├── .env.example
│   ├── requirements.txt
│   ├── uploads/                  # Uploaded PDFs organized per user (user_<id>/)
│   ├── vector_store/             # Per-user FAISS index, embeddings, and chunk metadata
│   ├── tests/
│   │   └── test_app.py           # Automated API, auth, PDF validation, and RAG tests
│   └── app/
│       ├── __init__.py
│       ├── config.py             # Environment settings and directories
│       ├── database.py           # SQLite SQLAlchemy setup
│       ├── models.py             # User, Document, RevokedToken tables
│       ├── schemas.py            # Pydantic request/response schemas
│       ├── auth.py               # Password hashing, JWT creation, token revocation
│       ├── pdf_processor.py      # PDF validation, page extraction, chunking
│       ├── rag_service.py        # Gemini embeddings, FAISS storage, retrieval, RAG chat
│       └── main.py               # FastAPI routes and background processing
└── frontend/
    ├── index.html
    ├── package.json
    ├── vite.config.js            # Proxies /api requests to FastAPI on port 8000
    └── src/
        ├── main.jsx
        ├── App.jsx
        ├── api/client.js         # Fetch client with JWT auth and error handling
        ├── context/AuthContext.jsx
        ├── components/
        │   ├── Layout.jsx
        │   └── ProtectedRoute.jsx
        ├── pages/
        │   ├── LoginPage.jsx
        │   ├── RegisterPage.jsx
        │   ├── DashboardPage.jsx
        │   ├── DocumentsPage.jsx
        │   ├── DocumentDetailPage.jsx
        │   └── ChatPage.jsx
        └── styles/
            └── app.css
```

---

## Prerequisites

- **Python 3.10+** (tested on Python 3.13)
- **Node.js 18+** and **npm**
- A **Google Gemini API key** (from Google AI Studio)

---

## Installation & Setup

### 1. Environment Variable Configuration

Copy the backend environment template to `backend/.env`:

```powershell
cd hyundai-rag-assistant
Copy-Item backend\.env.example backend\.env
```

Edit `backend/.env` and set your values:

```env
GEMINI_API_KEY=your_actual_gemini_api_key
GEMINI_CHAT_MODEL=gemini-3.5-flash-lite
GEMINI_EMBED_MODEL=gemini-embedding-001
JWT_SECRET_KEY=replace-with-a-long-random-secret
JWT_EXPIRE_MINUTES=1440
DATABASE_URL=sqlite:///./hyundai_assistant.db
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

> **Note:** Never commit `backend/.env` or expose your `GEMINI_API_KEY` in source code.

### 2. Backend Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Start the FastAPI server:

```powershell
uvicorn app.main:app --reload --port 8000
```

The backend API will be available at `http://127.0.0.1:8000` (interactive API docs at `http://127.0.0.1:8000/docs`).

### 3. Frontend Setup

Open a second terminal:

```powershell
cd hyundai-rag-assistant\frontend
npm install
npm run dev
```

The React application will be available at `http://localhost:5173`. Vite proxies `/api/*` requests directly to `http://127.0.0.1:8000`.

---

## How to Upload Brochures & Test RAG Functionality

1. **Create an Account**: Open `http://localhost:5173`, click **Create an account**, and register with your name, email, and password.
2. **Upload Hyundai Brochures**:
   - Navigate to **Documents** (or use the upload form on the **Dashboard**).
   - Select one or more Hyundai PDF brochures (for example: Hyundai Alcazar, Hyundai Creta, Hyundai i20, Hyundai Aura).
   - Optionally choose the Hyundai model (or leave on *Auto-detect from PDF / filename*).
   - Click **Upload & Process**.
   - Wait for the status badge to transition from `Processing` to `Completed`.
   - Click **View** on any brochure to inspect its metadata and extracted chunks.
3. **Test RAG Chat**:
   - Navigate to **AI Assistant**.
   - Try the clickable example questions:
     - *What are the features of the Hyundai Alcazar?*
     - *Compare the Hyundai Alcazar and Hyundai Creta.*
     - *What are the differences between Alcazar variants?*
     - *Should I choose the Hyundai i20 or Hyundai Aura?*
   - Verify that answers include Markdown comparison tables where appropriate and expand **Source References** below the response to verify the cited brochure names and page numbers.
   - Ask about a model whose brochure you have **not** uploaded yet to verify that the assistant refuses to invent specifications and asks you to upload the required brochure.

---

## Running Automated Tests

From `hyundai-rag-assistant/backend`:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

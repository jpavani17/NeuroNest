import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Download, RefreshCw, Trash2 } from "lucide-react";
import { api } from "../api/client";

function formatBytes(bytes) {
  if (!bytes) return "0 KB";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export default function DocumentDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();

  const [doc, setDoc] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function loadDetail() {
    try {
      const data = await api.getDocument(id);
      setDoc(data);
      setError("");
    } catch (err) {
      setError(err.message || "Failed to load document details.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadDetail();
  }, [id]);

  async function handleDownload() {
    if (!doc) return;
    setError("");
    try {
      await api.openDocumentPdf(doc.id, doc.filename);
    } catch (err) {
      setError(err.message || "Could not download PDF.");
    }
  }

  async function handleReprocess() {
    if (!doc) return;
    setBusy(true);
    setError("");
    try {
      await api.reprocessDocument(doc.id);
      await loadDetail();
    } catch (err) {
      setError(err.message || "Reprocessing failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete() {
    if (!doc) return;
    if (!window.confirm(`Delete "${doc.filename}" permanently?`)) return;
    setBusy(true);
    try {
      await api.deleteDocument(doc.id);
      navigate("/documents");
    } catch (err) {
      setError(err.message || "Failed to delete document.");
      setBusy(false);
    }
  }

  if (loading) {
    return <p className="muted-text">Loading document details...</p>;
  }

  if (error && !doc) {
    return (
      <div className="page-stack">
        <Link to="/documents" className="back-link">
          <ArrowLeft size={16} />
          <span>Back to Documents</span>
        </Link>
        <div className="alert alert-error">{error}</div>
      </div>
    );
  }

  return (
    <div className="page-stack">
      <div className="detail-top">
        <Link to="/documents" className="back-link">
          <ArrowLeft size={16} />
          <span>Back to Documents</span>
        </Link>

        <div className="detail-actions">
          <button type="button" className="btn btn-outline btn-sm" onClick={handleDownload}>
            <Download size={15} />
            <span>Download PDF</span>
          </button>
          <button
            type="button"
            className="btn btn-outline btn-sm"
            onClick={handleReprocess}
            disabled={busy}
          >
            <RefreshCw size={15} />
            <span>Reprocess</span>
          </button>
          <button
            type="button"
            className="btn btn-danger-outline btn-sm"
            onClick={handleDelete}
            disabled={busy}
          >
            <Trash2 size={15} />
            <span>Delete</span>
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <section className="card">
        <div className="detail-header">
          <div>
            <h1>{doc.filename}</h1>
            <p className="muted-text">{doc.vehicle_model}</p>
          </div>
          <span className={`status-badge status-${doc.status.toLowerCase()}`}>{doc.status}</span>
        </div>

        {doc.status === "Failed" && doc.error_message && (
          <div className="alert alert-error">
            <strong>Processing Error:</strong> {doc.error_message}
          </div>
        )}

        <div className="metadata-grid">
          <div className="metadata-item">
            <span className="meta-label">File Size</span>
            <span className="meta-value">{formatBytes(doc.file_size)}</span>
          </div>
          <div className="metadata-item">
            <span className="meta-label">Total Pages</span>
            <span className="meta-value">{doc.page_count || "—"}</span>
          </div>
          <div className="metadata-item">
            <span className="meta-label">Indexed Chunks</span>
            <span className="meta-value">{doc.chunk_count || "—"}</span>
          </div>
          <div className="metadata-item">
            <span className="meta-label">Uploaded On</span>
            <span className="meta-value">
              {new Date(doc.uploaded_at).toLocaleString()}
            </span>
          </div>
        </div>
      </section>

      <section className="card">
        <div className="card-header">
          <h2>Indexed Text Preview</h2>
          <p className="muted-text">
            Sample chunks extracted from this brochure for vector retrieval (showing up to 10
            chunks).
          </p>
        </div>

        {doc.chunks_preview && doc.chunks_preview.length > 0 ? (
          <div className="chunk-list">
            {doc.chunks_preview.map((chunk) => (
              <div key={chunk.chunk_index} className="chunk-item">
                <div className="chunk-meta">
                  Page {chunk.page_number} · Chunk #{chunk.chunk_index + 1}
                </div>
                <p className="chunk-text">{chunk.text}</p>
              </div>
            ))}
          </div>
        ) : (
          <p className="muted-text">
            No indexed chunks available yet. Ensure the document status is Completed.
          </p>
        )}
      </section>
    </div>
  );
}

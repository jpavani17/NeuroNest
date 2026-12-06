import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Eye, FileText, RefreshCw, Trash2, Upload } from "lucide-react";
import { api } from "../api/client";

const MODEL_OPTIONS = [
  "Hyundai Alcazar",
  "Hyundai Creta",
  "Hyundai i20",
  "Hyundai Aura",
  "Hyundai Venue",
  "Hyundai Verna",
  "Hyundai Exter",
  "Hyundai Tucson",
  "Hyundai Ioniq 5",
  "Hyundai Grand i10 Nios",
];

function formatBytes(bytes) {
  if (!bytes) return "0 KB";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatDate(isoString) {
  return new Date(isoString).toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function DocumentsPage() {
  const [documents, setDocuments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [selectedFiles, setSelectedFiles] = useState([]);
  const [vehicleModel, setVehicleModel] = useState("");
  const [customModel, setCustomModel] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadSuccess, setUploadSuccess] = useState("");
  const [actionBusyId, setActionBusyId] = useState(null);

  async function loadDocuments() {
    try {
      const list = await api.listDocuments();
      setDocuments(list);
      setError("");
    } catch (err) {
      setError(err.message || "Failed to load documents.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadDocuments();
  }, []);

  // Poll while any brochure is still being extracted & embedded
  useEffect(() => {
    const hasProcessing = documents.some((d) => d.status === "Processing");
    if (!hasProcessing) return;
    const timer = setInterval(loadDocuments, 2000);
    return () => clearInterval(timer);
  }, [documents]);

  async function handleUpload(e) {
    e.preventDefault();
    setError("");
    setUploadSuccess("");

    if (!selectedFiles.length) {
      setError("Please select one or more PDF files before uploading.");
      return;
    }

    const chosenModel = vehicleModel === "__custom__" ? customModel.trim() : vehicleModel;

    setUploading(true);
    try {
      const res = await api.uploadDocuments(selectedFiles, chosenModel);
      setUploadSuccess(res.message);
      setSelectedFiles([]);
      setVehicleModel("");
      setCustomModel("");
      e.target.reset();
      await loadDocuments();
    } catch (err) {
      setError(err.message || "Upload failed.");
    } finally {
      setUploading(false);
    }
  }

  async function handleDelete(doc) {
    if (!window.confirm(`Delete "${doc.filename}" and remove it from the search index?`)) {
      return;
    }
    setActionBusyId(doc.id);
    setError("");
    try {
      await api.deleteDocument(doc.id);
      setDocuments((prev) => prev.filter((item) => item.id !== doc.id));
    } catch (err) {
      setError(err.message || "Could not delete document.");
    } finally {
      setActionBusyId(null);
    }
  }

  async function handleReprocess(docId) {
    setActionBusyId(docId);
    setError("");
    try {
      await api.reprocessDocument(docId);
      await loadDocuments();
    } catch (err) {
      setError(err.message || "Reprocessing failed.");
    } finally {
      setActionBusyId(null);
    }
  }

  return (
    <div className="page-stack">
      <div className="page-heading">
        <h1>Document Management</h1>
        <p className="muted-text">
          Upload Hyundai vehicle PDF brochures. Each PDF is validated, split into page-tracked
          chunks, embedded, and indexed for RAG retrieval.
        </p>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {uploadSuccess && <div className="alert alert-success">{uploadSuccess}</div>}

      <section className="card">
        <div className="card-header">
          <h2>Upload PDF Brochures</h2>
        </div>

        <form onSubmit={handleUpload} className="upload-form">
          <div className="upload-form-grid">
            <div className="form-group">
              <label htmlFor="brochure-files">Select PDF Brochure(s)</label>
              <input
                id="brochure-files"
                type="file"
                accept=".pdf,application/pdf"
                multiple
                onChange={(e) => setSelectedFiles(Array.from(e.target.files || []))}
              />
              {selectedFiles.length > 0 && (
                <small className="field-hint">
                  {selectedFiles.length} file(s) selected:{" "}
                  {selectedFiles.map((f) => f.name).join(", ")}
                </small>
              )}
            </div>

            <div className="form-group">
              <label htmlFor="vehicle-model">Hyundai Vehicle Model</label>
              <select
                id="vehicle-model"
                value={vehicleModel}
                onChange={(e) => setVehicleModel(e.target.value)}
              >
                <option value="">Auto-detect from PDF / filename</option>
                {MODEL_OPTIONS.map((model) => (
                  <option key={model} value={model}>
                    {model}
                  </option>
                ))}
                <option value="__custom__">Other Hyundai model...</option>
              </select>
            </div>

            <div className="upload-submit-cell">
              <button type="submit" className="btn btn-primary" disabled={uploading}>
                <Upload size={16} />
                <span>{uploading ? "Uploading..." : "Upload & Process"}</span>
              </button>
            </div>
          </div>

          {vehicleModel === "__custom__" && (
            <div className="form-group custom-model-input">
              <label htmlFor="custom-model">Specify Hyundai Model Name</label>
              <input
                id="custom-model"
                type="text"
                value={customModel}
                onChange={(e) => setCustomModel(e.target.value)}
                placeholder="e.g. Hyundai Creta N Line"
              />
            </div>
          )}
        </form>
      </section>

      <section className="card">
        <div className="card-header-row">
          <h2>Uploaded Brochures ({documents.length})</h2>
          <button type="button" className="btn btn-outline btn-sm" onClick={loadDocuments}>
            <RefreshCw size={14} />
            <span>Refresh</span>
          </button>
        </div>

        {loading ? (
          <p className="muted-text">Loading brochures...</p>
        ) : documents.length === 0 ? (
          <div className="empty-state">
            <FileText size={30} className="empty-icon" />
            <p className="empty-title">No brochures uploaded</p>
            <p className="muted-text">
              Select one or more Hyundai PDF brochures above to build your knowledge base.
            </p>
          </div>
        ) : (
          <div className="table-wrapper">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Document Name</th>
                  <th>Hyundai Model</th>
                  <th>Upload Date</th>
                  <th>Pages / Chunks</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {documents.map((doc) => (
                  <tr key={doc.id}>
                    <td>
                      <div className="doc-name-cell">{doc.filename}</div>
                      <div className="doc-meta-sub">{formatBytes(doc.file_size)}</div>
                      {doc.status === "Failed" && doc.error_message && (
                        <div className="doc-error-note">{doc.error_message}</div>
                      )}
                    </td>
                    <td>{doc.vehicle_model}</td>
                    <td>{formatDate(doc.uploaded_at)}</td>
                    <td>
                      {doc.status === "Completed"
                        ? `${doc.page_count} pages · ${doc.chunk_count} chunks`
                        : "—"}
                    </td>
                    <td>
                      <span className={`status-badge status-${doc.status.toLowerCase()}`}>
                        {doc.status}
                      </span>
                    </td>
                    <td>
                      <div className="table-actions">
                        <Link
                          to={`/documents/${doc.id}`}
                          className="btn btn-outline btn-xs"
                          title="View document details"
                        >
                          <Eye size={14} />
                          <span>View</span>
                        </Link>
                        {doc.status === "Failed" && (
                          <button
                            type="button"
                            className="btn btn-outline btn-xs"
                            disabled={actionBusyId === doc.id}
                            onClick={() => handleReprocess(doc.id)}
                            title="Retry processing"
                          >
                            <RefreshCw size={14} />
                            <span>Retry</span>
                          </button>
                        )}
                        <button
                          type="button"
                          className="btn btn-danger-outline btn-xs"
                          disabled={actionBusyId === doc.id}
                          onClick={() => handleDelete(doc)}
                          title="Delete document"
                        >
                          <Trash2 size={14} />
                          <span>Delete</span>
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

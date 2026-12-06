import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, FileText, MessageSquare, Upload } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";

const MODEL_OPTIONS = [
  "",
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

function formatDate(isoString) {
  return new Date(isoString).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export default function DashboardPage() {
  const { user } = useAuth();
  const navigate = useNavigate();

  const [documents, setDocuments] = useState([]);
  const [loadingDocs, setLoadingDocs] = useState(true);
  const [docsError, setDocsError] = useState("");

  const [selectedFiles, setSelectedFiles] = useState([]);
  const [vehicleModel, setVehicleModel] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [uploadSuccess, setUploadSuccess] = useState("");

  async function fetchDocuments() {
    try {
      const list = await api.listDocuments();
      setDocuments(list);
      setDocsError("");
    } catch (err) {
      setDocsError(err.message || "Failed to load uploaded documents.");
    } finally {
      setLoadingDocs(false);
    }
  }

  useEffect(() => {
    fetchDocuments();
  }, []);

  useEffect(() => {
    const hasProcessing = documents.some((d) => d.status === "Processing");
    if (!hasProcessing) return;
    const timer = setInterval(fetchDocuments, 2500);
    return () => clearInterval(timer);
  }, [documents]);

  async function handleQuickUpload(e) {
    e.preventDefault();
    setUploadError("");
    setUploadSuccess("");

    if (!selectedFiles.length) {
      setUploadError("Please select at least one Hyundai brochure PDF file.");
      return;
    }

    setUploading(true);
    try {
      const res = await api.uploadDocuments(selectedFiles, vehicleModel);
      setUploadSuccess(res.message);
      setSelectedFiles([]);
      setVehicleModel("");
      e.target.reset();
      await fetchDocuments();
    } catch (err) {
      setUploadError(err.message || "Failed to upload brochure.");
    } finally {
      setUploading(false);
    }
  }

  return (
    <div className="page-stack">
      <section className="card">
        <div className="dashboard-welcome">
          <div>
            <h1>Welcome, {user?.full_name}</h1>
            <p className="muted-text">
              The <strong>Hyundai Automotive Assistant</strong> helps you explore vehicle
              specifications, compare models or variants, and answer customer questions using
              Retrieval-Augmented Generation (RAG) grounded directly in your uploaded Hyundai PDF
              brochures.
            </p>
          </div>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => navigate("/chat")}
          >
            <MessageSquare size={17} />
            <span>Start Conversation</span>
          </button>
        </div>
      </section>

      <section className="card">
        <div className="card-header">
          <h2>Upload Hyundai Brochures</h2>
          <p className="muted-text">
            Upload one or more official Hyundai PDF brochures to extract text, index sections, and
            enable accurate AI responses with page citations.
          </p>
        </div>

        {uploadError && <div className="alert alert-error">{uploadError}</div>}
        {uploadSuccess && <div className="alert alert-success">{uploadSuccess}</div>}

        <form onSubmit={handleQuickUpload} className="upload-form-grid">
          <div className="form-group">
            <label htmlFor="dashboard-files">PDF Brochure(s)</label>
            <input
              id="dashboard-files"
              type="file"
              accept=".pdf,application/pdf"
              multiple
              onChange={(e) => setSelectedFiles(Array.from(e.target.files || []))}
            />
          </div>

          <div className="form-group">
            <label htmlFor="dashboard-model">Hyundai Model (optional)</label>
            <select
              id="dashboard-model"
              value={vehicleModel}
              onChange={(e) => setVehicleModel(e.target.value)}
            >
              <option value="">Auto-detect from PDF / filename</option>
              {MODEL_OPTIONS.filter(Boolean).map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </div>

          <div className="upload-submit-cell">
            <button type="submit" className="btn btn-primary" disabled={uploading}>
              <Upload size={16} />
              <span>{uploading ? "Uploading..." : "Upload Brochure"}</span>
            </button>
          </div>
        </form>
      </section>

      <section className="card">
        <div className="card-header-row">
          <div>
            <h2>Uploaded Documents</h2>
            <p className="muted-text">
              Recent Hyundai brochures indexed in your workspace.
            </p>
          </div>
          <Link to="/documents" className="link-action">
            <span>Manage all documents</span>
            <ArrowRight size={15} />
          </Link>
        </div>

        {docsError && <div className="alert alert-error">{docsError}</div>}

        {loadingDocs ? (
          <p className="muted-text">Loading documents...</p>
        ) : documents.length === 0 ? (
          <div className="empty-state">
            <FileText size={28} className="empty-icon" />
            <p className="empty-title">No brochures uploaded yet</p>
            <p className="muted-text">
              Upload a Hyundai PDF brochure above (for example, Alcazar, Creta, i20, or Aura) to
              start asking questions.
            </p>
          </div>
        ) : (
          <div className="table-wrapper">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Document Name</th>
                  <th>Vehicle Model</th>
                  <th>Upload Date</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {documents.slice(0, 5).map((doc) => (
                  <tr key={doc.id}>
                    <td className="doc-name-cell">{doc.filename}</td>
                    <td>{doc.vehicle_model}</td>
                    <td>{formatDate(doc.uploaded_at)}</td>
                    <td>
                      <span className={`status-badge status-${doc.status.toLowerCase()}`}>
                        {doc.status}
                      </span>
                    </td>
                    <td>
                      <Link to={`/documents/${doc.id}`} className="table-link">
                        View
                      </Link>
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

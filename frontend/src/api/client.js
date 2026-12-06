const API_BASE = import.meta.env.VITE_API_BASE_URL || "";

export function getStoredToken() {
  return localStorage.getItem("hyundai_auth_token");
}

export function setStoredToken(token) {
  if (token) {
    localStorage.setItem("hyundai_auth_token", token);
  } else {
    localStorage.removeItem("hyundai_auth_token");
  }
}

async function request(path, options = {}) {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
    });
  } catch {
    throw new Error(
      "Unable to reach the backend server. Please verify the FastAPI server is running."
    );
  }

  if (response.status === 401) {
    const data = await response.json().catch(() => ({}));
    const message = data.detail || "Your session has expired. Please log in again.";
    // Clear invalid token on protected endpoint 401
    if (!path.startsWith("/api/auth/login") && !path.startsWith("/api/auth/register")) {
      setStoredToken(null);
      window.dispatchEvent(new Event("auth:unauthorized"));
    }
    throw new Error(message);
  }

  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || `Request failed (${response.status})`);
  }

  if (response.status === 204) {
    return null;
  }

  return response.json();
}

export const api = {
  health: () => request("/api/health"),

  register: (payload) =>
    request("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  login: (payload) =>
    request("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  logout: () =>
    request("/api/auth/logout", {
      method: "POST",
    }),

  me: () => request("/api/auth/me"),

  listDocuments: () => request("/api/documents"),

  getDocument: (id) => request(`/api/documents/${id}`),

  uploadDocuments: (files, vehicleModel = "") => {
    const formData = new FormData();
    for (const file of files) {
      formData.append("files", file);
    }
    formData.append("vehicle_model", vehicleModel);
    return request("/api/documents/upload", {
      method: "POST",
      body: formData,
    });
  },

  reprocessDocument: (id) =>
    request(`/api/documents/${id}/process`, {
      method: "POST",
    }),

  deleteDocument: (id) =>
    request(`/api/documents/${id}`, {
      method: "DELETE",
    }),

  openDocumentPdf: async (id, filename) => {
    const token = getStoredToken();
    const res = await fetch(`${API_BASE}/api/documents/${id}/download`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail || "Could not download the PDF.");
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.download = filename || "brochure.pdf";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  },

  askAssistant: (question, history = [], topK = 8) =>
    request("/api/chat/ask", {
      method: "POST",
      body: JSON.stringify({ question, history, top_k: topK }),
    }),
};

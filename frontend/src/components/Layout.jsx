import { useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import {
  Car,
  FileText,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquare,
  X,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";

export default function Layout({ children }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [sidebarOpen, setSidebarOpen] = useState(false);

  async function handleLogout() {
    await logout();
    navigate("/login");
  }

  function closeSidebar() {
    setSidebarOpen(false);
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          <button
            type="button"
            className="menu-toggle"
            onClick={() => setSidebarOpen((prev) => !prev)}
            aria-label="Toggle navigation menu"
          >
            {sidebarOpen ? <X size={20} /> : <Menu size={20} />}
          </button>

          <NavLink to="/dashboard" className="brand" onClick={closeSidebar}>
            <span className="brand-mark">
              <Car size={18} />
            </span>
            <span className="brand-text">
              Hyundai <span className="brand-accent">Assistant</span>
            </span>
          </NavLink>
        </div>

        <div className="topbar-right">
          <span className="user-label" title={user?.email}>
            {user?.full_name}
          </span>
          <button type="button" className="btn btn-outline btn-sm" onClick={handleLogout}>
            <LogOut size={15} />
            <span>Logout</span>
          </button>
        </div>
      </header>

      <div className="app-body">
        {sidebarOpen && <div className="sidebar-backdrop" onClick={closeSidebar} />}

        <aside className={`sidebar ${sidebarOpen ? "sidebar-open" : ""}`}>
          <nav className="sidebar-nav" aria-label="Main navigation">
            <NavLink
              to="/dashboard"
              className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
              onClick={closeSidebar}
            >
              <LayoutDashboard size={18} />
              <span>Dashboard</span>
            </NavLink>

            <NavLink
              to="/documents"
              className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
              onClick={closeSidebar}
            >
              <FileText size={18} />
              <span>Documents</span>
            </NavLink>

            <NavLink
              to="/chat"
              className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
              onClick={closeSidebar}
            >
              <MessageSquare size={18} />
              <span>AI Assistant</span>
            </NavLink>
          </nav>

          <div className="sidebar-footer">
            <p className="sidebar-note">
              Answers are generated strictly from your uploaded Hyundai PDF brochures.
            </p>
          </div>
        </aside>

        <main className="main-content">
          <div className="content-container">{children}</div>
        </main>
      </div>
    </div>
  );
}

import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, NavLink, Route, Routes, Link, useLocation } from "react-router-dom";
import { LiveStreamProvider } from "./hooks/useLiveStream";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { ConnectionBanner } from "./components/ConnectionBanner";
import { DashboardPage } from "./pages/DashboardPage";
import { ComparePage } from "./pages/ComparePage";
import { DatasetPage, ResearchPage } from "./pages/ExtraPages";
import { ModelPage } from "./pages/ModelPage";
import { DinoGamePage } from "./pages/DinoGamePage";
import "./styles.css";

function App() {
  const location = useLocation();
  return (
    <>
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <nav className="nav" aria-label="Main">
        <Link to="/" className="nav-brand">
          Neuro
        </Link>
        <NavLink to="/" end className={({ isActive }) => (isActive ? "active" : undefined)}>
          Dashboard
        </NavLink>
        <NavLink to="/compare" className={({ isActive }) => (isActive ? "active" : undefined)}>
          Compare
        </NavLink>
        <NavLink to="/dataset" className={({ isActive }) => (isActive ? "active" : undefined)}>
          Dataset
        </NavLink>
        <NavLink to="/model" className={({ isActive }) => (isActive ? "active" : undefined)}>
          Model
        </NavLink>
        <NavLink to="/play" className={({ isActive }) => (isActive ? "active" : undefined)}>
          Dino
        </NavLink>
        <NavLink to="/research" className={({ isActive }) => (isActive ? "active" : undefined)}>
          Research
        </NavLink>
      </nav>
      <ConnectionBanner />
      <div id="main-content" tabIndex={-1}>
        <ErrorBoundary resetKey={location.pathname}>
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/compare" element={<ComparePage />} />
            <Route path="/dataset" element={<DatasetPage />} />
            <Route path="/model" element={<ModelPage />} />
            <Route path="/play" element={<DinoGamePage />} />
            <Route path="/research" element={<ResearchPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </ErrorBoundary>
      </div>
    </>
  );
}

function NotFoundPage() {
  return (
    <div className="page">
      <h1>Page not found</h1>
      <p className="muted">
        <Link to="/">Back to the dashboard</Link>
      </p>
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <LiveStreamProvider>
        <App />
      </LiveStreamProvider>
    </BrowserRouter>
  </React.StrictMode>
);

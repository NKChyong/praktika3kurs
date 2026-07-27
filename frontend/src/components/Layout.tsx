import { useState, type FormEvent } from "react";
import { NavLink, Outlet } from "react-router";
import { getErrorMessage } from "../api/client";
import { useAuth } from "./AuthContext";
import { usePoint } from "./PointContext";

const links = [
  { to: "/", label: "Обзор", end: true },
  { to: "/upload", label: "Ввод данных" },
  { to: "/analytics", label: "Аналитика" },
  { to: "/staffing", label: "Персонал" },
];

export function Layout() {
  const { user, logout, loggingOut } = useAuth();
  const { points, currentPoint, loading, error, selectPoint, createPoint } = usePoint();
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [submitError, setSubmitError] = useState("");
  const [saving, setSaving] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) return;
    setSaving(true);
    setSubmitError("");
    try {
      await createPoint(name.trim());
      setName("");
      setShowCreate(false);
    } catch (requestError) {
      setSubmitError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">DZMainor</div>
        <div className="topbar-controls">
          <div className="point-control">
            <label htmlFor="point-select">Бизнес-точка</label>
            <select id="point-select" value={currentPoint?.id ?? ""} onChange={(event) => selectPoint(Number(event.target.value))} disabled={loading || !points.length}>
              {!points.length && <option value="">Нет точек</option>}
              {points.map((point) => <option key={point.id} value={point.id}>{point.name}</option>)}
            </select>
            <button className="button secondary compact" onClick={() => setShowCreate(true)}>Создать точку</button>
          </div>
          <div className="account-control">
            <span title={user?.login}>{user?.login}</span>
            <button
              className="button secondary compact"
              onClick={() => void logout()}
              disabled={loggingOut}
            >
              {loggingOut ? "Выход…" : "Выйти"}
            </button>
          </div>
        </div>
      </header>
      <aside className="sidebar">
        <nav>
          {links.map((link) => (
            <NavLink key={link.to} to={link.to} end={link.end}>{link.label}</NavLink>
          ))}
        </nav>
      </aside>
      <main className="content">
        {loading ? <LoadingState /> : error ? <ErrorState message={error} /> : <Outlet />}
      </main>
      {showCreate && (
        <div className="modal-backdrop" role="presentation" onMouseDown={() => setShowCreate(false)}>
          <form className="modal" role="dialog" aria-modal="true" aria-labelledby="create-point-title" onSubmit={submit} onMouseDown={(event) => event.stopPropagation()}>
            <h2 id="create-point-title">Новая бизнес-точка</h2>
            <label htmlFor="point-name">Название</label>
            <input
              id="point-name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              maxLength={200}
              autoFocus
              required
            />
            {submitError && <div className="alert error">{submitError}</div>}
            <div className="actions">
              <button type="button" className="button secondary" onClick={() => setShowCreate(false)}>Отмена</button>
              <button className="button" disabled={saving}>{saving ? "Создание…" : "Создать"}</button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

export function LoadingState({ text = "Загрузка данных…", fullPage = false }: { text?: string; fullPage?: boolean }) {
  return <div className={`state ${fullPage ? "full-page-state" : ""}`} role="status" aria-live="polite" aria-busy="true">
    <span className="spinner" aria-hidden="true" />{text}
  </div>;
}

export function ErrorState({ message }: { message: string }) {
  return <div className="alert error">{message}</div>;
}

export function EmptyState({ title, text }: { title: string; text: string }) {
  return <div className="empty"><h3>{title}</h3><p>{text}</p></div>;
}

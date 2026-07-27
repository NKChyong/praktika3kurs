import { useEffect, useRef } from "react";
import type { MapeStatus, Recommendation } from "../types/api";

export function MapeBadge({ value, status }: { value: number | null; status: MapeStatus }) {
  const labels = { good: "Хорошо", warning: "Требует внимания", critical: "Критично" };
  return <span className={`mape-badge ${status ?? "unknown"}`}>
    {value === null ? "Нет оценки" : `${Math.round(value)}% · ${labels[status!]}`}
  </span>;
}

export function RecommendationCards({ items }: { items: Recommendation[] }) {
  if (!items.length) return <p className="muted">Рекомендаций пока нет.</p>;
  return <div className="recommendation-cards">{items.map((item, index) =>
    <article className={`recommendation-card ${item.type}`} key={`${item.type}-${index}`}>
      <h3>{item.title}</h3>
      <p>{item.message ?? item.hours?.map((hour) => `${String(hour).padStart(2, "0")}:00`).join(", ")}</p>
    </article>,
  )}</div>;
}

export function ConfirmDialog({ open, title, text, strong, busy, onCancel, onConfirm }: {
  open: boolean; title: string; text: string; strong?: boolean; busy?: boolean;
  onCancel: () => void; onConfirm: () => void;
}) {
  const cancelRef = useRef<HTMLButtonElement>(null);
  useEffect(() => { if (open) cancelRef.current?.focus(); }, [open]);
  if (!open) return null;
  return <div className="modal-backdrop" role="presentation" onMouseDown={onCancel}>
    <div className="modal" role="dialog" aria-modal="true" aria-labelledby="confirm-title" aria-describedby="confirm-text" onMouseDown={(e) => e.stopPropagation()}>
      <h2 id="confirm-title">{title}</h2><p id="confirm-text">{text}</p>
      {strong && <p className="danger-note">Это действие нельзя отменить.</p>}
      <div className="actions">
        <button ref={cancelRef} type="button" className="button secondary" onClick={onCancel}>Отмена</button>
        <button type="button" className="button danger" onClick={onConfirm} disabled={busy}>{busy ? "Удаление…" : "Удалить"}</button>
      </div>
    </div>
  </div>;
}

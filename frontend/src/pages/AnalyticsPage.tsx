import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, getErrorMessage } from "../api/client";
import { MapeBadge } from "../components/Insights";
import { EmptyState, ErrorState } from "../components/Layout";
import { usePoint } from "../components/PointContext";
import type { AnalyticsInsights, Evaluation, HeatmapCell, ModelType } from "../types/api";
import { addDays, formatChartTime, formatDate, formatDateTime, formatNumber, localIsoDate, wallDate } from "../utils/format";

const weekdays = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];
export function AnalyticsPage() {
  const { currentPoint } = usePoint();
  const [model, setModel] = useState<ModelType>("calendar_adjusted");
  const [from, setFrom] = useState(localIsoDate(addDays(new Date(), -14)));
  const [to, setTo] = useState(localIsoDate(new Date()));
  const [evaluation, setEvaluation] = useState<Evaluation | null>(null);
  const [heatmap, setHeatmap] = useState<HeatmapCell[]>([]);
  const [insights, setInsights] = useState<AnalyticsInsights | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!currentPoint) return;
    setEvaluation(null); setError("");
    Promise.all([api.getHeatmap(currentPoint.id), api.getInsights(currentPoint.id)])
      .then(([map, next]) => { setHeatmap(map); setInsights(next); }).catch((e) => setError(getErrorMessage(e)));
  }, [currentPoint]);
  const evaluate = async () => {
    if (!currentPoint) return; setBusy(true); setError("");
    try { const next = await api.evaluate(currentPoint.id, model); setEvaluation(next); setFrom(wallDate(next.test_start)); setTo(wallDate(next.test_end)); }
    catch (e) { setError(getErrorMessage(e)); } finally { setBusy(false); }
  };
  const chart = useMemo(() => evaluation?.details.filter((row) => wallDate(row.hour_start) >= from && wallDate(row.hour_start) <= to).map((row) => ({ ...row, predicted: Math.round(row.predicted) })) ?? [], [evaluation, from, to]);
  if (!currentPoint) return <EmptyState title="Нет бизнес-точек" text="Сначала создайте точку и загрузите данные." />;
  return <div className="page"><div className="page-heading"><div><h1>Аналитика посещаемости</h1><p>Оценка прогноза и распределение нагрузки</p></div></div>{error && <ErrorState message={error} />}
    <section className="kpi-grid"><Kpi title="Среднее за день" value={formatNumber(insights?.average_visitors_per_day ?? 0)} note="Посетителей, 09:00–21:00" /><Kpi title="Перегруженные часы" value={`${formatNumber(insights?.overload_hours_percent ?? 0, 1)}%`} note="Не ниже 80% дневного пика" /><Kpi title="Дней в истории" value={formatNumber(insights?.days_count ?? 0)} note="С доступными данными" /><article className="kpi"><span>Последняя MAPE</span><strong><MapeBadge value={insights?.latest_mape ?? null} status={insights?.latest_mape_status ?? null} /></strong></article></section>
    <section className="panel"><h2>Топ-5 часов</h2>{insights?.top_hours.length ? <div className="table-wrap"><table><thead><tr><th>Час</th><th>Среднее</th><th>Максимум</th><th>Нагрузка</th></tr></thead><tbody>{insights.top_hours.map((row) => <tr key={row.hour}><td>{String(row.hour).padStart(2, "0")}:00</td><td>{formatNumber(row.average_visitors, 1)}</td><td>{row.maximum_visitors}</td><td><span className={`load-badge ${row.load_level}`}>{row.load_level === "high" ? "Высокая" : row.load_level === "low" ? "Низкая" : "Обычная"}</span></td></tr>)}</tbody></table></div> : <p className="muted">Недостаточно данных.</p>}</section>
    <section className="panel filters"><label>Начало периода<input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label><label>Конец периода<input type="date" min={from} value={to} onChange={(e) => setTo(e.target.value)} /></label><label>Модель<select value={model} onChange={(e) => setModel(e.target.value as ModelType)}><option value="calendar_adjusted">Календарная</option><option value="baseline">Базовая</option></select></label><button className="button align-end" onClick={evaluate} disabled={busy}>{busy ? "Оценка…" : "Оценить модель"}</button></section>
    {evaluation ? <><section className="kpi-grid"><Kpi title="MAPE" value={evaluation.mape === null ? "Не рассчитана" : `${formatNumber(evaluation.mape, 2)}%`} note={`Покрытие ${formatNumber(evaluation.mape_coverage_percent, 1)}%`} /><Kpi title="MAE" value={formatNumber(evaluation.mae, 2)} note="Средняя абсолютная ошибка" /><Kpi title="RMSE" value={formatNumber(evaluation.rmse, 2)} note="Среднеквадратичная ошибка" /><Kpi title="Строк в тесте" value={formatNumber(evaluation.evaluated_rows)} note={`Исключено нулей: ${evaluation.excluded_zero_rows}`} /></section>
      <div className="period-note">Обучение: {formatDate(evaluation.train_start)} — {formatDate(evaluation.train_end)}. Тест: {formatDate(evaluation.test_start)} — {formatDate(evaluation.test_end)}. Время: {currentPoint.timezone}.</div>
      <section className="panel"><h2>Факт и прогноз</h2>{chart.length ? <div className="chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={chart}><CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" /><XAxis dataKey="hour_start" tickFormatter={formatChartTime} minTickGap={42} /><YAxis /><Tooltip labelFormatter={(v) => formatDateTime(String(v))} /><Legend /><Line name="Факт" dataKey="actual" stroke="#2563eb" dot={false} /><Line name="Прогноз" dataKey="predicted" stroke="#d97706" dot={false} /></LineChart></ResponsiveContainer></div> : <EmptyState title="Период пуст" text="Измените границы периода." />}</section>
      <section className="panel"><h2>Крупнейшие ошибки</h2><div className="table-wrap"><table><thead><tr><th>Дата и час</th><th>Факт</th><th>Прогноз</th><th>Абсолютная ошибка</th></tr></thead><tbody>{evaluation.largest_errors.map((row) => <tr key={row.hour_start}><td>{formatDateTime(row.hour_start)}</td><td>{formatNumber(row.actual)}</td><td>{formatNumber(Math.round(row.predicted))}</td><td>{formatNumber(row.absolute_error, 1)}</td></tr>)}</tbody></table></div><p className="hint">MAPE рассчитывается только для часов с фактической посещаемостью больше нуля.</p></section>
      <section className="panel"><h2>Ошибка по часам суток</h2>{evaluation.errors_by_hour.length ? <div className="chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={evaluation.errors_by_hour}><CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" /><XAxis dataKey="hour" tickFormatter={(v) => `${String(v).padStart(2, "0")}:00`} /><YAxis /><Tooltip /><Bar dataKey="mae" name="MAE" fill="#2563eb" /></BarChart></ResponsiveContainer></div> : <EmptyState title="Нет почасовых ошибок" text="Для оценки недостаточно данных." />}</section></> : <EmptyState title="Оценка ещё не выполнена" text="Выберите модель и нажмите «Оценить модель»." />}
    <Heatmap data={heatmap} />
  </div>;
}
function Kpi({ title, value, note }: { title: string; value: string; note: string }) { return <article className="kpi"><span>{title}</span><strong>{value}</strong><small>{note}</small></article>; }
function Heatmap({ data }: { data: HeatmapCell[] }) {
  const maximum = Math.max(...data.map((row) => row.average_visitors), 1); const values = new Map(data.map((row) => [`${row.day_of_week}-${row.hour}`, row.average_visitors]));
  return <section className="panel"><h2>День недели × час</h2>{data.length ? <><div className="heatmap-scroll"><div className="heatmap"><div />{Array.from({ length: 24 }, (_, hour) => <div className="heat-hour" key={hour}>{hour}</div>)}{weekdays.flatMap((day, dayIndex) => [<div className="heat-day" key={`${day}-label`}>{day}</div>, ...Array.from({ length: 24 }, (_, hour) => { const value = values.get(`${dayIndex}-${hour}`); return <div className="heat-cell" key={`${dayIndex}-${hour}`} style={{ backgroundColor: value === undefined ? "#f3f4f6" : `rgba(37, 99, 235, ${0.12 + value / maximum * 0.78})` }} title={`${day}, ${hour}:00 — ${value ?? "нет данных"}`}>{value === undefined ? "—" : formatNumber(value)}</div>; })])}</div></div><div className="heat-legend"><span>Ниже</span><div className="legend-gradient" /><span>Выше</span></div></> : <EmptyState title="Нет данных для тепловой карты" text="Загрузите историю посещаемости." />}</section>;
}

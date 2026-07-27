import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Bar, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, getErrorMessage } from "../api/client";
import { RecommendationCards } from "../components/Insights";
import { EmptyState, ErrorState, LoadingState } from "../components/Layout";
import { usePoint } from "../components/PointContext";
import type { ModelType, StaffingDayPlan, StaffingRecommendation } from "../types/api";
import { addDays, addDaysToIso, formatDate, formatNumber, localIsoDate, wallDate, wallHour } from "../utils/format";

const loadLabels = { low: "Низкая", normal: "Обычная", high: "Высокая", critical: "Критическая" };
export function StaffingPage() {
  const { currentPoint, replacePoint } = usePoint();
  const [from, setFrom] = useState(localIsoDate(new Date()));
  const [to, setTo] = useState(localIsoDate(addDays(new Date(), 6)));
  const [model, setModel] = useState<ModelType>("calendar_adjusted");
  const [activeOnly, setActiveOnly] = useState(true);
  const [rows, setRows] = useState<StaffingRecommendation[]>([]);
  const [perEmployee, setPerEmployee] = useState(15), [minimum, setMinimum] = useState(1);
  const [rain, setRain] = useState(.85), [hot, setHot] = useState(1.05), [event, setEvent] = useState(1.25);
  const [plan, setPlan] = useState<StaffingDayPlan | null>(null);
  const [planMissing, setPlanMissing] = useState(false), [loading, setLoading] = useState(false), [saving, setSaving] = useState(false);
  const [error, setError] = useState(""), [success, setSuccess] = useState("");
  useEffect(() => { if (currentPoint) { setPerEmployee(currentPoint.visitors_per_employee); setMinimum(currentPoint.minimum_staff); setRain(currentPoint.rain_coefficient); setHot(currentPoint.hot_coefficient); setEvent(currentPoint.event_coefficient); } }, [currentPoint]);
  useEffect(() => {
    if (!currentPoint) return; let active = true;
    Promise.all([api.getSummary(currentPoint.id), api.getForecasts(currentPoint.id, { model_type: model })]).then(([summary, forecasts]) => {
      if (!active || !forecasts.length) return;
      const afterHistory = summary.date_to ? addDaysToIso(summary.date_to, 1) : "";
      const first = forecasts.find((row) => wallDate(row.forecast_for) >= afterHistory) ?? forecasts.at(-1)!;
      const date = wallDate(first.forecast_for); setFrom(date); setTo(addDaysToIso(date, 6));
    }).catch((e) => active && setError(getErrorMessage(e))); return () => { active = false; };
  }, [currentPoint, model]);
  const load = useCallback(async () => {
    if (!currentPoint || to < from) return; setLoading(true); setError("");
    try { setRows(await api.getStaffing(currentPoint.id, from, to, activeOnly, model)); } catch (e) { setError(getErrorMessage(e)); } finally { setLoading(false); }
  }, [currentPoint, from, to, activeOnly, model]);
  useEffect(() => { void load(); }, [load]);
  const loadPlan = useCallback(async () => {
    if (!currentPoint || !from) return; setPlanMissing(false);
    try { setPlan(await api.getStaffingDayPlan(currentPoint.id, from, model)); } catch { setPlan(null); setPlanMissing(true); }
  }, [currentPoint, from, model]);
  useEffect(() => { void loadPlan(); }, [loadPlan]);
  const save = async (e: FormEvent) => {
    e.preventDefault(); if (!currentPoint) return; setSaving(true); setError(""); setSuccess("");
    try { const point = await api.updatePoint(currentPoint.id, { visitors_per_employee: perEmployee, minimum_staff: minimum, rain_coefficient: rain, hot_coefficient: hot, event_coefficient: event }); replacePoint(point); setSuccess("Нормативы сохранены, рекомендации пересчитаны."); await Promise.all([load(), loadPlan()]); }
    catch (requestError) { setError(getErrorMessage(requestError)); } finally { setSaving(false); }
  };
  const daily = useMemo(() => { const map = new Map<string, { visitors: number; hours: number; peakStaff: number }>(); rows.forEach((row) => { const date = wallDate(row.forecast_for); const item = map.get(date) ?? { visitors: 0, hours: 0, peakStaff: 0 }; item.visitors += row.predicted_visitors; item.hours++; item.peakStaff = Math.max(item.peakStaff, row.recommended_staff); map.set(date, item); }); return [...map.entries()]; }, [rows]);
  const exportCsv = () => { const header = "date,hour,predicted_visitors,load_category,recommended_staff,is_active"; const body = rows.map((r) => [wallDate(r.forecast_for), `${wallHour(r.forecast_for)}:00`, Math.round(r.predicted_visitors), r.load_category, r.recommended_staff, r.is_active].join(",")); const url = URL.createObjectURL(new Blob([`\uFEFF${[header, ...body].join("\n")}`], { type: "text/csv;charset=utf-8" })); const a = document.createElement("a"); a.href = url; a.download = `staffing_${from}_${to}.csv`; a.click(); URL.revokeObjectURL(url); };
  if (!currentPoint) return <EmptyState title="Нет бизнес-точек" text="Сначала создайте точку." />;
  return <div className="page"><div className="page-heading"><div><h1>Рекомендации по персоналу</h1><p>Расчёт состава смены по сохранённому прогнозу</p></div><button className="button secondary" onClick={exportCsv} disabled={!rows.length}>Экспорт CSV</button></div>{error && <ErrorState message={error} />}{success && <div className="alert success">{success}</div>}
    <form className="panel settings-form" onSubmit={save}><fieldset className="plain-fieldset settings-fieldset"><legend>Нормативы и коэффициенты</legend><div className="filters"><label>Посетителей на сотрудника<input type="number" min=".1" step=".1" value={perEmployee} onChange={(e) => setPerEmployee(Number(e.target.value))} required /></label><label>Минимум сотрудников<input type="number" min="0" step="1" value={minimum} onChange={(e) => setMinimum(Number(e.target.value))} required /></label><label>Дождь<input type="number" min=".5" max="2" step=".01" value={rain} onChange={(e) => setRain(Number(e.target.value))} required /></label><label>Жара<input type="number" min=".5" max="2" step=".01" value={hot} onChange={(e) => setHot(Number(e.target.value))} required /></label><label>Событие<input type="number" min=".5" max="2" step=".01" value={event} onChange={(e) => setEvent(Number(e.target.value))} required /></label><button className="button align-end" disabled={saving}>{saving ? "Сохранение…" : "Сохранить настройки"}</button></div></fieldset></form>
    <section className="panel filters"><label>Начало периода<input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label><label>Конец периода<input type="date" min={from} value={to} onChange={(e) => setTo(e.target.value)} /></label><label>Модель<select value={model} onChange={(e) => setModel(e.target.value as ModelType)}><option value="calendar_adjusted">Календарная</option><option value="baseline">Базовая</option></select></label><label className="checkbox align-end"><input type="checkbox" checked={activeOnly} onChange={(e) => setActiveOnly(e.target.checked)} /> Только активные часы</label></section><p className="period-note">Время показано для зоны точки: {currentPoint.timezone}.</p>
    <section className="panel"><div className="section-heading"><div><h2>План выбранного дня</h2><p>{formatDate(from)}, модель: {model === "calendar_adjusted" ? "календарная" : "базовая"}</p></div></div>{planMissing ? <EmptyState title="Нет прогноза на день" text="Постройте прогноз для выбранной даты на странице «Обзор»." /> : plan ? <><div className="kpi-grid"><Kpi title="Посетители" value={formatNumber(Math.round(plan.total_visitors))} /><Kpi title="Человеко-часы" value={formatNumber(plan.person_hours)} /><Kpi title="Экономия" value={`${plan.savings_person_hours} ч · ${formatNumber(plan.savings_percent, 1)}%`} /><Kpi title="Средняя загрузка" value={`${formatNumber(plan.average_utilization_percent, 1)}%`} /></div><div className="chart"><ResponsiveContainer width="100%" height="100%"><ComposedChart data={plan.chart.map((r) => ({ ...r, visitors: Math.round(r.visitors), label: `${String(r.hour).padStart(2, "0")}:00` }))}><CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" /><XAxis dataKey="label" /><YAxis yAxisId="visitors" /><YAxis yAxisId="staff" orientation="right" /><Tooltip /><Legend /><Bar yAxisId="visitors" name="Посетители" dataKey="visitors" fill="#4f8b78" /><Line yAxisId="staff" name="Сотрудники" dataKey="staff" stroke="#d97706" /></ComposedChart></ResponsiveContainer></div><RecommendationCards items={plan.recommendations} /></> : <LoadingState text="Загрузка плана…" />}</section>
    {loading ? <LoadingState /> : rows.length ? <><section className="panel"><h2>Почасовые рекомендации</h2><div className="table-wrap"><table><thead><tr><th>Дата</th><th>Час</th><th>Прогноз</th><th>Нагрузка</th><th>Сотрудники</th></tr></thead><tbody>{rows.map((row) => <tr key={row.forecast_for} className={row.load_category === "critical" ? "peak-row" : ""}><td>{formatDate(row.forecast_for)}</td><td>{wallHour(row.forecast_for)}:00</td><td>{formatNumber(Math.round(row.predicted_visitors))}</td><td><span className={`load-badge ${row.load_category}`}>{loadLabels[row.load_category]}</span></td><td><strong>{row.recommended_staff}</strong></td></tr>)}</tbody></table></div></section><section className="panel"><h2>Итоги по дням</h2><div className="table-wrap"><table><thead><tr><th>Дата</th><th>Прогноз посетителей</th><th>Учтено часов</th><th>Пиковый состав</th></tr></thead><tbody>{daily.map(([date, item]) => <tr key={date}><td>{formatDate(date)}</td><td>{formatNumber(item.visitors)}</td><td>{item.hours}</td><td>{item.peakStaff}</td></tr>)}</tbody></table></div></section></> : <EmptyState title="Рекомендаций нет" text="Постройте прогноз или отключите фильтр активных часов." />}
  </div>;
}
function Kpi({ title, value }: { title: string; value: string }) { return <article className="kpi"><span>{title}</span><strong>{value}</strong></article>; }

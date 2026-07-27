import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, getErrorMessage } from "../api/client";
import { EmptyState, ErrorState, LoadingState } from "../components/Layout";
import { MapeBadge, RecommendationCards } from "../components/Insights";
import { usePoint } from "../components/PointContext";
import type { AnalyticsSummary, Attendance, Dashboard, DayOverride, DayType, Forecast, ModelType, WeatherType } from "../types/api";
import {
  addDaysToIso,
  dayEnd,
  dayStart,
  formatChartTime,
  formatDate,
  formatDateTime,
  formatNumber,
  wallDate,
} from "../utils/format";

export function OverviewPage() {
  const { currentPoint } = usePoint();
  const [summary, setSummary] = useState<AnalyticsSummary | null>(null);
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [selectedDate, setSelectedDate] = useState("");
  const [attendance, setAttendance] = useState<Attendance[]>([]);
  const [forecasts, setForecasts] = useState<Forecast[]>([]);
  const [loading, setLoading] = useState(false);
  const [forecasting, setForecasting] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [showForecast, setShowForecast] = useState(false);
  const [startDate, setStartDate] = useState("");
  const [horizon, setHorizon] = useState(7);
  const [model, setModel] = useState<ModelType>("calendar_adjusted");
  const [overrides, setOverrides] = useState<Record<string, { day_type: DayType; weather: WeatherType }>>({});

  const load = useCallback(async () => {
    if (!currentPoint) return;
    setLoading(true);
    setError("");
    try {
      const nextSummary = await api.getSummary(currentPoint.id);
      setSummary(nextSummary);
      const latestDate = nextSummary.date_to ? wallDate(nextSummary.date_to) : wallDate(new Date().toISOString());
      const dashboardDate = selectedDate || latestDate;
      setSelectedDate(dashboardDate);
      setStartDate((current) => current || addDaysToIso(latestDate, 1));
      const attendanceFrom = addDaysToIso(latestDate, -6);
      const forecastFrom = addDaysToIso(latestDate, 1);
      const [history, nextDashboard, nextForecasts] = await Promise.all([
        nextSummary.total_records
          ? api.getAttendance(currentPoint.id, {
              date_from: dayStart(attendanceFrom),
              date_to: dayEnd(latestDate),
              limit: 10_000,
            })
          : Promise.resolve([]),
        api.getDashboard(currentPoint.id, dashboardDate),
        api.getForecasts(currentPoint.id, {
          date_from: dayStart(forecastFrom),
          date_to: dayEnd(addDaysToIso(forecastFrom, 6)),
          model_type: "calendar_adjusted",
        }),
      ]);
      setAttendance(history);
      setDashboard(nextDashboard);
      setForecasts(nextForecasts);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setLoading(false);
    }
  }, [currentPoint, selectedDate]);

  useEffect(() => {
    void load();
  }, [load]);

  const runForecast = async () => {
    if (!currentPoint || !startDate) return;
    setForecasting(true);
    setError("");
    setSuccess("");
    try {
      const dayOverrides: DayOverride[] = Object.entries(overrides)
        .filter(([, item]) => item.day_type !== "auto" || item.weather !== "normal")
        .map(([date, item]) => ({ date, ...item }));
      await api.runForecast(currentPoint.id, startDate, horizon, model, dayOverrides);
      setSuccess(`Прогноз на ${horizon} дн. построен.`);
      setShowForecast(false);
      await load();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setForecasting(false);
    }
  };

  const chartData = useMemo(() => {
    return dashboard?.hourly.map((item) => ({
      ...item, label: `${String(item.hour).padStart(2, "0")}:00`,
      forecast: item.forecast === null ? null : Math.round(item.forecast),
    })) ?? [];
  }, [dashboard]);

  const sevenDayData = useMemo(() => [
    ...attendance.map((item) => ({ time: item.hour_start, actual: item.visitors as number | undefined })),
    ...forecasts.map((item) => ({ time: item.forecast_for, forecast: Math.round(item.predicted_visitors) as number | undefined })),
  ].sort((a, b) => a.time.localeCompare(b.time)), [attendance, forecasts]);
  const overrideDates = useMemo(
    () => startDate
      ? Array.from({ length: horizon }, (_, index) => addDaysToIso(startDate, index))
      : [],
    [startDate, horizon],
  );

  if (!currentPoint) return <EmptyState title="Нет бизнес-точек" text="Создайте точку в верхней панели, чтобы начать работу." />;
  if (loading) return <LoadingState />;

  return (
    <div className="page">
      <div className="page-heading">
        <div><h1>Обзор точки</h1><p>{currentPoint.name}</p></div>
        <button className="button" onClick={() => setShowForecast(true)} disabled={!summary?.total_records}>
          Построить прогноз
        </button>
      </div>
      {error && <ErrorState message={error} />}
      {success && <div className="alert success">{success}</div>}
      {!summary?.total_records ? (
        <EmptyState title="Данные не загружены" text="Загрузите CSV с историей посещаемости на странице «Ввод данных»." />
      ) : (
        <>
          <div className="period-note">
            Доступный период: {formatDate(summary.date_from!)} — {formatDate(summary.date_to!)}.
            Время показано для зоны точки: {currentPoint.timezone}.
          </div>
          <section className="kpi-grid">
            <Kpi title="Посетителей за день" value={formatNumber(dashboard?.daily_total ?? 0)} />
            <Kpi title="Пик выбранного дня" value={formatNumber(dashboard?.daily_peak ?? 0)} />
            <Kpi title="Человеко-часы" value={dashboard?.staff_person_hours === null ? "Нет прогноза" : formatNumber(dashboard?.staff_person_hours ?? 0)} />
            <article className="kpi"><span>MAPE</span><strong><MapeBadge value={dashboard?.latest_mape ?? null} status={dashboard?.latest_mape_status ?? null} /></strong></article>
            <Kpi title="Среднее за час" value={formatNumber(summary.average_visitors ?? 0, 1)} />
            <Kpi title="Пиковое значение" value={formatNumber(summary.maximum_visitors ?? 0)} />
            <Kpi title="Загруженный день" value={summary.busiest_day ? formatDate(summary.busiest_day) : "—"} />
            <Kpi title="Загруженный час" value={summary.busiest_hour === null ? "—" : `${String(summary.busiest_hour).padStart(2, "0")}:00`} />
            <Kpi title="Почасовых записей" value={formatNumber(summary.total_records)} />
          </section>
          <section className="panel">
            <div className="section-heading"><div><h2>Выбранный день</h2><p>Факт и сохранённый прогноз, 09:00–21:00</p></div>
              <label>Дата<input type="date" value={selectedDate} onChange={(event) => setSelectedDate(event.target.value)} /></label>
            </div>
            <div className="chart"><ResponsiveContainer width="100%" height="100%"><ComposedChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" /><XAxis dataKey="label" /><YAxis allowDecimals={false} />
              <Tooltip /><Legend /><Bar name="Факт" dataKey="actual" fill="#2563eb" /><Line name="Прогноз" type="monotone" dataKey="forecast" stroke="#d97706" strokeWidth={2} />
            </ComposedChart></ResponsiveContainer></div>
          </section>
          <section className="panel">
            <h2>Средний поток по дням недели</h2>
            <div className="chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={dashboard?.weekday_averages.map((row) => ({ ...row, day: ["Пн","Вт","Ср","Чт","Пт","Сб","Вс"][row.day_of_week] })) ?? []}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" /><XAxis dataKey="day" /><YAxis allowDecimals={false} /><Tooltip />
              <Bar name="Среднее за день" dataKey="average_daily_total" fill="#4f8b78" />
            </BarChart></ResponsiveContainer></div>
          </section>
          <section className="panel">
            <div className="section-heading">
              <div><h2>Факт и ближайший прогноз</h2><p>7 дней истории и 7 дней сохранённого прогноза</p></div>
            </div>
            {sevenDayData.length ? (
              <div className="chart">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={sevenDayData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
                    <XAxis dataKey="time" tickFormatter={formatChartTime} minTickGap={40} />
                    <YAxis allowDecimals={false} />
                    <Tooltip labelFormatter={(value) => formatDateTime(String(value))} />
                    <Legend />
                    <Line name="Факт" type="monotone" dataKey="actual" stroke="#2563eb" dot={false} connectNulls={false} />
                    <Line name="Прогноз" type="monotone" dataKey="forecast" stroke="#d97706" dot={false} connectNulls={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            ) : <EmptyState title="Нет данных для графика" text="Постройте прогноз после загрузки истории." />}
          </section>
          <section className="panel">
            <h2>Краткие рекомендации</h2>
            <RecommendationCards items={dashboard?.recommendations ?? []} />
          </section>
        </>
      )}
      {showForecast && <div className="modal-backdrop" role="presentation" onMouseDown={() => setShowForecast(false)}>
        <section className="modal forecast-modal" role="dialog" aria-modal="true" aria-labelledby="forecast-title" onMouseDown={(event) => event.stopPropagation()}>
          <h2 id="forecast-title">Новый прогноз</h2>
          <div className="filters">
            <label>Начальная дата<input type="date" value={startDate} onChange={(event) => { setStartDate(event.target.value); setOverrides({}); }} /></label>
            <label>Горизонт, дней<input type="number" min="1" max="30" value={horizon} onChange={(event) => { setHorizon(Number(event.target.value)); setOverrides({}); }} /></label>
            <label>Модель<select value={model} onChange={(event) => setModel(event.target.value as ModelType)}><option value="calendar_adjusted">Календарная</option><option value="baseline">Базовая</option></select></label>
          </div>
          <fieldset className="plain-fieldset"><legend>Контекст дней (необязательно)</legend>
            <div className="override-list">{overrideDates.map((date) => {
              const item = overrides[date] ?? { day_type: "auto" as DayType, weather: "normal" as WeatherType };
              return <div className="override-row" key={date}><span>{formatDate(date)}</span>
                <select aria-label={`Тип дня ${date}`} value={item.day_type} onChange={(event) => setOverrides((all) => ({ ...all, [date]: { ...item, day_type: event.target.value as DayType } }))}>
                  <option value="auto">Авто</option><option value="weekday">Рабочий</option><option value="weekend">Выходной</option><option value="event">Событие</option>
                </select>
                <select aria-label={`Погода ${date}`} value={item.weather} onChange={(event) => setOverrides((all) => ({ ...all, [date]: { ...item, weather: event.target.value as WeatherType } }))}>
                  <option value="normal">Обычно</option><option value="rain">Дождь</option><option value="hot">Жара</option>
                </select>
              </div>;
            })}</div>
          </fieldset>
          <div className="actions"><button className="button secondary" onClick={() => setShowForecast(false)}>Отмена</button><button className="button" onClick={runForecast} disabled={forecasting}>{forecasting ? "Расчёт…" : "Построить"}</button></div>
        </section>
      </div>}
    </div>
  );
}

function Kpi({ title, value }: { title: string; value: string }) {
  return <article className="kpi"><span>{title}</span><strong>{value}</strong></article>;
}

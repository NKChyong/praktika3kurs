import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent, type FormEvent } from "react";
import { api, getErrorMessage } from "../api/client";
import { ConfirmDialog } from "../components/Insights";
import { EmptyState, ErrorState } from "../components/Layout";
import { usePoint } from "../components/PointContext";
import type { AttendanceDay, DayType, ImportResult, WeatherType } from "../types/api";
import { formatDate, formatDateTime, formatNumber, localIsoDate } from "../utils/format";

const hours = Array.from({ length: 13 }, (_, index) => index + 9);
const weekdays = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];
const dayLabels = { auto: "Авто", weekday: "Рабочий", weekend: "Выходной", event: "Событие" };
const weatherLabels = { normal: "Обычно", rain: "Дождь", hot: "Жара" };

export function DataUploadPage() {
  const { currentPoint } = usePoint();
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [result, setResult] = useState<ImportResult | null>(null);
  const [date, setDate] = useState(localIsoDate(new Date()));
  const [dayType, setDayType] = useState<DayType>("auto");
  const [weather, setWeather] = useState<WeatherType>("normal");
  const [values, setValues] = useState<Record<number, string>>(() => Object.fromEntries(hours.map((hour) => [hour, "0"])));
  const [days, setDays] = useState<AttendanceDay[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [historyDate, setHistoryDate] = useState("");
  const [confirm, setConfirm] = useState<{ mode: "all" | "day"; date?: string } | null>(null);
  const limit = 10;

  const loadHistory = useCallback(async () => {
    if (!currentPoint) return;
    try { const page = await api.getAttendanceDays(currentPoint.id, limit, offset, historyDate); setDays(page.items); setTotal(page.total); }
    catch (requestError) { setError(getErrorMessage(requestError)); }
  }, [currentPoint, offset, historyDate]);
  useEffect(() => { void loadHistory(); }, [loadHistory]);
  useEffect(() => setOffset(0), [currentPoint?.id]);

  const quality = useMemo(() => {
    const numbers = hours.map((hour) => Number(values[hour] || 0));
    const sum = numbers.reduce((a, b) => a + b, 0);
    if (!sum) return { tone: "warning", text: "Заполните посещаемость: сейчас весь день нулевой." };
    if (numbers.filter((value) => value > 0).length < 8) return { tone: "warning", text: "Много нулевых часов — проверьте полноту данных." };
    return { tone: "good", text: "Данные выглядят согласованно и готовы к сохранению." };
  }, [values]);
  const chooseFile = (next?: File) => {
    setError(""); setResult(null);
    if (!next) return;
    if (!next.name.toLowerCase().endsWith(".csv")) { setError("Выберите файл с расширением .csv."); return; }
    setFile(next);
  };
  const upload = async () => {
    if (!currentPoint || !file) return; setBusy(true); setError("");
    try {
      const next = await api.uploadAttendance(currentPoint.id, file);
      if (!next.accepted_rows) { setError(next.errors[0] ?? "Файл не содержит корректных строк."); return; }
      setResult(next); setSuccess("CSV успешно импортирован."); setOffset(0); await loadHistory();
    } catch (requestError) { setError(getErrorMessage(requestError)); } finally { setBusy(false); }
  };
  const saveDay = async (event: FormEvent) => {
    event.preventDefault(); if (!currentPoint) return; setBusy(true); setError(""); setSuccess("");
    try {
      await api.replaceAttendanceDay(currentPoint.id, date, { day_type: dayType, weather, hours: hours.map((hour) => ({ hour, visitors: Number(values[hour]) })) });
      setSuccess(`День ${formatDate(date)} полностью сохранён.`); setOffset(0); await loadHistory();
    } catch (requestError) { setError(getErrorMessage(requestError)); } finally { setBusy(false); }
  };
  const loadDay = (item: AttendanceDay) => {
    setDate(item.date); setDayType(item.context.day_type); setWeather(item.context.weather);
    setValues(Object.fromEntries(hours.map((hour) => [hour, String(item.hours.find((row) => row.hour === hour)?.visitors ?? 0)])));
    document.getElementById("manual-day")?.scrollIntoView({ behavior: "smooth" });
  };
  const remove = async () => {
    if (!currentPoint || !confirm) return; setBusy(true);
    try {
      if (confirm.mode === "all") await api.clearAttendance(currentPoint.id);
      else await api.deleteAttendanceDay(currentPoint.id, confirm.date!);
      setSuccess(confirm.mode === "all" ? "Все данные посещаемости удалены." : `День ${formatDate(confirm.date!)} удалён.`);
      setConfirm(null); setOffset(0); await loadHistory();
    } catch (requestError) { setError(getErrorMessage(requestError)); } finally { setBusy(false); }
  };
  const demo = async () => {
    if (!currentPoint) return; setBusy(true); setError("");
    try { await api.createDemoAttendance(currentPoint.id); setSuccess("Созданы демонстрационные данные за 30 дней."); setOffset(0); await loadHistory(); }
    catch (requestError) { setError(getErrorMessage(requestError)); } finally { setBusy(false); }
  };
  const downloadExample = () => {
    const url = URL.createObjectURL(new Blob(["timestamp,visitors,weather,day_type\n2026-01-01 08:00:00,10,rain,weekday\n2026-01-01 09:00:00,16,rain,weekday\n"], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a"); link.href = url; link.download = "attendance_example.csv"; link.click(); URL.revokeObjectURL(url);
  };
  const drop = (event: DragEvent) => { event.preventDefault(); setDragging(false); chooseFile(event.dataTransfer.files[0]); };

  if (!currentPoint) return <EmptyState title="Нет бизнес-точек" text="Сначала создайте точку в верхней панели." />;
  return <div className="page">
    <div className="page-heading"><div><h1>Загрузка данных</h1><p>Импорт истории посещаемости для точки «{currentPoint.name}»</p></div></div>
    {error && <ErrorState message={error} />}{success && <div className="alert success" aria-live="polite">{success}</div>}
    <section className="panel upload-layout"><div>
      <div className={`dropzone ${dragging ? "dragging" : ""}`} onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={drop} onClick={() => inputRef.current?.click()}>
        <input ref={inputRef} type="file" accept=".csv,text/csv" hidden onChange={(e) => chooseFile(e.target.files?.[0])} />
        <strong>{file?.name ?? "Выберите CSV или перетащите файл сюда"}</strong><span>{file ? `${formatNumber(file.size / 1024, 1)} КБ` : "Максимальный размер задаётся сервером"}</span>
      </div><div className="actions"><button className="button" onClick={upload} disabled={!file || busy}>{busy ? "Загрузка…" : "Загрузить CSV"}</button><button className="button secondary" onClick={downloadExample}>Скачать пример CSV</button></div>
    </div><div className="format-help"><h2>Формат файла</h2><p>Обязательные колонки: <code>timestamp</code> и <code>visitors</code>.</p><p>Необязательные: <code>weather</code> (<code>normal</code>, <code>rain</code>, <code>hot</code>) и <code>day_type</code> (<code>auto</code>, <code>weekday</code>, <code>weekend</code>, <code>event</code>).</p><p>Разделитель: запятая или точка с запятой. Строки одного часа суммируются.</p><pre>timestamp,visitors,weather,day_type{"\n"}2026-01-01 08:00:00,10,rain,weekday</pre></div></section>
    <section className="panel" id="manual-day"><div className="section-heading"><div><h2>Ручной ввод дня</h2><p>Сохранение полностью заменит 13 часов выбранной даты.</p></div></div>
      <form onSubmit={saveDay}><div className="filters"><label>Дата<input type="date" value={date} onChange={(e) => setDate(e.target.value)} required /></label><label>Тип дня<select value={dayType} onChange={(e) => setDayType(e.target.value as DayType)}>{Object.entries(dayLabels).map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select></label><label>Погода<select value={weather} onChange={(e) => setWeather(e.target.value as WeatherType)}>{Object.entries(weatherLabels).map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select></label></div>
        <fieldset className="plain-fieldset"><legend>Посетители по часам</legend><div className="hour-inputs">{hours.map((hour) => <label key={hour}>{String(hour).padStart(2, "0")}:00<input type="number" min="0" step="1" value={values[hour]} onChange={(e) => setValues((all) => ({ ...all, [hour]: e.target.value }))} required /></label>)}</div></fieldset>
        <div className={`quality-hint ${quality.tone}`}>{quality.text}</div><div className="actions"><button className="button" disabled={busy}>{busy ? "Сохранение…" : "Сохранить день"}</button></div>
      </form>
    </section>
    {result && <section className="panel"><h2>Результат импорта</h2><div className="kpi-grid small"><Kpi title="Всего строк" value={result.total_rows} /><Kpi title="Принято" value={result.accepted_rows} /><Kpi title="Отклонено" value={result.rejected_rows} /><Kpi title="Почасовых записей" value={result.aggregated_rows} /></div>{result.errors.length > 0 && <div className="validation-errors"><ul>{result.errors.map((item) => <li key={item}>{item}</li>)}</ul></div>}<div className="table-wrap"><table><thead><tr><th>Начало часа</th><th>Посетители</th></tr></thead><tbody>{result.preview.map((row) => <tr key={row.hour_start}><td>{formatDateTime(row.hour_start)}</td><td>{row.visitors}</td></tr>)}</tbody></table></div></section>}
    <section className="panel"><div className="section-heading"><div><h2>История дней</h2><p>{historyDate ? `Выбрана дата: ${formatDate(historyDate)}` : total ? `Всего: ${total}` : "Данных пока нет"}</p></div><div className="actions inline-actions"><label>Найти дату<input type="date" value={historyDate} onChange={(event) => { setOffset(0); setHistoryDate(event.target.value); }} /></label>{historyDate && <button className="button secondary compact" onClick={() => { setOffset(0); setHistoryDate(""); }}>Показать все</button>}<button className="button secondary" onClick={demo} disabled={busy}>Добавить демо 30 дней</button><button className="button danger-outline" onClick={() => setConfirm({ mode: "all" })} disabled={!total && !historyDate}>Очистить всё</button></div></div>
      {days.length ? <div className="table-wrap"><table><thead><tr><th>Дата</th><th>День</th><th>Контекст</th><th>Всего</th><th>Пик</th><th>Действия</th></tr></thead><tbody>{days.map((item) => <tr key={item.date}><td>{formatDate(item.date)}</td><td>{weekdays[item.day_of_week]}</td><td>{dayLabels[item.context.day_type]} · {weatherLabels[item.context.weather]}</td><td>{formatNumber(item.total)}</td><td>{item.peak}</td><td><div className="row-actions"><button className="link-button" onClick={() => loadDay(item)}>Загрузить</button><button className="link-button danger-text" onClick={() => setConfirm({ mode: "day", date: item.date })}>Удалить</button></div></td></tr>)}</tbody></table></div> : <EmptyState title={historyDate ? "За выбранную дату данных нет" : "История пуста"} text={historyDate ? "Выберите другую дату или нажмите «Показать все»." : "Введите день вручную, импортируйте CSV или добавьте демоданные."} />}
      {total > limit && <div className="pagination"><button className="button secondary compact" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - limit))}>Назад</button><span>{offset + 1}–{Math.min(offset + limit, total)} из {total}</span><button className="button secondary compact" disabled={offset + limit >= total} onClick={() => setOffset(offset + limit)}>Далее</button></div>}
    </section>
    <ConfirmDialog open={!!confirm} title={confirm?.mode === "all" ? "Удалить все данные?" : "Удалить выбранный день?"} text={confirm?.mode === "all" ? "Будут удалены вся посещаемость и дневные контексты точки." : `Дата ${confirm?.date ? formatDate(confirm.date) : ""} будет удалена.`} strong={confirm?.mode === "all"} busy={busy} onCancel={() => setConfirm(null)} onConfirm={remove} />
  </div>;
}
function Kpi({ title, value }: { title: string; value: number }) { return <article className="kpi"><span>{title}</span><strong>{formatNumber(value)}</strong></article>; }

const parts = (value: string) => {
  const match = value.match(/^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/);
  return match ? { year: match[1], month: match[2], day: match[3], hour: match[4] ?? "00", minute: match[5] ?? "00" } : null;
};

export const formatDateTime = (value: string) => {
  const item = parts(value);
  return item ? `${item.day}.${item.month}.${item.year}, ${item.hour}:${item.minute}` : value;
};
export const formatDate = (value: string) => {
  const item = parts(value);
  return item ? `${item.day}.${item.month}.${item.year}` : value;
};
export const wallDate = (value: string) => value.slice(0, 10);
export const wallHour = (value: string) => parts(value)?.hour ?? "00";
export const formatChartTime = (value: string) => {
  const item = parts(value);
  return item ? `${item.day}.${item.month} ${Number(item.hour)}:00` : value;
};
export const formatNumber = (value: number, digits = 0) =>
  new Intl.NumberFormat("ru-RU", { maximumFractionDigits: digits }).format(value);
export const localIsoDate = (date: Date) => {
  const offset = date.getTimezoneOffset();
  return new Date(date.getTime() - offset * 60_000).toISOString().slice(0, 10);
};
export const addDays = (date: Date, count: number) => {
  const next = new Date(date);
  next.setDate(next.getDate() + count);
  return next;
};
export const addDaysToIso = (value: string, count: number) => {
  const [year, month, day] = wallDate(value).split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day + count)).toISOString().slice(0, 10);
};
export const dayStart = (value: string) => `${wallDate(value)}T00:00:00`;
export const dayEnd = (value: string) => `${wallDate(value)}T23:59:59`;
export const loadLabels = { low: "Низкая", normal: "Обычная", high: "Высокая", critical: "Критическая" } as const;

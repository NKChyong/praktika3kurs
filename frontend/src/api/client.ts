import axios, { AxiosError } from "axios";
import type {
  AnalyticsInsights, AnalyticsSummary, Attendance, AttendanceDay, AttendanceDaysPage,
  AuthCredentials, BusinessPoint, Dashboard, DayOverride, Evaluation, Forecast,
  HeatmapCell, ImportResult, ModelType, PointUpdate, StaffingDayPlan,
  StaffingRecommendation, User,
} from "../types/api";

const POINT_KEY = "dzmainor-point-id";
const authPaths = ["/auth/login", "/auth/register", "/auth/logout", "/auth/me"];
const unauthorizedListeners = new Set<() => void>();

export const http = axios.create({
  baseURL: "/api/v1",
  withCredentials: true,
  timeout: 30_000,
});

http.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    const url = error.config?.url ?? "";
    if (error.response?.status === 401 && !authPaths.some((path) => url.includes(path))) {
      localStorage.removeItem(POINT_KEY);
      unauthorizedListeners.forEach((listener) => listener());
    }
    return Promise.reject(error);
  },
);

export function subscribeUnauthorized(listener: () => void) {
  unauthorizedListeners.add(listener);
  return () => unauthorizedListeners.delete(listener);
}

export function clearStoredPoint() {
  localStorage.removeItem(POINT_KEY);
}

interface FieldError {
  field?: string;
  message?: string;
  loc?: Array<string | number>;
  msg?: string;
}

interface StructuredError {
  code?: string;
  message?: string;
  details?: FieldError[] | unknown;
}

interface ErrorPayload {
  error?: StructuredError;
  detail?: StructuredError | string | FieldError[];
  message?: string;
}

function fieldErrorMessage(item: FieldError): string {
  const field = item.field ?? item.loc?.filter((part) => part !== "body").join(".");
  const message = item.message ?? item.msg ?? "Ошибка проверки данных";
  return field ? `${field}: ${message}` : message;
}

function structuredMessage(value: StructuredError): string | undefined {
  if (!value.message) return undefined;
  if (!Array.isArray(value.details) || value.details.length === 0) return value.message;
  return `${value.message} ${value.details.map(fieldErrorMessage).join(" ")}`;
}

export function getErrorMessage(error: unknown): string {
  if (!axios.isAxiosError<ErrorPayload>(error)) {
    return error instanceof Error ? error.message : "Произошла неизвестная ошибка.";
  }
  const data = error.response?.data;
  const wrapped = data?.error ? structuredMessage(data.error) : undefined;
  if (wrapped) return wrapped;
  if (typeof data?.detail === "string") return data.detail;
  if (Array.isArray(data?.detail)) {
    return data.detail.map(fieldErrorMessage).join(" ");
  }
  const detailed = data?.detail ? structuredMessage(data.detail) : undefined;
  if (detailed) return detailed;
  if (data?.message) return data.message;
  if (error.code === "ECONNABORTED") return "Сервер не ответил за 30 секунд. Попробуйте ещё раз.";
  return error.response ? `Ошибка сервера (${error.response.status}).` : "Не удалось связаться с сервером.";
}

const pointPath = (pointId: number, suffix = "") => `/points/${pointId}${suffix}`;

export const api = {
  me: () => http.get<User>("/auth/me").then((r) => r.data),
  login: (credentials: AuthCredentials) => http.post<User>("/auth/login", credentials).then((r) => r.data),
  register: (credentials: AuthCredentials) => http.post<User>("/auth/register", credentials).then((r) => r.data),
  logout: () => http.post<void>("/auth/logout").then((r) => r.data),

  getPoints: () => http.get<BusinessPoint[]>("/points").then((r) => r.data),
  createPoint: (name: string) => http.post<BusinessPoint>("/points", { name }).then((r) => r.data),
  updatePoint: (id: number, data: PointUpdate) => http.patch<BusinessPoint>(pointPath(id), data).then((r) => r.data),
  getAttendance: (id: number, params?: Record<string, string | number>) =>
    http.get<Attendance[]>(pointPath(id, "/attendance"), { params }).then((r) => r.data),
  uploadAttendance: (id: number, file: File) => {
    const body = new FormData();
    body.append("file", file);
    return http.post<ImportResult>(pointPath(id, "/attendance/upload"), body).then((r) => r.data);
  },
  getAttendanceDays: (id: number, limit = 30, offset = 0, day?: string) =>
    http.get<AttendanceDaysPage>(pointPath(id, "/attendance/days"), {
      params: { limit, offset, day: day || undefined },
    }).then((r) => r.data),
  replaceAttendanceDay: (id: number, date: string, data: { day_type: string; weather: string; hours: Array<{ hour: number; visitors: number }> }) =>
    http.put<AttendanceDay>(pointPath(id, `/attendance/days/${date}`), data).then((r) => r.data),
  deleteAttendanceDay: (id: number, date: string) =>
    http.delete(pointPath(id, `/attendance/days/${date}`)).then((r) => r.data),
  clearAttendance: (id: number) =>
    http.delete(pointPath(id, "/attendance"), { params: { confirm: true } }).then((r) => r.data),
  createDemoAttendance: (id: number) => http.post(pointPath(id, "/attendance/demo")).then((r) => r.data),
  runForecast: (id: number, start_date: string, horizon_days: number, model_type: ModelType, day_overrides: DayOverride[]) =>
    http.post<Forecast[]>(pointPath(id, "/forecasts"), { start_date, horizon_days, model_type, day_overrides }).then((r) => r.data),
  getForecasts: (id: number, params?: Record<string, string | number>) =>
    http.get<Forecast[]>(pointPath(id, "/forecasts"), { params }).then((r) => r.data),
  evaluate: (id: number, model_type: ModelType) =>
    http.post<Evaluation>(pointPath(id, "/evaluation"), { model_type }).then((r) => r.data),
  getSummary: (id: number) => http.get<AnalyticsSummary>(pointPath(id, "/analytics/summary")).then((r) => r.data),
  getHeatmap: (id: number) => http.get<HeatmapCell[]>(pointPath(id, "/analytics/heatmap")).then((r) => r.data),
  getInsights: (id: number) => http.get<AnalyticsInsights>(pointPath(id, "/analytics/insights")).then((r) => r.data),
  getDashboard: (id: number, date: string) =>
    http.get<Dashboard>(pointPath(id, "/dashboard"), { params: { date } }).then((r) => r.data),
  getStaffing: (id: number, date_from: string, date_to: string, active_only: boolean, model_type: ModelType) =>
    http.get<StaffingRecommendation[]>(pointPath(id, "/staffing/recommendations"), { params: { date_from, date_to, active_only, model_type } }).then((r) => r.data),
  getStaffingDayPlan: (id: number, date: string, model_type: ModelType) =>
    http.get<StaffingDayPlan>(pointPath(id, "/staffing/day-plan"), { params: { date, model_type } }).then((r) => r.data),
};

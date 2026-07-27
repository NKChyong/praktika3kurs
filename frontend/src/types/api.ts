export type ModelType = "baseline" | "calendar_adjusted";
export type DayType = "auto" | "weekday" | "weekend" | "event";
export type WeatherType = "normal" | "rain" | "hot";
export type MapeStatus = "good" | "warning" | "critical" | null;
export type LoadLevel = "low" | "normal" | "high" | "critical";

export interface User {
  id: number;
  login: string;
  is_active: boolean;
  created_at: string;
}

export interface AuthCredentials {
  login: string;
  password: string;
}

export interface BusinessPoint {
  id: number;
  name: string;
  timezone: string;
  visitors_per_employee: number;
  minimum_staff: number;
  rain_coefficient: number;
  hot_coefficient: number;
  event_coefficient: number;
  created_at: string;
  updated_at: string;
}

export type PointUpdate = Partial<Pick<BusinessPoint,
  "name" | "timezone" | "visitors_per_employee" | "minimum_staff" |
  "rain_coefficient" | "hot_coefficient" | "event_coefficient">>;

export interface Attendance { id: number; hour_start: string; visitors: number }
export interface AttendanceHour { hour: number; visitors: number }
export interface AttendanceDay {
  date: string;
  day_of_week: number;
  total: number;
  peak: number;
  context: { day_type: DayType; weather: WeatherType; source: "csv" | "manual" | "demo" | "forecast" };
  hours: AttendanceHour[];
}
export interface AttendanceDaysPage { items: AttendanceDay[]; total: number; limit: number; offset: number }
export interface ImportResult {
  batch_id: number; status: string; filename: string; total_rows: number;
  accepted_rows: number; rejected_rows: number; aggregated_rows: number;
  date_from: string | null; date_to: string | null; errors: string[];
  preview: Array<{ hour_start: string; visitors: number }>;
}

export interface DayOverride { date: string; day_type: DayType; weather: WeatherType }
export interface Forecast {
  id: number; forecast_for: string; predicted_visitors: number; model_type: string;
  base_value: number; month_coefficient: number; trend_coefficient: number;
  holiday_coefficient: number; weekend_coefficient: number; weather_coefficient: number;
  event_coefficient: number; is_weekend: boolean; is_holiday: boolean;
}
export interface AnalyticsSummary {
  total_records: number; total_visitors: number; average_visitors: number | null;
  maximum_visitors: number | null; busiest_day: string | null; busiest_hour: number | null;
  date_from: string | null; date_to: string | null; latest_mape: number | null;
}
export interface EvaluationDetail { hour_start: string; actual: number; predicted: number; absolute_error: number }
export interface Evaluation {
  id: number; model_type: string; mape: number | null; mae: number; rmse: number;
  evaluated_rows: number; excluded_zero_rows: number; mape_coverage_percent: number;
  train_start: string; train_end: string; test_start: string; test_end: string;
  details: EvaluationDetail[]; largest_errors: EvaluationDetail[];
  errors_by_hour: Array<{ hour: number; mae: number }>;
}
export interface HeatmapCell { day_of_week: number; hour: number; average_visitors: number }
export interface AnalyticsInsights {
  days_count: number; average_visitors_per_day: number; overload_hours_percent: number;
  latest_mape: number | null; latest_mape_status: MapeStatus;
  top_hours: Array<{ hour: number; average_visitors: number; maximum_visitors: number; load_level: "low" | "normal" | "high" }>;
}
export interface Recommendation { type: string; title: string; message?: string; hours?: number[] }
export interface Dashboard {
  date: string; daily_total: number; daily_peak: number; latest_mape: number | null;
  latest_mape_status: MapeStatus; staff_person_hours: number | null;
  hourly: Array<{ hour: number; actual: number | null; forecast: number | null }>;
  weekday_averages: Array<{ day_of_week: number; average_daily_total: number }>;
  recommendations: Recommendation[];
}
export interface StaffingRecommendation {
  forecast_for: string; predicted_visitors: number; is_active: boolean;
  load_category: LoadLevel; recommended_staff: number;
}
export interface StaffingDayPlan {
  date: string; model_type: string; total_visitors: number; person_hours: number;
  flat_person_hours: number; savings_person_hours: number; savings_percent: number;
  average_utilization_percent: number;
  hourly: Array<StaffingRecommendation & { hour: number; utilization_percent: number; action: "strengthen" | "reduce" | "standard" }>;
  chart: Array<{ hour: number; visitors: number; staff: number; flat_staff: number }>;
  recommendations: Recommendation[];
}

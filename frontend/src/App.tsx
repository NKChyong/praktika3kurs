import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from "react-router";
import { AuthProvider, useAuth } from "./components/AuthContext";
import { Layout, LoadingState } from "./components/Layout";
import { PointProvider } from "./components/PointContext";

const AnalyticsPage = lazy(() => import("./pages/AnalyticsPage").then((module) => ({ default: module.AnalyticsPage })));
const DataUploadPage = lazy(() => import("./pages/DataUploadPage").then((module) => ({ default: module.DataUploadPage })));
const OverviewPage = lazy(() => import("./pages/OverviewPage").then((module) => ({ default: module.OverviewPage })));
const StaffingPage = lazy(() => import("./pages/StaffingPage").then((module) => ({ default: module.StaffingPage })));
const LoginPage = lazy(() => import("./pages/LoginPage").then((module) => ({ default: module.LoginPage })));
const RegisterPage = lazy(() => import("./pages/RegisterPage").then((module) => ({ default: module.RegisterPage })));

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Suspense fallback={<LoadingState fullPage />}>
          <Routes>
            <Route element={<GuestRoute />}>
              <Route path="/login" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />
            </Route>
            <Route element={<ProtectedRoute />}>
              <Route element={<PointProvider><Layout /></PointProvider>}>
                <Route path="/" element={<OverviewPage />} />
                <Route path="/upload" element={<DataUploadPage />} />
                <Route path="/analytics" element={<AnalyticsPage />} />
                <Route path="/staffing" element={<StaffingPage />} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Route>
            </Route>
          </Routes>
        </Suspense>
      </AuthProvider>
    </BrowserRouter>
  );
}

function ProtectedRoute() {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <LoadingState text="Проверка сессии…" fullPage />;
  return user ? <Outlet /> : <Navigate to="/login" replace state={{ from: `${location.pathname}${location.search}` }} />;
}

function GuestRoute() {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <LoadingState text="Проверка сессии…" fullPage />;
  const requested = (location.state as { from?: unknown } | null)?.from;
  const destination = typeof requested === "string" && requested.startsWith("/") && !requested.startsWith("//")
    ? requested
    : "/";
  return user ? <Navigate to={destination} replace /> : <Outlet />;
}

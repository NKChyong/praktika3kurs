import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, getErrorMessage } from "../api/client";
import type { BusinessPoint } from "../types/api";
import { useAuth } from "./AuthContext";

const STORAGE_KEY = "dzmainor-point-id";
interface PointValue {
  points: BusinessPoint[]; currentPoint: BusinessPoint | null; loading: boolean; error: string;
  selectPoint: (id: number) => void; createPoint: (name: string) => Promise<void>;
  replacePoint: (point: BusinessPoint) => void;
}
const PointContext = createContext<PointValue | null>(null);

export function PointProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [points, setPoints] = useState<BusinessPoint[]>([]);
  const [currentPoint, setCurrentPoint] = useState<BusinessPoint | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setPoints([]); setCurrentPoint(null); setLoading(true); setError("");
    api.getPoints().then((items) => {
      if (!active) return;
      setPoints(items);
      const stored = Number(localStorage.getItem(STORAGE_KEY));
      const selected = items.find((item) => item.id === stored) ?? items[0] ?? null;
      setCurrentPoint(selected);
      if (selected) localStorage.setItem(STORAGE_KEY, String(selected.id));
      else localStorage.removeItem(STORAGE_KEY);
    }).catch((requestError) => { if (active) setError(getErrorMessage(requestError)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [user?.id]);

  const selectPoint = useCallback((id: number) => {
    const selected = points.find((point) => point.id === id) ?? null;
    setCurrentPoint(selected);
    if (selected) localStorage.setItem(STORAGE_KEY, String(selected.id));
  }, [points]);
  const createPoint = useCallback(async (name: string) => {
    const point = await api.createPoint(name);
    setPoints((items) => [...items, point]); setCurrentPoint(point);
    localStorage.setItem(STORAGE_KEY, String(point.id));
  }, []);
  const replacePoint = useCallback((point: BusinessPoint) => {
    setPoints((items) => items.map((item) => item.id === point.id ? point : item));
    setCurrentPoint((item) => item?.id === point.id ? point : item);
  }, []);
  const value = useMemo(() => ({ points, currentPoint, loading, error, selectPoint, createPoint, replacePoint }),
    [points, currentPoint, loading, error, selectPoint, createPoint, replacePoint]);
  return <PointContext.Provider value={value}>{children}</PointContext.Provider>;
}

export function usePoint() {
  const context = useContext(PointContext);
  if (!context) throw new Error("usePoint должен использоваться внутри PointProvider");
  return context;
}

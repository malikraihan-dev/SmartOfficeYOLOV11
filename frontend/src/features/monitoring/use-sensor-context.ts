"use client";
import { usePoll } from "@/lib/use-poll";
import type { SensorDataset } from "@/lib/types";

type Thresholds = { co2_moderate: number; co2_high: number; temp_moderate: number; temp_high: number };
export type Level = 0 | 1 | 2;

/**
 * Context for the KPI cards: the operator thresholds and the last 12 stored readings.
 * Read-only GETs on endpoints the page already uses; a failed request only hides the
 * tone and sparkline, it never changes the readings shown.
 */
export function useSensorContext(paused: boolean) {
  const insights = usePoll<{ thresholds: Thresholds }>("/api/sensors/insights", 60000, paused);
  const history = usePoll<SensorDataset>("/api/sensors/dataset?limit=12", 30000, paused);
  const thresholds = insights.error ? null : insights.data?.thresholds ?? null;
  const rows = history.error ? [] : [...(history.data?.rows ?? [])].reverse();
  const series = (key: "co2_ppm" | "temperature_c" | "humidity_percent") =>
    rows.map(row => row[key]).filter((value): value is number => typeof value === "number" && Number.isFinite(value));
  /** 0 Normal, 1 Sedang, 2 Bahaya; null when there is no trustworthy reading or no thresholds. */
  const level = (metric: "co2" | "temp", value: number | null | undefined): Level | null => {
    if (!thresholds || value == null || !Number.isFinite(value)) return null;
    const [moderate, high] = metric === "co2" ? [thresholds.co2_moderate, thresholds.co2_high] : [thresholds.temp_moderate, thresholds.temp_high];
    return value >= high ? 2 : value >= moderate ? 1 : 0;
  };
  return { level, trend: { co2: series("co2_ppm"), temp: series("temperature_c"), humidity: series("humidity_percent") } };
}

"use client";

import { useState } from "react";
import { Activity, ArrowRight, RefreshCw } from "lucide-react";
import Link from "next/link";
import { Badge } from "@/components/ui";
import { TrendChart } from "@/components/trend-chart";
import { usePoll } from "@/lib/use-poll";
import type { SensorDataset, SensorStatus } from "@/lib/types";
import { number, sensorState } from "@/lib/api";

const periods = [
  { value: "", label: "12 terbaru" }, { value: "1h", label: "1 jam" },
  { value: "24h", label: "24 jam" }, { value: "7d", label: "7 hari" },
];

export function LiveTelemetry({ status, statusError, paused, datasetLink = false }: {
  status: SensorStatus | null; statusError: string | null; paused: boolean; datasetLink?: boolean;
}) {
  const [period, setPeriod] = useState("");
  const [metric, setMetric] = useState<"co2_ppm" | "temperature_c">("co2_ppm");
  const query = period ? `limit=200&period=${period}` : "limit=12";
  const { data, error, refresh, loading } = usePoll<SensorDataset>(`/api/sensors/dataset?${query}`, 10000, paused);
  const rows = [...(data?.rows ?? [])].reverse();
  const values = rows.map(row => row[metric]);
  const source = paused ? "DIJEDA" : sensorState(status, !!status && !statusError);
  const unit = metric === "co2_ppm" ? "ppm" : "°C";
  const time = (value: string | undefined) => value ? new Date(value).toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit" }) : "--";

  return <section className="live-telemetry telemetry-compact" aria-labelledby="live-telemetry-title">
    <header className="compact-panel-heading">
      <div><span className="saas-kicker"><Activity size={15} aria-hidden="true" /> SENSOR SCD40</span>
        <h2 id="live-telemetry-title">Riwayat kondisi ruang</h2></div>
      <Badge tone={source === "LIVE" ? "green" : "amber"}>{source}</Badge>
    </header>
    <div className="live-chart-card">
      <div className="live-chart-header">
        <h3>{metric === "co2_ppm" ? "Karbon dioksida" : "Suhu ruangan"}</h3>
        <div className="preview-tabs" role="group" aria-label="Metrik grafik sensor">
          <button type="button" aria-pressed={metric === "co2_ppm"} onClick={() => setMetric("co2_ppm")}>CO₂</button>
          <button type="button" aria-pressed={metric === "temperature_c"} onClick={() => setMetric("temperature_c")}>Suhu</button>
        </div>
      </div>
      <div className="live-chart-value">{values.length ? number(values.at(-1), metric === "co2_ppm" ? 0 : 1) : "--"}<span>{unit}</span>
        <small>{error ? "Gagal memperbarui riwayat" : rows.length ? `${rows.length} pembacaan tersimpan` : loading ? "Memuat riwayat…" : "Belum ada riwayat asli"}</small>
      </div>
      <TrendChart values={values} label={metric === "co2_ppm" ? "Riwayat CO₂" : "Riwayat suhu"} unit={unit} start={time(rows[0]?.timestamp)} end={time(rows.at(-1)?.timestamp)} />
      <div className="period-filter">
        <strong id="sensor-period-label">Periode grafik</strong>
        <div className="choice-pills" role="group" aria-labelledby="sensor-period-label">
          {periods.map(option => <button type="button" key={option.value} aria-pressed={period === option.value}
            disabled={paused} onClick={() => setPeriod(option.value)}>{option.label}</button>)}
        </div>
      </div>
      <div className="live-chart-footer">
        {datasetLink ? <Link href="/datasets/sensors">Buka dataset sensor <ArrowRight size={14} aria-hidden="true" /></Link>
          : <span>{period ? "Hingga 200 bacaan terakhir." : "12 bacaan terakhir."}</span>}
        <button type="button" aria-label="Perbarui grafik sensor" disabled={loading || paused} onClick={refresh}><RefreshCw size={14} aria-hidden="true" /></button>
      </div>
    </div>
  </section>;
}

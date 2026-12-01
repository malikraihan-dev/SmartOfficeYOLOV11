"use client";

import { useState, type ReactNode } from "react";
import { Activity, Clock3 } from "lucide-react";
import { Badge, ConnectionNotice, LoadingState, Panel } from "@/components/ui";
import { number, postJSON, timestamp } from "@/lib/api";
import { usePoll } from "@/lib/use-poll";
import { RoomHistory } from "./room-history";

const metrics = {
  co2_ppm: { label: "CO₂", unit: "ppm", digits: 0 },
  temperature_c: { label: "Suhu", unit: "°C", digits: 1 },
  humidity_percent: { label: "Kelembapan", unit: "%", digits: 1 },
} as const;
type Metric = keyof typeof metrics;
type Reading = Record<Metric, number>;
type Thresholds = { co2_moderate: number; co2_high: number; temp_moderate: number; temp_high: number };
type Level = 0 | 1 | 2;
type Insights = {
  latest: (Reading & { timestamp: string }) | null;
  summary: { count: number } & Record<Metric, number | null> & Record<`${Metric}_at`, string | null>;
  thresholds: Thresholds;
  sensor: "live" | "stale" | "waiting";
  occupancy: { people: number; recent_entries: number } | null;
  forecast: { values: Reading; level: Level; horizon_minutes: number } | null;
  observed: Level | null;
  pending_high: boolean;
  samples: number;
};

const keys = Object.keys(metrics) as Metric[];
const labels = ["Normal", "Sedang", "Bahaya"] as const;
const tones = ["green", "amber", "red"] as const;

export function RoomInsights({ paused, admin = false, history }: { paused: boolean; admin?: boolean; history: ReactNode }) {
  const { data, error, loading, refresh } = usePoll<Insights>("/api/sensors/insights", 15000, paused);
  const exceeded = data?.latest && data.sensor === "live" ? [
    data.latest.co2_ppm >= data.thresholds.co2_moderate ? `CO₂ ${number(data.latest.co2_ppm)} ppm` : "",
    data.latest.temperature_c >= data.thresholds.temp_moderate ? `Suhu ${number(data.latest.temperature_c, 1)} °C` : "",
  ].filter(Boolean) : [];

  return <div className="room-insights">
    <ConnectionNotice error={error} retry={refresh} />
    <div className="room-analysis-grid">
      <Panel title="Prediction Ruang" description="Tren 30 menit dengan perkiraan 15 menit ke depan." className="prediction-panel">
        {!data && loading && !error && <LoadingState />}
        {data && <>
        <div className="insights-status">
          <div>
            <h3><Activity size={18} aria-hidden="true" /> Kondisi terukur</h3>
            {error || paused ? <Badge>{paused ? "Pembaruan dijeda" : "Data terakhir"}</Badge>
              : data.observed !== null ? <Badge tone={tones[data.observed]}>{labels[data.observed]}</Badge>
              : <Badge tone="amber">{data.sensor === "stale" ? "Sensor belum mengirim data baru" : "Menunggu pembacaan sensor"}</Badge>}
            {!paused && !error && exceeded.length > 0 && <p>{exceeded.join(" · ")} mencapai ambang peringatan.</p>}
            {!paused && !error && data.pending_high && <p>Pembacaan tinggi terdeteksi. Level Bahaya terukur menunggu tiga kelompok pembacaan per menit berturut-turut.</p>}
          </div>
          <div>
            <h3><Clock3 size={18} aria-hidden="true" /> Perkiraan {data.forecast?.horizon_minutes ?? 15} menit</h3>
            {!paused && !error && data.forecast ? <><Badge tone={tones[data.forecast.level]}>Perkiraan {labels[data.forecast.level]}</Badge>
              <p>Tren linier dari {data.samples} kelompok pembacaan per menit. Gunakan pengukuran berikutnya untuk mengonfirmasi.</p></>
              : <p>{paused || error ? "Perkiraan menunggu pembaruan." : "Perlu sedikitnya enam kelompok pembacaan per menit yang baru dan cukup berurutan."}</p>}
          </div>
        </div>
        <p className="insights-context">Ambang operasional Sedang dan Bahaya adalah {number(data.thresholds.co2_moderate)} / {number(data.thresholds.co2_high)} ppm untuk CO₂ dan {number(data.thresholds.temp_moderate, 1)} / {number(data.thresholds.temp_high, 1)} °C untuk suhu.</p>
        {!paused && !error && <RoomContext data={data} admin={admin} />}
        {admin && <ThresholdForm thresholds={data.thresholds} onSaved={refresh} />}
        </>}
      </Panel>
      {history}
    </div>
    <RoomHistory paused={paused} admin={admin} />
    {data &&
      <Panel title="Ringkasan 24 jam" description={data.latest ? `Pembacaan terakhir ${timestamp(data.latest.timestamp, true)} · ${number(data.summary.count)} bacaan dalam 24 jam` : "Menunggu data sensor tersimpan."}>
        <dl className="insights-metrics">
          {keys.map(key => {
            const { label, unit, digits } = metrics[key];
            return <div key={key}>
              <dt>{label}</dt>
              <dd>Terakhir <strong>{number(data.latest?.[key], digits)} {data.latest && unit}</strong></dd>
              <dd>Puncak 24 jam <strong>{number(data.summary[key], digits)} {data.summary[key] != null && unit}</strong></dd>
              {data.summary[`${key}_at`] && <dd>{timestamp(data.summary[`${key}_at`], true)}</dd>}
              {!paused && !error && data.forecast && <dd>Perkiraan <strong>{number(data.forecast.values[key], digits)} {unit}</strong></dd>}
            </div>;
          })}
        </dl>
      </Panel>
    }
    </div>;
}

function RoomContext({ data, admin }: { data: Insights; admin: boolean }) {
  if (!data.latest || data.sensor !== "live") return null;
  const forecast = data.forecast?.values;
  const rising = forecast && (forecast.co2_ppm > data.latest.co2_ppm + 25 || forecast.temperature_c > data.latest.temperature_c + .4);
  return <div className="insights-context">
    {admin && data.occupancy && <p>Kamera mendeteksi {data.occupancy.people} orang. Ada {data.occupancy.recent_entries} kejadian masuk zona dalam 5 menit terakhir.</p>}
    {rising && <p>{data.occupancy && (data.occupancy.people > 0 || data.occupancy.recent_entries > 0)
      ? "Okupansi dapat berkaitan dengan kenaikan CO₂ atau suhu. Periksa juga kondisi ventilasi di ruangan."
      : "Tren menunjukkan CO₂ atau suhu naik. Kondisi aliran udara perlu diperiksa di ruangan."}</p>}
  </div>;
}

const thresholdFields = {
  co2_moderate: "CO₂ Sedang (ppm)", co2_high: "CO₂ Bahaya (ppm)",
  temp_moderate: "Suhu Sedang (°C)", temp_high: "Suhu Bahaya (°C)",
};

function ThresholdForm({ thresholds, onSaved }: { thresholds: Thresholds; onSaved: () => void }) {
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  return <details className="insights-thresholds">
    <summary>Atur ambang peringatan</summary>
    <form key={JSON.stringify(thresholds)} onSubmit={async event => {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(event.currentTarget));
      setSaving(true); setError(""); setFeedback("");
      try {
        await postJSON("/api/sensors/thresholds", values);
        setFeedback("Ambang peringatan disimpan."); onSaved();
      } catch (cause) { setError(cause instanceof Error ? cause.message : "Ambang belum dapat disimpan."); }
      finally { setSaving(false); }
    }}>
      <div>{Object.entries(thresholdFields).map(([key, label]) => <label key={key}>{label}<input name={key} type="number" step="any" required defaultValue={thresholds[key as keyof Thresholds]} /></label>)}</div>
      <button className="button" disabled={saving}>{saving ? "Menyimpan…" : "Simpan ambang"}</button>
      {error && <p role="alert" className="account-error account-notice">{error}</p>}
      {feedback && <p role="status">{feedback}</p>}
    </form>
  </details>;
}

"use client";

import { Badge, ConnectionNotice, LoadingState, Panel } from "@/components/ui";
import { number, timestamp } from "@/lib/api";
import { usePoll } from "@/lib/use-poll";

type ActivityBucket = {
  at: number; co2_ppm: number | null; temperature_c: number | null; people: number | null; entries: number | null;
};
type History = {
  checked_at: number;
  ingest: { state: "live" | "stale" | "waiting"; last_seen: number | null; transport: string | null; gap_seconds: number | null; mqtt: string | null };
  warnings: { started_at: number; ended_at: number | null; level: 1 | 2; end_reason: "normal" | "changed" | "gap" | null }[];
  activity: ActivityBucket[] | null;
};

const date = (seconds: number) => new Date(seconds * 1000).toISOString();
const time = (seconds: number) => new Date(seconds * 1000).toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit" });

export function RoomHistory({ paused, admin }: { paused: boolean; admin: boolean }) {
  const { data, loading, error, refresh } = usePoll<History>("/api/sensors/history", 15000, paused);
  if (!data) return <>
    <ConnectionNotice error={error} retry={refresh} />
    {loading && !error && <LoadingState />}
  </>;
  return <>
    <ConnectionNotice error={error} retry={refresh} />
    <div className="room-operations">
      <Diagnostics ingest={data.ingest} paused={paused} error={!!error} />
      <Warnings warnings={data.warnings} checkedAt={data.checked_at} />
    </div>
    {admin && data.activity && <ActivityTimeline rows={data.activity} />}
  </>;
}

function Diagnostics({ ingest, paused, error }: { ingest: History["ingest"]; paused: boolean; error: boolean }) {
  return <Panel title="Diagnostik sensor" className="operations-panel" action={
    <Badge tone={!paused && !error && ingest.state === "live" ? "green" : "amber"}>
      {paused || error ? "Data terakhir" : ingest.state === "live" ? "Terhubung" : ingest.state === "stale" ? "Bacaan terlambat" : "Menunggu data"}
    </Badge>
  }>
    <dl className="diagnostics-grid">
      <div><dt>Jalur terakhir</dt><dd>{ingest.transport ?? "Menunggu kiriman"}</dd></div>
      <div><dt>Kiriman terakhir</dt><dd>{ingest.last_seen === null ? "Belum tercatat" : timestamp(date(ingest.last_seen), true)}</dd></div>
      <div><dt>Jeda antarbacaan</dt><dd>{ingest.gap_seconds === null ? "Perlu dua kiriman" : `${number(ingest.gap_seconds, 1)} dtk`}</dd></div>
    </dl>
    {ingest.mqtt && <p className="muted sensor-connection-note">{ingest.mqtt}</p>}
  </Panel>;
}

function Warnings({ warnings, checkedAt }: { warnings: History["warnings"]; checkedAt: number }) {
  const reasonLabels = { normal: "Kembali normal", changed: "Level berubah", gap: "Kiriman terhenti" };
  return <Panel title="Riwayat peringatan" className="operations-panel">
    {warnings.length === 0 ? <p className="muted">Peringatan Sedang dan Bahaya akan tercatat saat terukur.</p> :
      <ol className="warning-history">
        {warnings.map(warning => {
          const minutes = Math.max(0, ((warning.ended_at ?? checkedAt) - warning.started_at) / 60);
          return <li key={warning.started_at}>
            <Badge tone={warning.level === 2 ? "red" : "amber"}>{warning.level === 2 ? "Bahaya" : "Sedang"}</Badge>
            <div><strong>{timestamp(date(warning.started_at), true)}</strong><small>
              {warning.end_reason ? reasonLabels[warning.end_reason] : "Sedang berlangsung"} · {minutes < 1 ? "< 1 menit" : `${number(minutes, 1)} menit`}
            </small></div>
          </li>;
        })}
      </ol>}
  </Panel>;
}

function ActivityTimeline({ rows }: { rows: ActivityBucket[] }) {
  const times = rows.map(row => row.at);
  const tracks = [
    { key: "co2_ppm", label: "CO₂", unit: "ppm" }, { key: "temperature_c", label: "Suhu", unit: "°C" },
    { key: "people", label: "Rerata orang", unit: "orang" }, { key: "entries", label: "Masuk zona", unit: "kejadian" },
  ] as const;
  return <Panel title="Garis waktu aktivitas ruangan" description="CO₂, suhu, dan aktivitas kamera sejajar pada interval lima menit." className="operations-panel">
    {rows.some(row => tracks.some(track => row[track.key] !== null)) ? <div className="activity-timeline">
      {tracks.map(track => <section key={track.key}>
        <h3>{track.label}</h3>
        <AlignedChart label={track.label} unit={track.unit} times={times}
          series={[{ label: track.label, style: "measured", values: rows.map(row => row[track.key]) }]} />
      </section>)}
    </div> : <p className="muted">Belum ada pembacaan atau aktivitas yang tercatat dalam dua jam terakhir.</p>}
  </Panel>;
}

type Series = { label: string; style: "measured"; values: (number | null)[] };

function AlignedChart({ label, unit, times, series }: { label: string; unit: string; times: number[]; series: Series[] }) {
  const values = series.flatMap(item => item.values.filter((value): value is number => value !== null));
  if (!values.length) return <p className="chart-no-data">Belum ada data pada rentang ini.</p>;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const spread = max - min || 1;
  const duration = Math.max(times.at(-1)! - times[0], 1);
  const x = (index: number) => 48 + (times[index] - times[0]) * 524 / duration;
  const y = (value: number) => max === min ? 56 : 90 - (value - min) * 68 / spread;
  return <svg className="aligned-chart" viewBox="0 0 600 119" role="img" aria-label={`${label}, ${unit}, ${time(times[0])} hingga ${time(times.at(-1)!)}`}>
    <line className="aligned-guide" x1="48" x2="572" y1="22" y2="22" />
    <line className="aligned-guide" x1="48" x2="572" y1="90" y2="90" />
    <text x="1" y={max === min ? 60 : 26}>{number(max, 1)}</text>
    {max !== min && <text x="1" y="94">{number(min, 1)}</text>}
    <text x="48" y="112">{time(times[0])}</text>
    {times.length > 1 && <text x="572" y="112" textAnchor="end">{time(times.at(-1)!)}</text>}
    {series.map(item => {
      const path = item.values.map((value, index) => value === null ? "" :
        `${index === 0 || item.values[index - 1] === null || times[index] - times[index - 1] > 300 ? "M" : "L"}${x(index)},${y(value)}`).join(" ");
      return <g key={item.label} className={`aligned-${item.style}`}>
        <path d={path} fill="none" />
        {item.values.map((value, index) => value === null ? null : <circle key={index} cx={x(index)} cy={y(value)} r="3">
          <title>{item.label} · {time(times[index])} · {number(value, 1)} {unit}</title>
        </circle>)}
      </g>;
    })}
  </svg>;
}

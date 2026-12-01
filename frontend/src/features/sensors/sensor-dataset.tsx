"use client";
import Link from "next/link";
import { useState } from "react";
import NumberFlow from "@number-flow/react";
import { ArrowRight, ChevronDown, Database, FileCheck2, FlaskConical, RefreshCw } from "lucide-react";
import { Badge, ConnectionNotice, DownloadLink, EmptyState, LoadingState, PageHeader, Panel } from "@/components/ui";
import { TrendChart } from "@/components/trend-chart";
import { usePoll } from "@/lib/use-poll";
import { number, timestamp } from "@/lib/api";
import type { SensorDataset, SensorRow } from "@/lib/types";

const TABLE_STEP = 12;
// The backend caps one request at 200 rows; the chart and the table share that one poll.
const CHART_LIMIT = 200;
const presets = [
  { id: "today", label: "Hari ini", days: 0 },
  { id: "7d", label: "7 hari", days: 6 },
  { id: "30d", label: "30 hari", days: 29 },
] as const;
const chartMetrics = {
  co2_ppm: { label: "CO₂", title: "Karbon dioksida", unit: "ppm", digits: 0 },
  temperature_c: { label: "Suhu", title: "Suhu ruangan", unit: "°C", digits: 1 },
  humidity_percent: { label: "Kelembapan", title: "Kelembapan", unit: "%", digits: 1 },
} as const;
type ChartMetric = keyof typeof chartMetrics;

export function SensorDatasetPage() {
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [query, setQuery] = useState("");
  const [preset, setPreset] = useState<string | null>(null);
  const [shown, setShown] = useState(TABLE_STEP);
  const { data, error, loading, updatedAt, refresh } = usePoll<SensorDataset>(`/api/sensors/dataset?limit=${CHART_LIMIT}${query}`, 10000);
  const hasRows = !!data?.total_rows;
  const rows = data?.rows ?? [];
  // Same conversion as before: local midnight of "from", and the day after "to", sent as ISO.
  const apply = (fromDay: string, toDay: string) => {
    const params = new URLSearchParams();
    if (fromDay) params.set("from", new Date(`${fromDay}T00:00:00`).toISOString());
    if (toDay) { const end = new Date(`${toDay}T00:00:00`); end.setDate(end.getDate() + 1); params.set("to", end.toISOString()); }
    setQuery(params.size ? `&${params}` : "");
    setShown(TABLE_STEP);
  };
  const choose = (option: typeof presets[number]) => {
    const start = new Date();
    start.setDate(start.getDate() - option.days);
    const fromDay = localDay(start), toDay = localDay(new Date());
    setFrom(fromDay); setTo(toDay); setPreset(option.id); apply(fromDay, toDay);
  };
  const reset = () => { setFrom(""); setTo(""); setPreset(null); setQuery(""); setShown(TABLE_STEP); };
  const visible = rows.slice(0, shown);
  return <>
    <PageHeader icon={<Database size={21} />} title="Dataset sensor" description="Kelola riwayat SCD40, ekspor pembacaan, dan siapkan data training."><button className="button secondary" onClick={refresh} disabled={loading}><RefreshCw size={16} aria-hidden="true" />{loading ? "Memperbarui…" : "Perbarui data"}</button></PageHeader>
    <ConnectionNotice error={error} retry={refresh} />
    <form className="date-filter" onSubmit={event => { event.preventDefault(); setPreset(null); apply(from, to); }}>
      <div className="choice-pills date-presets" role="group" aria-label="Periode cepat"><strong>Periode cepat</strong>
        {presets.map(option => <button key={option.id} type="button" aria-pressed={preset === option.id} onClick={() => choose(option)}>{option.label}</button>)}
      </div>
      <div><label htmlFor="sensor-from">Dari tanggal</label><input id="sensor-from" type="date" value={from} max={to || undefined} onChange={event => { setFrom(event.target.value); setPreset(null); }} /></div>
      <div><label htmlFor="sensor-to">Sampai tanggal</label><input id="sensor-to" type="date" value={to} min={from || undefined} onChange={event => { setTo(event.target.value); setPreset(null); }} /></div>
      <button className="button secondary">Terapkan tanggal</button>
      <button type="button" className="button secondary" onClick={reset}>Reset tanggal</button>
      <p role="status">{query ? "Filter tanggal aktif. Ringkasan, grafik, tabel dan CSV mengikuti filter." : "Menampilkan seluruh periode."} Tanggal mengikuti zona waktu browser.</p>
    </form>
    <DatasetSummary data={data} />
    <div className="dataset-layout"><div className="stack">
      <SensorTrend rows={rows} loading={loading && !data} filtered={!!query} />
      <Panel title="Dataset sensor SCD40" description="Data asli tersimpan · bukan indikator perangkat online" action={<Badge tone={hasRows ? "green" : "neutral"}>{hasRows ? "RIWAYAT TERSEDIA" : "BELUM ADA DATA"}</Badge>}>
        <div className="download-block"><span className="file-icon"><FileCheck2 size={25} aria-hidden="true" /></span><div><h3>Riwayat sensor, satu file CSV.</h3><p>Waktu UTC, CO₂ (ppm), suhu (°C), kelembapan (%) dan sumber. Ekspor mencakup seluruh baris dalam filter aktif, bukan hanya baris yang tampil di tabel.</p></div></div>
        <div className="button-row">{hasRows && !error && !loading ? <DownloadLink href={`/api/sensors/export${query ? `?${query.slice(1)}` : ""}`} secondary={false}>Unduh CSV asli</DownloadLink> : <button className="button" disabled>Unduh CSV asli</button>}<DownloadLink href="/api/sensors/assets/dummy">Unduh CSV dummy · 30 hari</DownloadLink></div><p className="subtle-note">Dummy memiliki label synthetic dan hanya untuk latihan. Data simulasi tidak dicampur ke riwayat sensor asli.</p>
      </Panel>
      <Panel title={`${visible.length || TABLE_STEP} pembacaan terbaru`} description={updatedAt ? `Diperiksa ${timestamp(updatedAt, true)}` : "Mengambil riwayat dari server"} action={<span className="table-label">Terbaru dahulu</span>}>
        {loading && !data ? <LoadingState /> : rows.length ? <>
          <div className="table-scroll" role="region" aria-label="Pembacaan sensor terbaru, dapat digeser horizontal" tabIndex={0}><table className="sensor-table"><caption className="sr-only">{visible.length} pembacaan sensor terbaru. Waktu ditampilkan dalam zona waktu browser.</caption><thead><tr><th scope="col">Waktu pengamatan</th><th scope="col" className="num">CO₂ <span>ppm</span></th><th scope="col" className="num">Suhu <span>°C</span></th><th scope="col" className="num">Kelembapan <span>%</span></th><th scope="col">Sumber</th></tr></thead><tbody>{visible.map(row => <tr key={row.id}><td>{timestamp(row.timestamp, true)}</td><td className="num">{number(row.co2_ppm, 1)}</td><td className="num">{number(row.temperature_c, 1)}</td><td className="num">{number(row.humidity_percent, 1)}</td><td><span className="source-tag">SCD40</span></td></tr>)}</tbody></table></div>
          {rows.length > shown && <div className="table-more"><button type="button" className="button secondary" onClick={() => setShown(count => count + TABLE_STEP)}><ChevronDown size={16} aria-hidden="true" />Tampilkan {Math.min(TABLE_STEP, rows.length - shown)} lagi</button><span>{visible.length} dari {rows.length} baris yang dimuat</span></div>}
        </> : <EmptyState title={error ? "Riwayat belum dapat dimuat" : "Belum ada pembacaan sensor"}>{error ? "Periksa server Python, lalu coba perbarui data." : "Hubungkan ESP32 dan kirim pembacaan ke POST /api/scd40. Data yang diterima akan tersimpan otomatis."}</EmptyState>}
      </Panel>
    </div><aside className="stack"><Panel title="Dari sensor ke prediksi" description="Alur training yang dapat ditelusuri" className="training-panel"><ol className="training-steps"><li><span>01</span><div><h3>Kumpulkan pembacaan</h3><p>ESP32 mengirim data SCD40 ke backend Python.</p></div></li><li><span>02</span><div><h3>Siapkan dataset</h3><p>Unduh CSV asli atau gunakan dummy untuk latihan.</p></div></li><li><span>03</span><div><h3>Latih di Google Colab</h3><p>Unggah notebook dan pilih mode upload. Jalankan semua sel berurutan.</p></div></li><li><span>04</span><div><h3>Bandingkan hasil</h3><p>Periksa MAE, RMSE, R², baseline, dan pemisahan berdasarkan waktu.</p></div></li></ol><DownloadLink href="/api/sensors/assets/notebook">Unduh notebook Colab</DownloadLink><p className="subtle-note">Jumlah baris tidak menjamin kesiapan training. Kontinuitas dan celah data diperiksa di notebook.</p></Panel><section className="forecast-card"><FlaskConical size={23} aria-hidden="true" /><Badge>MODEL BELUM DIHUBUNGKAN</Badge><h2>Model sensor Colab</h2><div className="forecast-values"><div><strong>-- <small>°C</small></strong><span>Suhu +{data?.horizon_minutes ?? 5} menit</span></div><div><strong>-- <small>ppm</small></strong><span>CO₂ +{data?.horizon_minutes ?? 5} menit</span></div></div><p>Perkiraan 15 menit berbasis tren tersedia di Monitoring. Bagian ini menampilkan status model hasil pelatihan.</p><Link className="text-link" href="/models">Lihat status model <ArrowRight size={15} aria-hidden="true" /></Link></section></aside></div>
  </>;
}

// One strip in place of three cards: how much is stored and the span it covers.
function DatasetSummary({ data }: { data: SensorDataset | null }) {
  const span = data?.first_at && data.last_at ? Date.parse(data.last_at) - Date.parse(data.first_at) : null;
  return <section className="dataset-summary" aria-label="Ringkasan dataset sensor">
    <div><span>Pembacaan tersimpan</span><strong>{data ? <><span className="sr-only">{number(data.total_rows)}</span><NumberFlow aria-hidden="true" value={data.total_rows} locales="id-ID" /></> : "--"}<small>baris</small></strong><small>Hanya sumber scd40</small></div>
    <div><span>Awal pengamatan</span><strong>{data?.first_at ? dateOnly(data.first_at) : "--"}</strong><small>{data?.first_at ? timestamp(data.first_at, true) : "Belum ada data"}</small></div>
    <div><span>Pembacaan terakhir</span><strong>{data?.last_at ? dateOnly(data.last_at) : "--"}</strong><small>{data?.last_at ? timestamp(data.last_at, true) : "Belum ada data"}</small></div>
    <div><span>Rentang pengamatan</span><strong>{span != null && Number.isFinite(span) ? duration(span) : "--"}</strong><small>Dari pembacaan pertama ke terakhir</small></div>
  </section>;
}

// Trend over the rows already loaded (newest 200 in the filter), with min, mean and max.
function SensorTrend({ rows, loading, filtered }: { rows: SensorRow[]; loading: boolean; filtered: boolean }) {
  const [metric, setMetric] = useState<ChartMetric>("co2_ppm");
  const meta = chartMetrics[metric];
  const ordered = [...rows].reverse();
  const values = ordered.map(row => row[metric]).filter(value => Number.isFinite(value));
  const mean = values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
  return <Panel title="Tren pembacaan" description={values.length ? `${number(values.length)} pembacaan terakhir${filtered ? " dalam filter" : ""}` : "Grafik muncul setelah ada pembacaan tersimpan"}
    action={<div className="preview-tabs" role="group" aria-label="Metrik grafik dataset">{(Object.keys(chartMetrics) as ChartMetric[]).map(key => <button key={key} type="button" aria-pressed={metric === key} onClick={() => setMetric(key)}>{chartMetrics[key].label}</button>)}</div>}
    className="sensor-trend">
    {loading ? <LoadingState /> : <>
      <dl className="trend-stats">
        <div><dt>Terendah</dt><dd>{values.length ? number(Math.min(...values), meta.digits) : "--"}<small>{meta.unit}</small></dd></div>
        <div><dt>Rata-rata</dt><dd>{mean != null ? number(mean, meta.digits) : "--"}<small>{meta.unit}</small></dd></div>
        <div><dt>Tertinggi</dt><dd>{values.length ? number(Math.max(...values), meta.digits) : "--"}<small>{meta.unit}</small></dd></div>
      </dl>
      <TrendChart key={metric} values={values} unit={meta.unit} label={`Tren ${meta.title.toLowerCase()} dataset`} start={axisTime(ordered[0]?.timestamp)} end={axisTime(ordered.at(-1)?.timestamp)} animated />
    </>}
  </Panel>;
}

function dateOnly(value: string) { return new Intl.DateTimeFormat("id-ID", { day: "2-digit", month: "short", year: "numeric" }).format(new Date(value)); }
function localDay(date: Date) { return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`; }
function axisTime(value: string | undefined) {
  if (!value) return "--";
  return new Intl.DateTimeFormat("id-ID", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(value));
}
function duration(ms: number) {
  const minutes = Math.max(0, Math.round(ms / 60000));
  const days = Math.floor(minutes / 1440), hours = Math.floor(minutes % 1440 / 60), rest = minutes % 60;
  if (days) return `${days} hari${hours ? ` ${hours} jam` : ""}`;
  if (hours) return `${hours} jam${rest ? ` ${rest} mnt` : ""}`;
  return `${rest} menit`;
}

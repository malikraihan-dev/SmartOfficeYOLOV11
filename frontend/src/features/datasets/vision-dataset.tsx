"use client";
import { useEffect, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { motion } from "motion/react";
import NumberFlow from "@number-flow/react";
import { Camera, ChevronLeft, ChevronRight, Minus, Plus } from "lucide-react";
import { CameraPanel } from "@/components/camera-panel";
import { ImagePreview } from "@/components/image-preview";
import { ActionFeedback } from "@/components/action-feedback";
import { Badge, ConnectionNotice, DownloadLink, EmptyState, LoadingState, PageHeader, Panel } from "@/components/ui";
import { usePoll } from "@/lib/use-poll";
import { useAction } from "@/lib/use-action";
import { number, timestamp } from "@/lib/api";
import type { VisionEvaluation, VisionSample } from "@/lib/types";

const PER_PAGE = 10;
type Filter = "pending" | "all";

export function VisionDatasetPage() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const filter: Filter = params.get("status") === "all" ? "all" : "pending";
  const page = Math.max(1, Number.parseInt(params.get("page") ?? "1", 10) || 1);
  const { data, error, loading, refresh } = usePoll<VisionEvaluation>(`/api/evaluation?status=${filter}&page=${page}&per_page=${PER_PAGE}`, 10000);
  const listTop = useRef<HTMLDivElement>(null);
  const focusNext = useRef<number | "first" | null>(null);
  const [notice, setNotice] = useState("");
  const samples = data?.samples ?? [];
  // Status and page live in the URL so a refresh or the back button returns to the same spot.
  const navigate = (status: Filter, next: number) => {
    const query = new URLSearchParams();
    if (status === "all") query.set("status", "all");
    if (next > 1) query.set("page", String(next));
    setNotice("");
    router.replace(query.size ? `${pathname}?${query}` : pathname, { scroll: false });
  };
  const goTo = (next: number, focusFirst = false) => {
    focusNext.current = focusFirst ? "first" : null;
    navigate(filter, next);
    listTop.current?.focus({ preventScroll: true });
    listTop.current?.scrollIntoView({ block: "start" });
  };
  const reviewed = (sample: VisionSample, value: number) => {
    const index = samples.findIndex(item => item.id === sample.id);
    const next = samples[index + 1];
    if (!next && filter === "all" && data && data.page < data.pages) goTo(data.page + 1, true);
    else { focusNext.current = next ? next.id : "first"; refresh(); }
    setNotice(`Sampel #${sample.id} tersimpan: ${value} orang.`);
  };
  // After a save, keep the keyboard flow going: focus the next sample's count so Enter reviews it.
  useEffect(() => {
    const target = focusNext.current;
    if (target === null || !data) return;
    focusNext.current = null;
    const input = (typeof target === "number" ? document.getElementById(`count-${target}`) as HTMLInputElement | null : null)
      ?? document.querySelector<HTMLInputElement>(".review-list input");
    input?.focus();
    input?.select();
  }, [data]);
  return <><PageHeader icon={<Camera size={21} />} title="Dataset kamera" description="Kumpulkan foto untuk anotasi dan tinjau jumlah orang hasil deteksi." />
    <ConnectionNotice error={error} retry={refresh} />
    <Panel title="Tinjau hasil deteksi" description="Isi jumlah orang yang benar-benar terlihat. Jumlah sudah terisi sesuai prediksi; tekan Enter untuk menyimpan dan lanjut ke sampel berikutnya." action={<div className="segmented" aria-label="Filter sampel"><button aria-pressed={filter === "pending"} onClick={() => navigate("pending", 1)}>Belum ditinjau</button><button aria-pressed={filter === "all"} onClick={() => navigate("all", 1)}>Semua</button></div>}>
      <ReviewProgress data={data} />
      <p className="review-notice" role="status">{notice}</p>
      <div ref={listTop} tabIndex={-1} className="review-region" aria-label="Daftar sampel">
        {loading && !data ? <LoadingState /> : samples.length ? <div className="review-list">{samples.map(sample => <ReviewSample key={sample.id} sample={sample} showStatus={filter === "all"} onReviewed={reviewed} />)}</div> : <EmptyState title={error ? "Sampel belum dapat dimuat" : "Belum ada sampel untuk ditinjau"}>{error ? "Periksa koneksi ke server Python, lalu coba lagi." : "Sampel evaluasi akan muncul setelah kamera aktif. Gunakan filter Semua untuk melihat sampel yang sudah ditinjau."}</EmptyState>}
      </div>
      {data && data.pages > 1 && <ReviewPager page={data.page} pages={data.pages} perPage={data.per_page} total={data.total} onChange={goTo} />}
    </Panel>
    <div className="two-columns capture-row"><CameraPanel captureMode /><Panel title="Siapkan anotasi & analisis" description="Dua ekspor untuk kebutuhan yang berbeda"><div className="export-option"><span className="step-label">01 / FOTO ASLI</span><h3>Anotasi objek sebelum training</h3><p>Foto tanpa blur atau overlay. Buat bounding box dan kelas di alat anotasi, lalu ekspor format YOLO untuk notebook training.</p><DownloadLink href="/api/training/export">Unduh ZIP foto asli</DownloadLink></div><div className="export-option"><span className="step-label">02 / DATA EVALUASI</span><h3>Analisis perilaku deteksi</h3><p>Ekspor okupansi, lintasan, kunjungan zona, evaluasi, kualitas frame, dan fitur audio tereduksi. Data ini bukan label bounding box YOLO.</p><DownloadLink href="/api/export/colab">Unduh ZIP analisis Colab</DownloadLink></div></Panel></div>
  </>;
}
// Progress replaces the two count cards: one bar says how far the review is and what is left.
function ReviewProgress({ data }: { data: VisionEvaluation | null }) {
  const reviewed = data?.reviewed_samples ?? 0;
  const pending = data?.pending_count ?? 0;
  const total = reviewed + pending;
  const percent = total ? Math.round(reviewed / total * 100) : 0;
  return <div className="review-progress">
    <div className="review-progress-head">
      <p>{data ? <><span className="sr-only">{number(reviewed)}</span><NumberFlow aria-hidden="true" value={reviewed} locales="id-ID" /></> : "--"}<span> dari {data ? number(total) : "--"} sampel ditinjau</span></p>
      <span className="review-progress-left">{data ? (pending ? `${number(pending)} menunggu ulasan` : "Semua sampel sudah ditinjau") : "Memuat progres…"}</span>
    </div>
    <div className="review-progress-bar" role="progressbar" aria-label="Progres ulasan sampel" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} aria-valuetext={`${reviewed} dari ${total} sampel ditinjau`}>
      <motion.span initial={false} animate={{ width: `${percent}%` }} transition={{ duration: 0.6, ease: [0.2, 0, 0, 1] }} />
    </div>
  </div>;
}
function ReviewPager({ page, pages, perPage, total, onChange }: { page: number; pages: number; perPage: number; total: number; onChange: (page: number) => void }) {
  const [target, setTarget] = useState("");
  const from = (page - 1) * perPage + 1;
  const to = Math.min(page * perPage, total);
  return <nav className="review-pager" aria-label="Halaman sampel">
    <button type="button" className="button secondary" disabled={page <= 1} onClick={() => onChange(page - 1)}><ChevronLeft size={16} aria-hidden="true" />Sebelumnya</button>
    <div className="review-pager-info">
      <p><strong>Halaman {page} dari {pages}</strong><small>Sampel {from}–{to} dari {number(total)}</small></p>
      <form className="review-jump" onSubmit={event => { event.preventDefault(); const next = Number(target); if (Number.isInteger(next) && next >= 1 && next <= pages) { setTarget(""); onChange(next); } }}>
        <label htmlFor="review-page">Ke halaman</label>
        <input id="review-page" type="number" inputMode="numeric" min={1} max={pages} step={1} required value={target} onChange={event => setTarget(event.target.value)} />
        <button className="button secondary">Buka</button>
      </form>
    </div>
    <button type="button" className="button secondary" disabled={page >= pages} onClick={() => onChange(page + 1)}>Berikutnya<ChevronRight size={16} aria-hidden="true" /></button>
  </nav>;
}
// The photo is the evidence the reviewer counts from, so it leads the row; the count field sits right beside it.
function ReviewSample({ sample, showStatus, onReviewed }: { sample: VisionSample; showStatus: boolean; onReviewed: (sample: VisionSample, value: number) => void }) {
  const [count, setCount] = useState(String(sample.actual_count ?? sample.predicted_count));
  const action = useAction();
  const step = (delta: number) => setCount(current => String(Math.min(100, Math.max(0, (Number.parseInt(current, 10) || 0) + delta))));
  const entered = Number(count);
  const correction = count !== "" && Number.isInteger(entered) ? entered - sample.predicted_count : 0;
  return <form className="review-sample" onSubmit={async event => { event.preventDefault(); const value = Number(count); if (await action.run(`/api/evaluation/${sample.id}/review`, { actual_count: value }, "Ulasan tersimpan.")) onReviewed(sample, value); }}>
    <ImagePreview src={sample.image_url} label={`Sampel deteksi nomor ${sample.id}`} />
    <div className="review-body">
      <div className="sample-info">
        <h3>Sampel #{sample.id} {showStatus && <Badge tone={sample.actual_count === null ? "amber" : "green"}>{sample.actual_count === null ? "Belum ditinjau" : "Ditinjau"}</Badge>}</h3>
        <p className="sample-prediction"><strong>{sample.predicted_count} orang</strong> diprediksi · confidence {number(sample.confidence * 100, 1)}%</p>
        <small>{timestamp(sample.captured_at)}</small>
        <ActionFeedback {...action} />
      </div>
      <div className="review-controls"><label htmlFor={`count-${sample.id}`}>Jumlah aktual</label><div>
        <div className="review-stepper">
          <button type="button" aria-label="Kurangi satu orang" disabled={action.busy} onClick={() => step(-1)}><Minus size={16} aria-hidden="true" /></button>
          <input id={`count-${sample.id}`} type="number" inputMode="numeric" min={0} max={100} step={1} required value={count} onChange={event => setCount(event.target.value)} />
          <button type="button" aria-label="Tambah satu orang" disabled={action.busy} onClick={() => step(1)}><Plus size={16} aria-hidden="true" /></button>
        </div>
        <button className="button" disabled={action.busy}>{action.busy ? "Menyimpan…" : "Konfirmasi"}</button></div>
        <p className="review-correction" aria-live="polite">{correction ? `Koreksi ${correction > 0 ? "+" : ""}${correction} dari prediksi` : "Sama dengan prediksi"}</p></div>
    </div>
  </form>;
}

"use client";
import { useEffect, useState } from "react";
import { Camera, Pause, Play, Power, RefreshCw, ScanLine, Search } from "lucide-react";
import { useOffice } from "./office-provider";
import { Badge, Panel } from "./ui";
import { ActionFeedback } from "./action-feedback";
import { cameraLive, number, timestamp } from "@/lib/api";
import { useAction } from "@/lib/use-action";
import { usePoll } from "@/lib/use-poll";

type CameraDevices = { indices: number[]; scanning: boolean; selected: number | null; enabled: boolean; stopping: boolean };

export function CameraPanel({ captureMode = false }: { captureMode?: boolean }) {
  const { data, error, refresh } = useOffice();
  const [streamPaused, setStreamPaused] = useState(false);
  const [streamError, setStreamError] = useState(false);
  const [streamKey, setStreamKey] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const action = useAction();
  const { data: devices, error: deviceError, refresh: refreshDevices } = usePoll<CameraDevices>("/api/camera/devices", 2500);
  const [draft, setDraft] = useState<string | null>(null);
  const selected = devices?.selected == null ? "auto" : String(devices.selected);
  const choice = draft ?? selected;
  const indices = devices?.indices ?? [];
  const enabled = devices?.enabled === true;
  const connected = enabled && !error && !!data?.last_frame_at && data.camera_status.startsWith("Kamera terhubung");
  const source = data?.camera_index == null ? (data?.camera_configured_stream ? "Kamera terkonfigurasi" : "Kamera tersedia") : `Kamera ${data.camera_index + 1}`;
  const live = connected && cameraLive(data, !error) && !streamPaused && !streamError && !action.busy;
  const cameraState = deviceError ? "Koneksi server terputus" : !devices ? "Memeriksa kamera" : devices.stopping ? "Melepas kamera"
    : !enabled ? "Mati" : connected ? "Aktif" : "Tidak terdeteksi";

  useEffect(() => { setLoaded(false); setStreamError(false); }, [connected, source]);

  function resetStream() {
    setStreamError(false); setLoaded(false); setStreamPaused(false); setStreamKey(n => n + 1);
    refresh(); refreshDevices();
  }

  async function reconnect() {
    const result = await action.run("/api/camera/reconnect", undefined, "Permintaan dikirim. Kamera sedang mencoba terhubung kembali.");
    if (result) resetStream();
  }
  return <Panel title={captureMode ? "Siapkan gambar dataset" : "Kamera langsung"} description="YOLO11-Pose & HaGRIDv2 · okupansi, postur, gesture & privasi wajah" className="camera-panel" action={<Badge tone={connected ? "green" : "neutral"}>{cameraState}</Badge>}>
    <div className="camera-controls-bar">
      <div className="camera-controls-row">
        <div className="camera-power-controls">
          <button type="button" className={enabled ? "button secondary" : "button"} disabled={!devices || !!deviceError || action.busy || devices.stopping} onClick={async () => {
            const result = await action.run("/api/camera/power", { enabled: !enabled }, enabled ? "Permintaan melepas kamera dikirim." : "Permintaan menyalakan kamera dikirim.");
            if (result) resetStream();
          }}><Power size={16} aria-hidden="true" />{enabled ? "Matikan Kamera" : "Nyalakan Kamera"}</button>
        </div>
        <form className="camera-source-form" onSubmit={async event => {
          event.preventDefault();
          if (await action.run("/api/camera/source", { index: choice === "auto" ? null : Number(choice) }, "Pilihan kamera disimpan.")) {
            setDraft(null); resetStream();
          }
        }}>
          <label>Sumber kamera<select value={choice} onChange={event => setDraft(event.target.value)} disabled={!devices || action.busy}>
            <option value="auto">Otomatis · kamera tersedia</option>
            {indices.map(index => <option value={index} key={index}>Kamera {index + 1}{data?.camera_index === index ? " · aktif" : ""}</option>)}
            {devices?.selected != null && !indices.includes(devices.selected) && <option value={devices.selected}>Kamera {devices.selected + 1} · belum tersedia</option>}
          </select></label>
          <div className="camera-source-actions">
            <button className="button secondary" type="button" disabled={!enabled || action.busy || devices?.scanning} onClick={async () => {
              if (await action.run("/api/camera/scan", undefined, "Pencarian kamera dimulai.")) refreshDevices();
            }}><Search size={16} aria-hidden="true" />{devices?.scanning ? "Mencari…" : "Cari kamera"}</button>
            <button className="button secondary" type="submit" disabled={!devices || action.busy || choice === selected}>Gunakan kamera</button>
          </div>
        </form>
      </div>
      {deviceError && <p role="alert" className="camera-controls-note muted">Daftar kamera belum dapat dimuat. Coba cari kamera kembali.</p>}
      {!deviceError && enabled && !devices?.scanning && <p className="camera-controls-note muted" role="status">{indices.length ? `${indices.length} kamera perangkat tersedia.` : "Hubungkan kamera ke perangkat server, lalu pilih Cari kamera."}</p>}
    </div>
    <div className="camera-stage">
      {connected && !streamPaused && !streamError && <img key={`${streamKey}-${source}`} src={`/video_feed?session=${streamKey}`} alt="Video langsung kamera ruang kerja dengan hasil deteksi YOLOv11" className={loaded ? "camera-stream loaded" : "camera-stream"} onLoad={() => setLoaded(true)} onError={() => { setStreamError(true); setLoaded(false); }} />}
      {(!connected || !loaded || streamPaused || streamError) && <div className="camera-empty"><div className="camera-grid" aria-hidden="true" /><span className="camera-empty-icon"><ScanLine size={38} strokeWidth={1.3} aria-hidden="true" /></span><h3>{!enabled ? cameraState : streamPaused ? "Pratinjau dijeda" : streamError ? "Kamera belum dapat ditampilkan" : "Menunggu kamera terhubung"}</h3><p>{!enabled ? "Gunakan kontrol kamera di atas untuk memulai." : streamPaused ? "Lanjutkan pratinjau untuk melihat aktivitas ruang." : "Pilih kamera yang tersedia atau sambungkan ulang."}</p>{enabled && streamError && <button className="button camera-retry" disabled={action.busy} onClick={reconnect}>Coba sambungkan ulang</button>}<span className="camera-corner corner-tl" aria-hidden="true" /><span className="camera-corner corner-br" aria-hidden="true" /></div>}
      <div className="camera-overlay"><span><span className={`status-dot ${live ? "live-dot" : ""}`} />{connected ? source : cameraState}</span><button className="camera-control" disabled={!enabled} aria-label={streamPaused ? "Lanjutkan pratinjau kamera" : "Jeda pratinjau kamera"} onClick={() => { setStreamPaused(!streamPaused); setLoaded(false); setStreamError(false); }}>{streamPaused ? <Play size={16} aria-hidden="true" /> : <Pause size={16} aria-hidden="true" />}</button></div>
    </div>
    <div className="camera-toolbar"><span><i className="status-dot" />{data?.dark_frame ? "Frame gelap · deteksi dilewati" : data?.camera_status ?? "Menyiapkan koneksi"}</span><span>{live ? number(data?.camera_fps, 1) : "--"} FPS <span className="separator">/</span> {live ? number(data?.inference_ms, 1) : "--"} ms</span></div>
    <div className="camera-actions"><button className="button secondary" onClick={reconnect} disabled={!enabled || action.busy}><RefreshCw size={16} aria-hidden="true" />Sambungkan ulang</button><button className="button" disabled={action.busy || !live} onClick={async () => {
      await action.run(captureMode ? "/api/training/capture" : "/api/snapshot", undefined, captureMode ? "Foto asli tersimpan untuk anotasi. Foto tidak memiliki blur atau overlay." : "Snapshot berhasil disimpan."); refresh();
    }}><Camera size={16} aria-hidden="true" />{captureMode ? "Simpan foto asli" : "Ambil snapshot"}</button></div>
    <ActionFeedback {...action} /><div className="camera-timestamp">Frame terakhir: {timestamp(data?.last_frame_at, true)}{captureMode && <p>Foto dataset disimpan tanpa blur wajah. Arahkan kamera hanya ke objek yang akan dianotasi.</p>}</div>
  </Panel>;
}

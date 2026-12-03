"use client";
import { useEffect, useState } from "react";
import { AudioLines, Camera, Clock3, Wind } from "lucide-react";
import { useOffice } from "./office-provider";
import { cameraLive, sensorState } from "@/lib/api";

type StatusTone = "is-live" | "is-warn" | "is-off" | "is-neutral";

export function DeviceStatus() {
  const { data, error, paused, updatedAt } = useOffice();
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => { setNow(Date.now()); const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer); }, []);
  const age = (at: string | null | undefined) => {
    if (!at || now === null || !Number.isFinite(Date.parse(at))) return "Belum ada pembacaan";
    const seconds = Math.max(0, Math.floor((now - Date.parse(at)) / 1000));
    return seconds < 60 ? `${seconds} dtk lalu` : seconds < 3600 ? `${Math.floor(seconds / 60)} mnt lalu` : `${Math.floor(seconds / 3600)} jam lalu`;
  };

  const camText = error ? "TERPUTUS" : cameraLive(data, !!data) ? "LIVE" : "MENUNGGU";
  const camTone: StatusTone = error ? "is-off" : camText === "LIVE" ? "is-live" : "is-warn";

  const sensorText = sensorState(data, !!data && !error);
  const sensorTone: StatusTone = sensorText === "LIVE" ? "is-live" : sensorText === "TERPUTUS" ? "is-off" : "is-warn";

  const audioText = error ? "TERPUTUS" : data?.audio_available ? "TERSEDIA" : "BELUM ADA";
  const audioTone: StatusTone = error ? "is-off" : data?.audio_available ? "is-live" : "is-neutral";

  return <section className="device-status-strip" aria-label="Status perangkat dan umur pembacaan">
    <div>
      <span className="device-status-label"><Camera size={15} aria-hidden="true" /><strong>Kamera</strong></span>
      <span className={`device-status-value ${camTone}`}><i className="status-dot" aria-hidden="true" />{camText}</span>
      <small>{age(data?.last_frame_at)}</small>
    </div>
    <div>
      <span className="device-status-label"><Wind size={15} aria-hidden="true" /><strong>Sensor SCD40</strong></span>
      <span className={`device-status-value ${sensorTone}`}><i className="status-dot" aria-hidden="true" />{sensorText}</span>
      <small>{age(data?.sensor_updated_at)}</small>
    </div>
    <div>
      <span className="device-status-label"><AudioLines size={15} aria-hidden="true" /><strong>Audio</strong></span>
      <span className={`device-status-value ${audioTone}`}><i className="status-dot" aria-hidden="true" />{audioText}</span>
      <small>Tersedia bukan berarti sedang bersuara</small>
    </div>
    <p className="device-status-check">
      <span className="device-status-label"><Clock3 size={15} aria-hidden="true" />{paused ? "Pembaruan dijeda" : "Pemeriksaan server"}</span>
      <small>{age(updatedAt)}</small>
    </p>
  </section>;
}

"use client";

import { useState } from "react";
import { Droplets, Pause, Play, Thermometer, Wind } from "lucide-react";
import { Badge, ConnectionNotice, LoadingState, MetricCard, PageHeader } from "@/components/ui";
import { number, sensorState, timestamp } from "@/lib/api";
import type { SensorStatus } from "@/lib/types";
import { usePoll } from "@/lib/use-poll";
import { LiveTelemetry } from "./live-telemetry";
import { RoomInsights } from "./room-insights";
import { useSensorContext } from "./use-sensor-context";

export function MemberMonitoring() {
  const [paused, setPaused] = useState(false);
  const { data, error, loading, refresh } = usePoll<SensorStatus>("/api/member/status", 4000, paused);
  const source = paused ? "DIJEDA" : sensorState(data, !error && !!data);
  const note = source === "DEMO" ? "Simulasi · bukan data alat" : timestamp(data?.sensor_updated_at, true);
  const sensor = useSensorContext(paused);
  const trusted = source === "LIVE";
  const value = (reading: number | null | undefined, digits = 0) => error ? "--" : number(reading, digits);
  return <div className="monitoring-page member-monitoring">
    <PageHeader icon={<Wind size={21} />} title="Kondisi ruang kerja" description="Pantau CO₂, suhu, dan kelembapan yang dibaca sensor SCD40.">
      <button className="button secondary" onClick={() => setPaused(!paused)}>
        {paused ? <Play size={16} aria-hidden="true" /> : <Pause size={16} aria-hidden="true" />}{paused ? "Lanjutkan pembaruan" : "Jeda pembaruan"}
      </button>
    </PageHeader>
    <ConnectionNotice error={error} retry={refresh} />
    {paused && <p className="info-notice" role="status">Pembaruan dijeda. Anda sedang melihat pembacaan terakhir.</p>}
    {loading && !data && <LoadingState />}
    <div className="metrics-grid">
      <MetricCard label="Karbon dioksida" unit="ppm" value={value(data?.co2_ppm)} numeric={data?.co2_ppm} level={trusted ? sensor.level("co2", data?.co2_ppm) : null} trend={sensor.trend.co2} icon={<Wind size={21} />} note={note} badge={<Badge tone={source === "LIVE" ? "green" : "amber"}>{source}</Badge>} />
      <MetricCard label="Suhu ruangan" unit="°C" value={value(data?.temperature_c, 1)} numeric={data?.temperature_c} digits={1} level={trusted ? sensor.level("temp", data?.temperature_c) : null} trend={sensor.trend.temp} icon={<Thermometer size={21} />} note={note} />
      <MetricCard label="Kelembapan" unit="%" value={value(data?.humidity_percent, 1)} numeric={data?.humidity_percent} digits={1} trend={sensor.trend.humidity} icon={<Droplets size={21} />} note={note} />
    </div>
    <RoomInsights paused={paused} history={<LiveTelemetry status={data} statusError={error} paused={paused} />} />
  </div>;
}

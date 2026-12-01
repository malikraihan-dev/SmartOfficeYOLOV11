"use client";
import { useEffect, useId, useRef, useState } from "react";
import { motion, useInView, useReducedMotion } from "motion/react";
import NumberFlow from "@number-flow/react";
import { Activity, Droplets, Pause, Play, Thermometer, Wind } from "lucide-react";
import { TrendChart } from "@/components/trend-chart";

const meta = {
  co2: { label: "Karbon dioksida", unit: "ppm", digits: 0, step: 22, min: 460, max: 880 },
  temperature: { label: "Suhu ruangan", unit: "°C", digits: 1, step: 0.15, min: 23.6, max: 26.4 },
};
type Metric = keyof typeof meta;
const initial = {
  co2: [510, 530, 522, 555, 610, 588, 640, 622, 680, 648, 690, 720],
  temperature: [24.1, 24.3, 24.2, 24.5, 24.6, 24.4, 24.8, 24.7, 25, 25.2, 25.1, 25.4],
  humidity: 52.3,
};
const TICK_MS = 3200;

/** A bounded random walk, rounded to the metric's precision. */
function drift(value: number, step: number, min: number, max: number, digits: number) {
  const next = Math.min(max, Math.max(min, value + (Math.random() * 2 - 1) * step));
  return Number(next.toFixed(digits));
}
const one = { minimumFractionDigits: 1, maximumFractionDigits: 1 };
const whole = { maximumFractionDigits: 0 };

export function ProductPreview() {
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const inView = useInView(root, { amount: 0.4 });
  const reduced = useReducedMotion();
  const [metric, setMetric] = useState<Metric>("co2");
  const [data, setData] = useState(initial);
  const [playing, setPlaying] = useState(true);
  // Read the motion preference after hydration so server and client render the same control.
  useEffect(() => { if (reduced) setPlaying(false); }, [reduced]);

  useEffect(() => {
    if (!playing || !inView) return;
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      setData(current => ({
        co2: [...current.co2.slice(1), drift(current.co2.at(-1)!, meta.co2.step, meta.co2.min, meta.co2.max, 0)],
        temperature: [...current.temperature.slice(1), drift(current.temperature.at(-1)!, meta.temperature.step, meta.temperature.min, meta.temperature.max, 1)],
        humidity: drift(current.humidity, 0.4, 44, 60, 1),
      }));
    }, TICK_MS);
    return () => window.clearInterval(timer);
  }, [playing, inView]);

  const selected = meta[metric];
  const values = data[metric];
  return <div className="product-preview" ref={root}>
    <div className="preview-toolbar">
      <span><Activity size={17} aria-hidden="true" />Pratinjau dasbor</span>
      <span className="preview-toolbar-end">
        <span className="preview-demo">DEMO · ILUSTRASI</span>
        <button type="button" className="preview-play" onClick={() => setPlaying(!playing)}
          aria-label={playing ? "Jeda demo" : "Putar demo"} title={playing ? "Jeda demo" : "Putar demo"}>
          {playing ? <Pause size={14} aria-hidden="true" /> : <Play size={14} aria-hidden="true" />}
        </button>
      </span>
    </div>
    <div className="preview-main"><div className="preview-title"><h2>Ringkasan lingkungan</h2>{playing && <span className="preview-live" aria-hidden="true">Live</span>}</div>
      <div className="preview-metrics">
        <div><span><Wind size={14} aria-hidden="true" />CO₂</span><strong><NumberFlow value={data.co2.at(-1)!} locales="id-ID" format={whole} /><small>ppm</small></strong></div>
        <div><span><Thermometer size={14} aria-hidden="true" />Suhu</span><strong><NumberFlow value={data.temperature.at(-1)!} locales="id-ID" format={one} /><small>°C</small></strong></div>
        <div><span><Droplets size={14} aria-hidden="true" />Kelembapan</span><strong><NumberFlow value={data.humidity} locales="id-ID" format={one} /><small>%</small></strong></div>
      </div>
      <div className="preview-chart-header">
        <div><span>{selected.label}</span><strong><NumberFlow value={values.at(-1)!} locales="id-ID" format={selected.digits ? one : whole} /> <small>{selected.unit}</small></strong></div>
        <div className="preview-tabs" aria-label="Metrik pratinjau">
          {(["co2", "temperature"] as const).map(key => <button key={key} type="button" aria-pressed={metric === key} onClick={() => setMetric(key)}>
            {metric === key && <motion.span className="preview-tab-pill" layoutId={`${id}-pill`} transition={{ type: "spring", bounce: 0.15, duration: 0.45 }} />}
            <span>{key === "co2" ? "CO₂" : "Suhu"}</span>
          </button>)}
        </div>
      </div>
      <TrendChart key={metric} values={values} unit={selected.unit} label={selected.label} start="09.00" end="10.00" illustrative animated />
      <div className="preview-foot"><span>Contoh pembacaan sensor</span></div>
    </div>
  </div>;
}

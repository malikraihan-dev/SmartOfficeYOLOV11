"use client";
import { useEffect, useState } from "react";
import NumberFlow from "@number-flow/react";
import { Droplets, Gauge, Thermometer, Wind } from "lucide-react";

// What an approved member sees: the three SCD40 readings. Illustrative values, labelled as such.
const demo = { co2: 720, temperature: 25.4, humidity: 52.3 };
const one = { minimumFractionDigits: 1, maximumFractionDigits: 1 };

export function MemberPreview() {
  const [ready, setReady] = useState(false);
  // Count up once after the panel has entered; no loop.
  useEffect(() => { const timer = window.setTimeout(() => setReady(true), 450); return () => window.clearTimeout(timer); }, []);
  const value = (target: number) => ready ? target : 0;
  return <div className="product-preview member-preview">
    <div className="preview-toolbar"><span><Gauge size={17} aria-hidden="true" />Dasbor member</span><span className="preview-demo">DEMO · ILUSTRASI</span></div>
    <div className="preview-main">
      <div className="preview-metrics" aria-label="Contoh pembacaan: CO₂ 720 ppm, suhu 25,4 °C, kelembapan 52,3 %">
        <div><span><Wind size={14} aria-hidden="true" />CO₂</span><strong aria-hidden="true"><NumberFlow value={value(demo.co2)} locales="id-ID" /><small>ppm</small></strong></div>
        <div><span><Thermometer size={14} aria-hidden="true" />Suhu</span><strong aria-hidden="true"><NumberFlow value={value(demo.temperature)} locales="id-ID" format={one} /><small>°C</small></strong></div>
        <div><span><Droplets size={14} aria-hidden="true" />Kelembapan</span><strong aria-hidden="true"><NumberFlow value={value(demo.humidity)} locales="id-ID" format={one} /><small>%</small></strong></div>
      </div>
    </div>
  </div>;
}

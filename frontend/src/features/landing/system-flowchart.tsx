"use client";

import { useRef } from "react";
import { useInView } from "motion/react";
import { Activity, ArrowDown, Camera, ChevronDown, Server, UserRound, Wind } from "lucide-react";

export function SystemFlowchart() {
  const chart = useRef<HTMLDivElement>(null);
  const seen = useInView(chart, { once: true, amount: 0.5 });
  return <section id="cara-kerja" className="landing-workflow" aria-labelledby="workflow-title">
    <header>
      <h2 id="workflow-title">Alur data VisiAir</h2>
      <p>Ikuti alur dari kamera dan sensor hingga data tampil di dasbor.</p>
    </header>
    <div ref={chart} className={`system-flowchart${seen ? " is-live" : ""}`}>
      <ul className="flowchart-branches" aria-label="Sumber data">
        <li className="flowchart-node">
          <span className="feature-icon"><Camera size={20} aria-hidden="true" /></span>
          <div><h3>Kamera</h3><p>Mengirim frame dari kamera yang dipilih.</p></div>
        </li>
        <li className="flowchart-node">
          <span className="feature-icon"><Wind size={20} aria-hidden="true" /></span>
          <div><h3>ESP32 + SCD40</h3><p>Mengirim CO₂, suhu, dan kelembapan lewat MQTT atau HTTP.</p></div>
        </li>
      </ul>
      <div className="flowchart-connector" aria-hidden="true"><span className="flow-pulse" /><span className="flow-pulse flow-pulse-r" /><ArrowDown size={20} /></div>
      <div className="flowchart-node flowchart-server">
        <span className="feature-icon"><Server size={20} aria-hidden="true" /></span>
        <div><h3>Server VisiAir</h3><p>Flask memvalidasi dan menyimpan pembacaan sensor. YOLO11-Pose dan HaGRIDv2 memproses frame kamera dengan blur privasi wajah.</p></div>
      </div>
      <div className="flowchart-connector flowchart-split" aria-hidden="true"><span className="flow-pulse" /><span className="flow-pulse flow-pulse-r" /><ChevronDown size={14} /><ChevronDown size={14} /></div>
      <ul className="flowchart-branches" aria-label="Akses dasbor setelah masuk">
        <li className="flowchart-node">
          <span className="feature-icon"><Activity size={20} aria-hidden="true" /></span>
          <div><h3>Dasbor admin</h3><p>Monitoring kamera dan sensor, dataset, dan pengaturan.</p></div>
        </li>
        <li className="flowchart-node">
          <span className="feature-icon"><UserRound size={20} aria-hidden="true" /></span>
          <div><h3>Dasbor pengguna</h3><p>Monitoring dan riwayat sensor setelah admin memberi akses.</p></div>
        </li>
      </ul>
    </div>
  </section>;
}

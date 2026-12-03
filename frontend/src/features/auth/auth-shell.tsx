"use client";

import Link from "next/link";
import { motion, type Variants } from "motion/react";
import { Activity, ArrowLeft, Check, ScanLine, Wind } from "lucide-react";
import { Brand } from "@/components/brand";
import { ease, rise, stagger } from "@/components/motion";
import { ProductPreview } from "@/features/landing/product-preview";
import { MemberPreview } from "./member-preview";

const card: Variants = {
  hidden: { opacity: 0, y: 18 },
  show: { opacity: 1, y: 0, transition: { duration: 0.55, ease, when: "beforeChildren", staggerChildren: 0.05 } },
};
const panel: Variants = {
  hidden: { opacity: 0, y: 24, scale: 0.98 },
  show: { opacity: 1, y: 0, scale: 1, transition: { duration: 0.8, ease, delay: 0.15 } },
};

// Registration needs an administrator's approval; the side panel shows that path before the form is filled.
const accessSteps = [
  { title: "Daftar akun", text: "Isi nama, email, dan kata sandi." },
  { title: "Admin meninjau", text: "Admin instalasi memeriksa permintaan." },
  { title: "Buka monitoring", text: "CO₂, suhu, dan kelembapan ruang." },
];

/** `step` (register, success, waiting for approval) shows the access path and the member preview; other pages keep the short panel. */
export function AuthShell({ children, preview = false, step }: { children: React.ReactNode; preview?: boolean; step?: 1 | 2 | 3 }) {
  return <main className={`account-layout${preview ? " with-preview" : ""}`}>
    <motion.aside className="account-aside" initial="hidden" animate="show" variants={stagger}>
      <Brand />
      {preview ? <motion.div className="account-preview landing-demo" variants={panel}><ProductPreview /></motion.div> : !step ? <div className="account-aside-copy">
        <motion.p className="account-aside-title" variants={rise}><Activity size={22} aria-hidden="true" />Pantau ruang kerja dari satu dasbor.</motion.p>
        <motion.div className="account-aside-labels" variants={rise}>
          <span><Wind size={16} aria-hidden="true" /> Sensor SCD40</span>
          <span><ScanLine size={16} aria-hidden="true" /> Kamera YOLO11-Pose</span>
        </motion.div>
      </div> : <div className="account-aside-copy">
        <motion.p className="account-aside-title" variants={rise}><Activity size={22} aria-hidden="true" />Pantau ruang kerja dari satu dasbor.</motion.p>
        <motion.ol className="access-flow" variants={rise} aria-label="Alur akses akun">
          {accessSteps.map((item, index) => {
            const number = index + 1;
            const state = number < step ? "is-done" : number === step ? "is-current" : "";
            return <li key={item.title} className={state} aria-current={number === step ? "step" : undefined}>
              <span className="access-dot" aria-hidden="true">{number < step ? <Check size={16} /> : number}</span>
              <strong>{item.title}</strong><small>{item.text}</small>
            </li>;
          })}
        </motion.ol>
        <motion.div className="landing-demo account-member-preview" variants={panel}><MemberPreview /></motion.div>
      </div>}
    </motion.aside>
    <section className="account-main">
      <Link className="text-link account-back" href="/"><ArrowLeft size={16} aria-hidden="true" /> Beranda</Link>
      <motion.div className="account-card" initial="hidden" animate="show" variants={card}>{children}</motion.div>
    </section>
  </main>;
}

"use client";

import Link from "next/link";
import { motion, type Variants } from "motion/react";
import { Activity, ArrowRight, Camera, FileDown, Wind } from "lucide-react";
import { ease, rise, stagger } from "@/components/motion";
import { ProductPreview } from "./product-preview";

const line: Variants = {
  hidden: { y: "105%" },
  show: { y: 0, transition: { duration: 0.8, ease } },
};
const panel: Variants = {
  hidden: { opacity: 0, y: 28, scale: 0.98 },
  show: { opacity: 1, y: 0, scale: 1, transition: { duration: 0.9, ease, delay: 0.3 } },
};

const facts = [
  { icon: Wind, label: "CO₂, suhu, kelembapan" },
  { icon: Camera, label: "YOLO11-Pose & HaGRIDv2" },
  { icon: FileDown, label: "Privasi wajah & ekspor CSV" },
];

export function LandingHero() {
  return <motion.section className="landing-hero" initial="hidden" animate="show" variants={stagger}>
    <div className="landing-intro">
      <motion.p className="landing-kicker" variants={rise}><Activity size={17} aria-hidden="true" /> Monitoring ruang kerja</motion.p>
      <motion.h1 variants={stagger}>
        <span className="hero-line"><motion.span variants={line}>Kenali kondisi</motion.span></span>
        <span className="hero-line"><motion.span variants={line}>ruang <em>Anda.</em></motion.span></span>
      </motion.h1>
      <motion.p className="landing-lead" variants={rise}>Pantau okupansi, postur, gesture, dan kualitas udara ruang kerja dalam satu dasbor lokal.</motion.p>
      <motion.div className="hero-actions" variants={rise}>
        <Link className="button" href="/login">Buka ruang kendali <ArrowRight size={18} aria-hidden="true" /></Link>
        <Link className="button secondary" href="/register">Daftar akun</Link>
      </motion.div>
      <motion.ul className="landing-facts" variants={rise} aria-label="Yang dipantau">
        {facts.map(({ icon: Icon, label }) => <li key={label}><Icon size={16} aria-hidden="true" />{label}</li>)}
      </motion.ul>
    </div>
    <motion.div className="landing-demo" variants={panel}><ProductPreview /></motion.div>
  </motion.section>;
}

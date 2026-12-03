import Link from "next/link";
import { ArrowRight, Camera, Database, Wind } from "lucide-react";
import { Brand } from "@/components/brand";
import { PublicHeader } from "./public-header";
import { LandingHero } from "./landing-hero";
import { SystemFlowchart } from "./system-flowchart";

const features = [
  { icon: Wind, title: "Kualitas udara", description: "Baca CO₂, suhu, dan kelembapan dari SCD40. Setiap pembacaan menyertakan sumber dan waktu." },
  { icon: Camera, title: "Aktivitas ruang", description: "Pantau okupansi, postur, dan gesture melalui YOLO11-Pose & HaGRIDv2 dengan blur privasi wajah otomatis." },
  { icon: Database, title: "Riwayat untuk analisis", description: "Telusuri pembacaan sensor berdasarkan periode. Admin dapat mengunduh CSV untuk analisis atau pelatihan model." },
];

export function LandingPage() {
  return <div className="landing-site">
    <a className="skip-link" href="#content">Lewati navigasi</a>
    <div className="landing-dark"><PublicHeader /></div>
    <main id="content" className="landing-main" tabIndex={-1}>
    <div className="landing-dark landing-hero-band"><LandingHero /></div>
    <div className="landing-content">
      <section className="landing-features" id="fitur">
        <h2>Pantau yang penting di ruang kerja.</h2>
        <div className="feature-grid">{features.map(({ icon: Icon, title, description }) => <article key={title}>
          <span className="feature-icon"><Icon size={24} aria-hidden="true" /></span>
          <h3>{title}</h3><p>{description}</p>
        </article>)}</div>
      </section>
      <SystemFlowchart />
      <section className="landing-access" id="akses">
        <div><h2>Ajukan akses ke dasbor.</h2><p>Daftar dengan email Anda. Admin instalasi akan memeriksa permintaan sebelum Anda dapat membuka monitoring.</p></div>
        <Link className="button" href="/register">Daftar akun <ArrowRight size={18} aria-hidden="true" /></Link>
      </section>
    </div>
    </main>
    <footer className="landing-footer"><Brand /><p>Monitoring lokal dengan YOLO11-Pose, HaGRIDv2 & SCD40</p></footer>
  </div>;
}

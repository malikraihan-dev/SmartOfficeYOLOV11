import Link from "next/link";
import { Compass } from "lucide-react";
import { AuthShell } from "@/features/auth/auth-shell";

export default function NotFound() {
  return <AuthShell><span className="account-icon"><Compass size={26} aria-hidden="true" /></span><h1>Halaman tidak ditemukan</h1><p>Periksa alamat halaman atau kembali ke beranda.</p><Link href="/" className="button account-submit">Buka beranda</Link></AuthShell>;
}

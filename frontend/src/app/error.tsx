"use client";
import { TriangleAlert } from "lucide-react";
import { AuthShell } from "@/features/auth/auth-shell";

export default function ErrorPage({ reset }: { reset: () => void }) {
  return <AuthShell><div role="alert"><span className="account-icon"><TriangleAlert size={26} aria-hidden="true" /></span><h1>Halaman belum dapat ditampilkan</h1><p>Coba muat ulang halaman.</p></div><button className="button account-submit" onClick={reset}>Coba lagi</button></AuthShell>;
}

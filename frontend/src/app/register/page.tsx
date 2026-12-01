import type { Metadata } from "next";
import { Suspense } from "react";
import { LoginForm } from "@/features/auth/login-form";

export const metadata: Metadata = { title: "Daftar akun" };

export default function RegisterPage() {
  return <Suspense fallback={<div className="loading-state" role="status">Memuat pendaftaran…</div>}><LoginForm register /></Suspense>;
}

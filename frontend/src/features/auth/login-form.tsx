"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { AnimatePresence, motion } from "motion/react";
import { ArrowRight, CircleCheck, Eye, EyeOff, KeyRound, LoaderCircle, UserRoundPlus } from "lucide-react";
import { requestJSON } from "@/lib/api";
import type { AccountSession } from "@/lib/types";
import { AuthShell } from "./auth-shell";

const swap = { initial: { opacity: 0, scale: 0.6, rotate: -30 }, animate: { opacity: 1, scale: 1, rotate: 0 }, exit: { opacity: 0, scale: 0.6, rotate: 30 }, transition: { duration: 0.18 } };
const reveal = { initial: { opacity: 0, height: 0 }, animate: { opacity: 1, height: "auto" }, exit: { opacity: 0, height: 0 }, transition: { duration: 0.25 } };

const webHeaders = { "X-SmartOffice-Client": "web" };
const notices = new Map([
  ["session", "Sesi Anda telah berakhir. Silakan masuk kembali."],
  ["server", "Server belum dapat memverifikasi sesi. Muat ulang halaman lalu coba lagi."],
  ["google", "Google belum dapat menyelesaikan proses masuk. Coba lagi atau gunakan kata sandi."],
  ["google-limit", "Terlalu banyak percobaan melalui Google. Coba lagi setelah 15 menit."],
  ["google-conflict", "Email sudah terdaftar. Gunakan metode masuk yang Anda pakai saat mendaftar."],
  ["blocked", "Akun ini diblokir. Hubungi administrator VisiAir."],
]);

function destination(user?: AccountSession["user"]) {
  return user?.role === "user" && user.status !== "active" ? "/account" : "/monitoring";
}

export function LoginForm({ register = false }: { register?: boolean }) {
  const notice = notices.get(useSearchParams().get("reason") ?? "");
  const [configured, setConfigured] = useState<boolean>();
  const [google, setGoogle] = useState(false);
  const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [registered, setRegistered] = useState(false);
  const errorBox = useRef<HTMLParagraphElement>(null);
  const successTitle = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]);
    requestJSON<{ google: boolean }>("/api/auth/providers", { signal })
      .then(data => setGoogle(data.google)).catch(() => {});
    if (!register) {
      requestJSON<AccountSession>("/api/auth/session", { signal }).then(session => {
        setConfigured(session.configured);
        if (session.user) window.location.replace(destination(session.user));
      }).catch(() => {});
    }
    return () => controller.abort();
  }, [register]);
  useEffect(() => { if (error) errorBox.current?.focus(); }, [error]);
  useEffect(() => { if (registered) successTitle.current?.focus(); }, [registered]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setError("");
    const fields = new FormData(event.currentTarget);
    const password = fields.get("password");
    if (register && password !== fields.get("confirm")) {
      setError("Kedua kata sandi harus sama. Periksa konfirmasi kata sandi.");
      return;
    }
    setBusy(true);
    try {
      const body = register ? { name: fields.get("name"), email: fields.get("identity"), password }
        : { username: fields.get("identity"), password };
      const session = await requestJSON<AccountSession>(register ? "/api/auth/register" : "/api/auth/login", {
        method: "POST", headers: webHeaders, body: JSON.stringify(body),
      });
      if (register) setRegistered(true);
      else window.location.assign(destination(session.user));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Periksa koneksi dan coba lagi.");
    } finally {
      setBusy(false);
    }
  }

  if (registered) return <AuthShell step={2}>
    <motion.span className="account-icon" initial={{ scale: 0.4, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: "spring", bounce: 0.5, duration: 0.6 }}><CircleCheck size={26} aria-hidden="true" /></motion.span>
    <h1 ref={successTitle} tabIndex={-1}>Pendaftaran diterima</h1>
    <p>Masuk dengan email dan kata sandi Anda untuk melihat status persetujuan.</p>
    <Link className="button account-submit" href="/login">Masuk <ArrowRight size={18} aria-hidden="true" /></Link>
  </AuthShell>;

  return <AuthShell preview={!register} step={register ? 1 : undefined}>
    <span className="account-icon">{register ? <UserRoundPlus size={24} aria-hidden="true" /> : <KeyRound size={24} aria-hidden="true" />}</span>
    <h1>{register ? "Daftar akun" : "Masuk ke ruang kendali."}</h1>
    <p>{register ? "Ajukan akses untuk melihat kondisi ruang dan riwayat sensor." : "Gunakan email atau nama pengguna akun Anda."}</p>
    <AnimatePresence initial={false}>{notice && !error && <motion.div key="notice" className="account-reveal" {...reveal}><p className="account-notice" role="status">{notice}</p></motion.div>}</AnimatePresence>
    <form className="account-form" onSubmit={submit}>
      {register && <label>Nama lengkap<input name="name" autoComplete="name" minLength={2} maxLength={80} required /></label>}
      <label>{register ? "Alamat email" : "Nama pengguna atau email"}
        <input name="identity" type={register ? "email" : "text"} autoCapitalize="none" spellCheck={false}
          autoComplete={register ? "email" : "username"} maxLength={254} required />
      </label>
      <label htmlFor="account-password">Kata sandi</label>
      <div className="account-password">
        <input id="account-password" name="password" type={visible ? "text" : "password"} aria-describedby={register ? "password-hint" : undefined}
          autoComplete={register ? "new-password" : "current-password"} minLength={register ? 12 : undefined} maxLength={128} required />
        <button type="button" aria-label={visible ? "Sembunyikan kata sandi" : "Tampilkan kata sandi"} aria-pressed={visible} onClick={() => setVisible(!visible)}>
          <AnimatePresence mode="popLayout" initial={false}>
            <motion.span key={visible ? "hide" : "show"} className="account-eye" {...swap}>{visible ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}</motion.span>
          </AnimatePresence>
        </button>
      </div>
      {register && <><p id="password-hint" className="account-hint">Gunakan 12–128 karakter.</p>
        <label>Ulangi kata sandi<input name="confirm" type={visible ? "text" : "password"} autoComplete="new-password" maxLength={128} required /></label></>}
      <AnimatePresence>{error && <motion.div key="error" className="account-reveal" {...reveal}><p className="account-notice account-error" role="alert" tabIndex={-1} ref={errorBox}>{error}</p></motion.div>}</AnimatePresence>
      <button className="button account-submit" disabled={busy}>{busy ? "Memproses…" : register ? "Ajukan pendaftaran" : "Masuk ke dashboard"}{busy ? <LoaderCircle className="spin" size={18} aria-hidden="true" /> : <ArrowRight size={18} aria-hidden="true" />}</button>
    </form>
    {google && <a className="button secondary google-button" href="/api/auth/google/start"><strong aria-hidden="true">G</strong>{register ? "Daftar dengan Google" : "Masuk dengan Google"}</a>}
    <div className="account-switch">{register ? <>Sudah punya akun? <Link href="/login">Masuk</Link></> : <>Belum punya akun? <Link href="/register">Daftar akun</Link></>}</div>
    {register && <p className="account-hint">Admin memeriksa setiap pendaftaran sebelum membuka akses.</p>}
    {!register && configured === false && <details className="account-help">
      <summary>Siapkan akun admin pertama</summary><p>Jalankan <code>docker compose exec backend python manage_admin.py</code> di server. Untuk instalasi lokal, jalankan <code>python backend/manage_admin.py</code>.</p>
    </details>}
  </AuthShell>;
}

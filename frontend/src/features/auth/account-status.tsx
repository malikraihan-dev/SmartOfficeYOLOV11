"use client";

import { useState } from "react";
import { CircleX, Clock, LogOut, RefreshCw } from "lucide-react";
import { postJSON, requestJSON } from "@/lib/api";
import type { AccountSession } from "@/lib/types";
import { AuthShell } from "./auth-shell";

export function AccountStatus({ email, rejected }: { email: string; rejected: boolean }) {
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setFeedback("");
    setError("");
    try { await action(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Periksa koneksi dan coba lagi."); }
    finally { setBusy(false); }
  }

  return <AuthShell step={rejected ? undefined : 2}>
    <span className="account-icon">{rejected ? <CircleX size={26} aria-hidden="true" /> : <Clock size={26} aria-hidden="true" />}</span>
    <h1>{rejected ? "Pendaftaran ditolak" : "Menunggu persetujuan"}</h1>
    <p>{rejected ? "Hubungi admin instalasi jika ingin menanyakan keputusan ini." : "Admin akan memeriksa pendaftaran Anda. Setelah disetujui, Anda dapat membuka monitoring sensor."}</p>
    <p className="account-notice">{email}</p>
    {feedback && <p role="status">{feedback}</p>}
    {error && <p className="account-notice account-error" role="alert">{error}</p>}
    <div className="account-status-actions">
      {!rejected && <button className="button" disabled={busy} onClick={() => run(async () => {
        const { user } = await requestJSON<AccountSession>("/api/auth/session");
        if (!user) window.location.replace("/login?reason=session");
        else if (user.role === "admin" || user.status === "active") window.location.replace("/monitoring");
        else if (user.status === "rejected") window.location.reload();
        else setFeedback("Pendaftaran Anda masih menunggu persetujuan.");
      })}><RefreshCw size={16} aria-hidden="true" />Periksa status</button>}
      <button className="button secondary" disabled={busy} onClick={() => run(async () => {
        await postJSON("/api/auth/logout");
        window.location.replace("/login");
      })}><LogOut size={16} aria-hidden="true" />Keluar</button>
    </div>
  </AuthShell>;
}

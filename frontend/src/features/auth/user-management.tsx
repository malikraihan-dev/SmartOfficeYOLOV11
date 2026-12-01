"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { Ban, Check, Pencil, RefreshCw, Trash2, UserRoundCheck, UserRoundPlus, X } from "lucide-react";
import { Badge, ConnectionNotice, EmptyState, LoadingState, PageHeader, Panel } from "@/components/ui";
import { mutateJSON, postJSON, timestamp } from "@/lib/api";
import { usePoll } from "@/lib/use-poll";
import type { MemberStatus } from "@/lib/types";

type UserStatus = MemberStatus | "blocked";
type Member = {
  id: string;
  name: string;
  email: string;
  email_verified: 0 | 1;
  status: UserStatus;
  provider: "password" | "google";
  created_at: number;
  decided_by: string | null;
  blocked_by: string | null;
};
type Operation = { kind: "create" } | { kind: "edit" | "approve" | "reject" | "block" | "unblock" | "delete"; member: Member };

const labels = { pending: "Menunggu", active: "Disetujui", rejected: "Ditolak", blocked: "Diblokir" };
const tones = { pending: "amber", active: "green", rejected: "red", blocked: "red" } as const;
const operationLabels = {
  create: "Tambah akun",
  edit: "Edit akun",
  approve: "Setujui pendaftaran",
  reject: "Tolak pendaftaran",
  block: "Blokir akun",
  unblock: "Buka blokir",
  delete: "Hapus akun",
};

export function UserManagement() {
  const { data, loading, error, refresh } = usePoll<{ rows: Member[] }>("/api/auth/users", 12000);
  const audit = usePoll<{ rows: AuditEntry[] }>("/api/auth/users/audit", 12000);
  const [filter, setFilter] = useState<UserStatus | "all">("all");
  const [query, setQuery] = useState("");
  const [operation, setOperation] = useState<Operation | null>(null);
  const [feedback, setFeedback] = useState("");
  const opener = useRef<HTMLElement | null>(null);
  const addButton = useRef<HTMLButtonElement>(null);

  const pending = data?.rows.filter(item => item.status === "pending").length;
  const rows = data?.rows.filter(item => (filter === "all" || filter === item.status) &&
    `${item.name} ${item.email}`.toLowerCase().includes(query.trim().toLowerCase())) ?? [];

  function open(next: Operation) {
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setFeedback("");
    setOperation(next);
  }
  function close() {
    setOperation(null);
    requestAnimationFrame(() => (opener.current?.isConnected ? opener.current : addButton.current)?.focus());
  }

  return <>
    <PageHeader icon={<UserRoundCheck size={21} />} title="User Management" description="Kelola akun pengguna dan akses ke monitoring.">
      <button className="button" type="button" ref={addButton} onClick={() => open({ kind: "create" })}>
        <UserRoundPlus size={16} aria-hidden="true" />Tambah akun
      </button>
      <button className="button secondary" type="button" onClick={refresh}>
        <RefreshCw size={16} aria-hidden="true" />Muat ulang
      </button>
    </PageHeader>
    <ConnectionNotice error={error} retry={refresh} />
    <Panel title="Daftar akun" action={pending !== undefined && <Badge tone={pending ? "amber" : "neutral"}>{pending} menunggu</Badge>}>
      <div className="registration-filters">
        <label>Cari nama atau email<input type="search" value={query} onChange={event => setQuery(event.target.value)} /></label>
        <div className="status-filters">
          <strong id="account-status-label">Status</strong>
          <div className="choice-pills" role="group" aria-labelledby="account-status-label">
            <button type="button" aria-pressed={filter === "all"} onClick={() => setFilter("all")}>Semua status</button>
            {(Object.keys(labels) as UserStatus[]).map(status => <button key={status} type="button" aria-pressed={filter === status} onClick={() => setFilter(status)}>
              <span className={`filter-dot filter-dot-${tones[status]}`} aria-hidden="true" />{labels[status]}
            </button>)}
          </div>
        </div>
      </div>
      {feedback && <p role="status" className="account-notice">{feedback}</p>}
      {loading && !data && <LoadingState />}
      {data && !rows.length && <EmptyState title="Belum ada hasil">{data.rows.length ? "Pilih status lain atau ubah kata pencarian." : "Tambahkan akun atau tunggu pendaftaran mandiri."}</EmptyState>}
      {rows.length > 0 && <ul className="registration-list">{rows.map(item => <li key={item.id}>
        <div className="registration-member">
          <span className="admin-avatar" aria-hidden="true">{item.name.slice(0, 1).toUpperCase()}</span>
          <div><h3>{item.name}</h3><p>{item.email}</p>
            <small>{timestamp(new Date(item.created_at * 1000).toISOString(), true)} · {item.provider === "google" ? "Google" : "Email dan kata sandi"}</small>
            {item.status === "pending" && <small>{item.email_verified ? "Email dikonfirmasi oleh Google" : "Periksa kepemilikan email sebelum menyetujui"}</small>}
            {item.blocked_by && <small>Diblokir oleh {item.blocked_by}</small>}
          </div>
        </div>
        <Badge tone={tones[item.status]}>{labels[item.status]}</Badge>
        <div className="registration-actions">
          {item.status === "pending" && <>
            <button className="button secondary" type="button" onClick={() => open({ kind: "approve", member: item })}><Check size={16} aria-hidden="true" />Setujui</button>
            <button className="button secondary" type="button" onClick={() => open({ kind: "reject", member: item })}><X size={16} aria-hidden="true" />Tolak</button>
          </>}
          <button className="button secondary" type="button" onClick={() => open({ kind: "edit", member: item })}><Pencil size={16} aria-hidden="true" />Edit akun</button>
          <button className="button secondary" type="button" onClick={() => open({ kind: item.status === "blocked" ? "unblock" : "block", member: item })}><Ban size={16} aria-hidden="true" />{item.status === "blocked" ? "Buka blokir" : "Blokir"}</button>
          <button className="button secondary account-delete" type="button" onClick={() => open({ kind: "delete", member: item })}><Trash2 size={16} aria-hidden="true" />Hapus</button>
        </div>
      </li>)}</ul>}
    </Panel>
    <Panel title="Riwayat tindakan admin" description="100 tindakan terbaru pada akun pengguna, termasuk akun yang sudah dihapus.">
      <ConnectionNotice error={audit.error} retry={audit.refresh} />
      {audit.loading && !audit.data && !audit.error && <LoadingState />}
      {audit.data && (audit.data.rows.length ? <ol className="audit-list">{audit.data.rows.map(entry => <li key={entry.id}>
        <strong>{actions[entry.action]} · {entry.member_name}</strong>
        <span>{entry.actor} · {timestamp(new Date(entry.occurred_at * 1000).toISOString(), true)}</span>
      </li>)}</ol> : <EmptyState title="Belum ada tindakan tercatat">Aktivitas baru muncul setelah admin mengubah akun.</EmptyState>)}
    </Panel>
    {operation && <UserDialog operation={operation} close={close} onSaved={message => {
      if (operation.kind === "create") { setFilter("all"); setQuery(""); }
      setFeedback(message);
      refresh();
      audit.refresh();
      close();
    }} />}
  </>;
}

const actions = {
  create: "Tambah akun", edit: "Edit akun", block: "Blokir akun", unblock: "Buka blokir",
  approve: "Setujui pendaftaran", reject: "Tolak pendaftaran", delete: "Hapus akun",
};
type AuditEntry = { id: string; actor: string; member_name: string; occurred_at: number; action: keyof typeof actions };

function UserDialog({ operation, close, onSaved }: { operation: Operation; close: () => void; onSaved: (message: string) => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirm, setConfirm] = useState("");
  const { kind } = operation;
  const member = "member" in operation ? operation.member : null;
  const editing = kind === "create" || kind === "edit";
  const destructive = kind === "delete" || kind === "block" || kind === "reject";

  useEffect(() => { dialog.current?.showModal(); }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || (kind === "delete" && confirm !== "HAPUS")) return;
    setBusy(true);
    setError("");
    const fields = new FormData(event.currentTarget);
    const profile = { name: fields.get("name"), email: fields.get("email"), password: fields.get("password") ?? "" };
    try {
      if (kind === "create") {
        await postJSON("/api/auth/users", profile);
        onSaved("Akun baru disimpan dan aktif.");
      } else if (member) {
        const path = `/api/auth/users/${member.id}`;
        if (kind === "edit") {
          await mutateJSON("PATCH", path, profile);
          onSaved("Perubahan akun disimpan.");
        } else if (kind === "delete") {
          await mutateJSON("DELETE", path);
          onSaved(`${member.name} · Akun dihapus`);
        } else if (kind === "block" || kind === "unblock") {
          await postJSON(`${path}/block`, { blocked: kind === "block" });
          onSaved(`${member.name} · ${kind === "block" ? "Diblokir" : "Blokir dibuka"}`);
        } else {
          const status = kind === "approve" ? "active" : "rejected";
          await postJSON(`/api/auth/registrations/${member.id}/decision`, { status });
          onSaved(`${member.name} · ${labels[status]}`);
        }
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Periksa koneksi dan coba lagi.");
    } finally {
      setBusy(false);
    }
  }

  return <dialog className="user-dialog" ref={dialog} aria-labelledby="user-dialog-title" onCancel={event => {
    event.preventDefault();
    if (!busy) close();
  }}>
    <h2 id="user-dialog-title">{operationLabels[kind]}</h2>
    <form className="account-form" onSubmit={submit}>
      {editing ? <>
        <label>Nama lengkap<input name="name" autoComplete="off" defaultValue={member?.name} minLength={2} maxLength={80} required autoFocus /></label>
        <label>Alamat email<input name="email" type="email" autoComplete="off" defaultValue={member?.email} maxLength={254} readOnly={member?.provider === "google"} required /></label>
        {member?.provider === "google" ? <p className="muted">Email dan kata sandi dikelola melalui akun Google.</p> :
          <label>{kind === "create" ? "Kata sandi" : "Kata sandi baru (opsional)"}
            <input name="password" type="password" autoComplete="new-password" minLength={12} maxLength={128} required={kind === "create"} />
          </label>}
        {kind === "create" && <p className="muted">Akun yang ditambahkan admin langsung aktif.</p>}
      </> : <p>{member?.name} · {member?.email}</p>}
      {kind === "delete" && <label>Ketik HAPUS untuk menghapus akun secara permanen
        <input value={confirm} onChange={event => setConfirm(event.target.value)} autoComplete="off" autoFocus required />
      </label>}
      {kind === "block" && <p className="muted">Sesi aktif akan berakhir dan akun perlu dibuka blokirnya sebelum bisa masuk lagi.</p>}
      {error && <p className="account-notice account-error" role="alert">{error}</p>}
      <div className="user-dialog-actions">
        <button className="button secondary" type="button" onClick={close} disabled={busy}>Batal</button>
        <button className={destructive ? "button danger" : "button"} disabled={busy || (kind === "delete" && confirm !== "HAPUS")}>
          {busy ? "Memproses…" : editing ? "Simpan akun" : kind === "delete" ? "Hapus akun" : "Konfirmasi"}
        </button>
      </div>
    </form>
  </dialog>;
}

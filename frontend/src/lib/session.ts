import "server-only";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { cache } from "react";
import type { AccountSession } from "./types";

export const requireSession = cache(async () => {
  const token = (await cookies()).get("smartoffice_admin")?.value;
  if (!token) redirect("/login");
  let session: AccountSession;
  try {
    const backend = (process.env.SMARTOFFICE_API_URL ?? "http://127.0.0.1:5000").replace(/\/$/, "");
    const response = await fetch(`${backend}/api/auth/session`, {
      cache: "no-store", headers: { Cookie: `smartoffice_admin=${encodeURIComponent(token)}` }, signal: AbortSignal.timeout(8000),
    });
    if (!response.ok) throw new Error("Session check failed");
    session = await response.json();
  } catch { redirect("/login?reason=server"); }
  if (!session.authenticated || !session.user || !session.csrf_token) redirect("/login?reason=session");
  return session.user;
});

export async function requireActiveUser() {
  const user = await requireSession();
  if (user.role === "user" && user.status !== "active") redirect("/account");
  return user;
}

export async function requireAdmin() {
  const user = await requireActiveUser();
  if (user.role !== "admin") redirect("/monitoring");
  return user;
}

import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { AccountStatus } from "@/features/auth/account-status";
import { requireSession } from "@/lib/session";

export const metadata: Metadata = { title: "Status pendaftaran" };

export default async function AccountPage() {
  const user = await requireSession();
  if (user.role === "admin" || user.status === "active") redirect("/monitoring");
  return <AccountStatus email={user.email} rejected={user.status === "rejected"} />;
}

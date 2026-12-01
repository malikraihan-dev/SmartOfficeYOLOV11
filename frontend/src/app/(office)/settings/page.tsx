import type { Metadata } from "next";
import { SettingsPage } from "@/features/settings/settings";
import { requireAdmin } from "@/lib/session";
export const metadata: Metadata = { title: "Pengaturan" };
export default async function Page() { await requireAdmin(); return <SettingsPage />; }

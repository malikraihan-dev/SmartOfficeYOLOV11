import type { Metadata } from "next";
import { ModelsPage } from "@/features/models/models";
import { requireAdmin } from "@/lib/session";
export const metadata: Metadata = { title: "Model" };
export default async function Page() { await requireAdmin(); return <ModelsPage />; }

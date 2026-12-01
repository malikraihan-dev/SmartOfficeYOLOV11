import type { Metadata } from "next";
import { Monitoring } from "@/features/monitoring/monitoring";
import { MemberMonitoring } from "@/features/monitoring/member-monitoring";
import { requireActiveUser } from "@/lib/session";
export const metadata: Metadata = { title: "Monitoring" };
export default async function Page() {
  const user = await requireActiveUser();
  return user.role === "admin" ? <Monitoring /> : <MemberMonitoring />;
}

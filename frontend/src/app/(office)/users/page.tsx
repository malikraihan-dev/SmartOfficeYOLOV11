import type { Metadata } from "next";
import { UserManagement } from "@/features/auth/user-management";
import { requireAdmin } from "@/lib/session";

export const metadata: Metadata = { title: "User Management" };

export default async function UsersPage() {
  await requireAdmin();
  return <UserManagement />;
}

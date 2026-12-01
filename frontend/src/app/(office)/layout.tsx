import { requireActiveUser } from "@/lib/session";
import { OfficeProvider } from "@/components/office-provider";
import { OfficeShell } from "@/components/office-shell";
import { Toaster } from "sonner";

export default async function OfficeLayout({ children }: { children: React.ReactNode }) {
  const user = await requireActiveUser();
  return <><OfficeShell user={user}>{user.role === "admin" ? <OfficeProvider>{children}</OfficeProvider> : children}</OfficeShell>
    <Toaster position="bottom-right" richColors closeButton toastOptions={{ className: "visiair-toast" }} /></>;
}

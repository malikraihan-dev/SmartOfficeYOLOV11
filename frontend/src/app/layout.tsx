import type { Metadata } from "next";
import { GeistSans } from "geist/font/sans";
import "@/styles/tokens.css";
import "./globals.css";
import "@/styles/console.css";
import "@/styles/saas.css";
import "@/styles/visiair.css";
import { BRAND_NAME } from "@/components/brand";
import { MotionProvider } from "@/components/motion";

export const metadata: Metadata = { applicationName: BRAND_NAME, title: { default: BRAND_NAME, template: `%s | ${BRAND_NAME}` }, description: "Monitoring ruang kerja, kamera YOLOv11, dan data lingkungan SCD40." };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="id" className={GeistSans.variable}><body><MotionProvider>{children}</MotionProvider></body></html>;
}

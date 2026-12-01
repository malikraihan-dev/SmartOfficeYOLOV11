import Image from "next/image";
import Link from "next/link";
import mark from "@/app/icon.png";

export const BRAND_NAME = "VisiAir";

export function Brand({ href = "/", className = "", onNavigate }: { href?: string; className?: string; onNavigate?: () => void }) {
  return <Link href={href} onNavigate={onNavigate} className={`brand product-brand ${className}`} aria-label={`${BRAND_NAME} · ${href === "/" ? "Beranda" : "Monitoring"}`}>
    <span className="brand-symbol"><Image src={mark} width={44} height={44} alt="" unoptimized /></span>
    <span className="brand-wordmark">{BRAND_NAME}</span>
  </Link>;
}

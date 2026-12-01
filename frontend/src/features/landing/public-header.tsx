"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { ArrowUpRight, Menu, X } from "lucide-react";
import { Brand } from "@/components/brand";

export function PublicHeader() {
  const [open, setOpen] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const close = () => setOpen(false);
  return <header className="landing-header" onKeyDown={event => {
    if (event.key === "Escape" && open) { close(); menuButton.current?.focus(); }
  }}>
    <Brand />
    <button className="landing-menu" type="button" ref={menuButton} aria-label={open ? "Tutup navigasi situs" : "Buka navigasi situs"}
      aria-expanded={open} aria-controls="public-navigation" onClick={() => setOpen(!open)}>
      {open ? <X size={20} aria-hidden="true" /> : <Menu size={20} aria-hidden="true" />}
    </button>
    <nav id="public-navigation" className={open ? "is-open" : ""} aria-label="Navigasi situs">
      <a href="#fitur" onClick={close}>Fitur</a>
      <a href="#cara-kerja" onClick={close}>Cara kerja</a>
      <a href="#akses" onClick={close}>Akses</a>
      <Link href="/login" className="button secondary" onClick={close}>Masuk <ArrowUpRight size={16} aria-hidden="true" /></Link>
    </nav>
  </header>;
}

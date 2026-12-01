"use client";

import { MotionConfig, type Variants } from "motion/react";

/** Shared motion values so every animated surface moves the same way. */
export const ease = [0.2, 0, 0, 1] as const;

export const stagger: Variants = {
  hidden: {},
  show: { transition: { staggerChildren: 0.08, delayChildren: 0.05 } },
};

export const rise: Variants = {
  hidden: { opacity: 0, y: 16 },
  show: { opacity: 1, y: 0, transition: { duration: 0.6, ease } },
};

/** Honours the visitor's reduced-motion setting: transforms are skipped, fades stay. */
export function MotionProvider({ children }: { children: React.ReactNode }) {
  return <MotionConfig reducedMotion="user">{children}</MotionConfig>;
}

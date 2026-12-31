import type { Transition, Variants } from "motion/react";

/**
 * One place for shared motion tokens. Keep in sync with app/globals.css.
 * Rule: motion explains a change or answers an action. No endless loops.
 */
export const DUR = {
  micro: 0.15,
  small: 0.25,
  medium: 0.4,
  large: 0.6,
} as const;

export const EASE: [number, number, number, number] = [0.16, 1, 0.3, 1];
export const EASE_IN_OUT: [number, number, number, number] = [0.76, 0, 0.24, 1];

export const SPRING = {
  /** money bar segments and layout moves */
  bar: { type: "spring", stiffness: 320, damping: 34, mass: 0.9 },
  /** slide-over drawers */
  drawer: { type: "spring", stiffness: 380, damping: 40, mass: 0.9 },
  /** small pop feedback (chips, badges) */
  pop: { type: "spring", stiffness: 500, damping: 28, mass: 0.7 },
  /** soft, slower settles (cards, lists) */
  soft: { type: "spring", stiffness: 210, damping: 26, mass: 1 },
} satisfies Record<string, Transition>;

export function tween(duration: number = DUR.medium, delay = 0): Transition {
  return { duration, ease: EASE, delay };
}

/** Spring when motion is allowed, instant when the user asked for less motion. */
export function springOrNone(prefersReduced: boolean | null, spring: Transition = SPRING.bar): Transition {
  return prefersReduced ? { duration: 0 } : spring;
}

/** Staggered first reveal for lists. Step = 60ms, rise 16px. */
export const revealParent: Variants = {
  hidden: {},
  show: {
    transition: { staggerChildren: 0.06, delayChildren: 0.04 },
  },
};

export const revealChild: Variants = {
  hidden: { opacity: 0, y: 16 },
  show: {
    opacity: 1,
    y: 0,
    transition: { duration: DUR.large, ease: EASE },
  },
};

export const fadeChild: Variants = {
  hidden: { opacity: 0 },
  show: { opacity: 1, transition: { duration: DUR.medium, ease: EASE } },
};

/** Page transition (used by app/template.tsx). */
export const pageEnter: Variants = {
  hidden: { opacity: 0, y: 8 },
  show: { opacity: 1, y: 0, transition: { duration: 0.35, ease: EASE } },
};

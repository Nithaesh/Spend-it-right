/** Shared money-bar helpers. The colours also live in globals.css (--seg-1..--seg-4). */

export interface MoneySegment {
  /** Stable identity of the creator. Used as the React key so a slice keeps its shape across plans. */
  key: string;
  /** Display label. On the landing page this is "Creator A". */
  label: string;
  amount: number;
  posts: number;
  low: number;
  high: number;
  /** Audit risk, 0..1. Shown as an amber cap when it is 0.35 or more. */
  risk?: number | null;
}

/**
 * One accent hue (#4C7DFF), four lightness steps. Canvas (dot story) and DOM
 * (MoneyBar) draw the same hex values so the hand-off between them is seamless.
 */
export const SEGMENT_COLORS = ["#9AB2FF", "#6E93FF", "#4C7DFF", "#3559C9"] as const;

export function colorIndex(key: string): number {
  let h = 0;
  for (let i = 0; i < key.length; i++) h = (h * 31 + key.charCodeAt(i)) >>> 0;
  return h % SEGMENT_COLORS.length;
}

export function segmentColor(key: string): string {
  return SEGMENT_COLORS[colorIndex(key)];
}

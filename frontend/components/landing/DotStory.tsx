"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AnimatePresence,
  motion,
  useMotionValueEvent,
  useReducedMotion,
  useScroll,
  useTransform,
} from "motion/react";
import { MoneyBar } from "@/components/money/MoneyBar";
import { DATASET, DEFAULT_PLAN_INDEX, EXAMPLE_PLANS, planToSegments } from "@/lib/examplePlans";
import { SEGMENT_COLORS, colorIndex } from "@/lib/money";
import { formatINR } from "@/lib/format";
import { DUR, EASE } from "@/lib/motion";

const PLAN = EXAMPLE_PLANS[DEFAULT_PLAN_INDEX];
const SEGMENTS = planToSegments(PLAN);
const TOTAL_DOTS = DATASET.creators;
const CHOSEN = PLAN.creators.length;

const STEPS = [
  {
    title: `${TOTAL_DOTS.toLocaleString("en-IN")} creators. One budget.`,
    body: "We look at every public creator in the dataset before we offer anyone a rupee.",
  },
  {
    title: `${CHOSEN} of them make the cut.`,
    body: `The rest stay out. Brief fit, recent posting and audit risk decide who is eligible at ${formatINR(
      PLAN.budget
    )}.`,
  },
  {
    title: "Each slice follows the cost.",
    body: "A creator who costs more gets a wider slice. Money the plan does not spend stays visible on the right.",
  },
  {
    title: "This is the plan in one bar.",
    body: "Hover or tap a slice to see the creator, the posts, the cost and the likely range.",
  },
];

function clamp01(v: number): number {
  return v < 0 ? 0 : v > 1 ? 1 : v;
}

function easeInOut(t: number): number {
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
}

/** Small deterministic random helper so the dot field is the same on every visit. */
function mulberry32(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

interface Dot {
  x: number;
  y: number;
  chosen: boolean;
  /** Target position inside the money bar (chosen dots only). */
  tx: number;
  ty: number;
  color: string;
}

interface Geometry {
  w: number;
  h: number;
  narrow: boolean;
  pad: number;
  padTop: number;
  barTop: number;
  barH: number;
  barW: number;
  dotR: number;
  dots: Dot[];
}

function buildGeometry(w: number, h: number): Geometry {
  const narrow = w < 640;
  const pad = Math.max(20, Math.min(96, Math.round(w * 0.05)));
  const barH = narrow ? 56 : 80;
  const barTop = Math.round(h * (narrow ? 0.6 : 0.56));
  const barW = w - pad * 2;
  const padTop = narrow ? 86 : 104;
  const dotR = Math.max(1.4, Math.min(3.2, w / 520));

  const left = pad;
  const right = w - pad;
  const top = narrow ? 250 : 280;
  const bottom = h - 40;
  const cols = Math.max(1, Math.round(Math.sqrt((TOTAL_DOTS * (right - left)) / Math.max(1, bottom - top))));
  const rows = Math.ceil(TOTAL_DOTS / cols);
  const cw = (right - left) / cols;
  const ch = (bottom - top) / rows;

  const rng = mulberry32(20261002);

  // Chosen dots: spread evenly through the field, sorted left to right.
  const chosenIndices = new Set<number>();
  for (let j = 0; j < CHOSEN; j++) {
    chosenIndices.add(Math.min(TOTAL_DOTS - 1, Math.floor(((j + 0.5) * TOTAL_DOTS) / CHOSEN)));
  }

  // Bar segments in pixels, used to colour each chosen dot for its slice.
  const segEnds: Array<{ end: number; color: string }> = [];
  let cursor = pad;
  for (const seg of SEGMENTS) {
    const segW = (seg.amount / PLAN.budget) * barW;
    cursor += segW;
    segEnds.push({ end: cursor, color: SEGMENT_COLORS[colorIndex(seg.key)] });
  }
  const spentPx = Math.min(1, PLAN.spent / PLAN.budget) * barW;
  const barCenterY = barTop + barH / 2;

  const dots: Dot[] = [];
  let chosenOrder = 0;
  for (let i = 0; i < TOTAL_DOTS; i++) {
    const col = i % cols;
    const row = Math.floor(i / cols);
    const x = left + (col + 0.5 + (rng() - 0.5) * 0.72) * cw;
    const y = top + (row + 0.5 + (rng() - 0.5) * 0.72) * ch;
    const isChosen = chosenIndices.has(i);
    let tx = x;
    let ty = y;
    let color: string = SEGMENT_COLORS[2];
    if (isChosen) {
      // Spread chosen dots from left to right inside the spent part of the bar.
      tx = pad + ((chosenOrder + 0.5) / CHOSEN) * spentPx;
      const hit = segEnds.find((s) => tx <= s.end) ?? segEnds[segEnds.length - 1];
      color = hit?.color ?? SEGMENT_COLORS[2];
      ty = barCenterY;
      chosenOrder += 1;
    }
    dots.push({ x, y, chosen: isChosen, tx, ty, color });
  }

  return { w, h, narrow, pad, padTop, barTop, barH, barW, dotR, dots };
}

/* -------------------------------------------------------------------------- */
/* Static version for reduced motion: no canvas, no scrolling story            */
/* -------------------------------------------------------------------------- */

function StaticStory() {
  return (
    <section id="story" className="border-b border-line" aria-label="How a budget becomes one bar">
      <div className="shell py-16 sm:py-20">
        <p className="text-[13px] text-muted-2">The plan at {formatINR(PLAN.budget)}, in three steps</p>
        <ol className="mt-6 grid grid-cols-1 gap-x-10 gap-y-6 md:grid-cols-3">
          {STEPS.slice(0, 3).map((s, i) => (
            <li key={s.title} className="border-t border-line pt-4">
              <span className="num text-[13px] text-muted-2">Step {i + 1}</span>
              <h2 className="display-md mt-2 text-ink">{s.title}</h2>
              <p className="body-text mt-2 text-muted">{s.body}</p>
            </li>
          ))}
        </ol>
        <div className="mt-12">
          <MoneyBar
            budget={PLAN.budget}
            segments={SEGMENTS}
            spent={PLAN.spent}
            remaining={PLAN.remaining}
            size="lg"
            caption={`Example plan at ${formatINR(PLAN.budget)}`}
          />
        </div>
      </div>
    </section>
  );
}

/* -------------------------------------------------------------------------- */
/* Scroll-driven version: 1,073 dots narrow to the chosen ones, then form the bar */
/* -------------------------------------------------------------------------- */

function AnimatedStory() {
  const sectionRef = useRef<HTMLElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const progressRef = useRef(0);
  const dirtyRef = useRef(true);
  const drawRef = useRef<(p: number) => void>(() => {});

  const { scrollYProgress } = useScroll({
    target: sectionRef,
    offset: ["start start", "end end"],
  });
  // The real (interactive) MoneyBar takes over from the canvas between 84% and 92%.
  const barOpacity = useTransform(scrollYProgress, [0.84, 0.92], [0, 1]);

  const [size, setSize] = useState({ w: 0, h: 0 });
  const [step, setStep] = useState(0);

  // Measure the sticky stage.
  useEffect(() => {
    const el = stageRef.current;
    if (!el) return;
    const measure = () => {
      const r = el.getBoundingClientRect();
      const w = Math.round(r.width);
      const h = Math.round(r.height);
      setSize((prev) => (prev.w === w && prev.h === h ? prev : { w, h }));
      dirtyRef.current = true;
    };
    // ResizeObserver fires once on observe. The timeout is a fallback for hidden tabs,
    // where the browser holds back ResizeObserver until the page becomes visible again.
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    const fallback = window.setTimeout(measure, 250);
    return () => {
      ro.disconnect();
      window.clearTimeout(fallback);
    };
  }, []);

  const geom = useMemo<Geometry | null>(
    () => (size.w > 0 && size.h > 0 ? buildGeometry(size.w, size.h) : null),
    [size]
  );

  // Build the draw function whenever the geometry changes.
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!geom || !canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(geom.w * dpr);
    canvas.height = Math.round(geom.h * dpr);

    const { w: W, h: H, pad, barTop, barH, barW, dotR, dots } = geom;
    const TAU = Math.PI * 2;

    drawRef.current = (p: number) => {
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, W, H);

      const out = clamp01((p - 0.84) / 0.08);
      if (out >= 1) return; // the live bar now covers this area

      const select = clamp01((p - 0.16) / 0.14); // dots narrow to the chosen ones
      const fly = easeInOut(clamp01((p - 0.44) / 0.34)); // chosen dots move into the bar
      const solid = clamp01((p - 0.66) / 0.16); // bar slices appear
      const master = 1 - out;

      // 1. Everyone else dims, then fades.
      ctx.fillStyle = "#F2F4F8";
      const restAlpha = (0.8 - 0.66 * select) * (1 - 0.55 * fly);
      for (const d of dots) {
        if (d.chosen) continue;
        ctx.globalAlpha = restAlpha * master;
        ctx.beginPath();
        ctx.arc(d.x, d.y, dotR, 0, TAU);
        ctx.fill();
      }

      // 2a. At the start, chosen dots look like every other dot.
      if (select < 0.999) {
        ctx.fillStyle = "#F2F4F8";
        for (const d of dots) {
          if (!d.chosen) continue;
          ctx.globalAlpha = 0.8 * (1 - select) * (1 - solid) * master;
          ctx.beginPath();
          ctx.arc(d.x, d.y, dotR, 0, TAU);
          ctx.fill();
        }
      }

      // 2b. Chosen dots glow in accent, then travel to their slice.
      for (const d of dots) {
        if (!d.chosen) continue;
        const alpha = select * (1 - solid) * master;
        if (alpha <= 0.01) continue;
        const x = d.x + (d.tx - d.x) * fly;
        const y = d.y + (d.ty - d.y) * fly;
        const r = dotR * (1 + 0.8 * select) * (1 - 0.45 * fly);
        ctx.globalAlpha = alpha;
        ctx.fillStyle = fly > 0.02 ? d.color : SEGMENT_COLORS[2];
        ctx.beginPath();
        ctx.arc(x, y, r, 0, TAU);
        ctx.fill();
      }

      // 3. The bar track, slices and the unspent slot.
      if (solid > 0) {
        ctx.globalAlpha = solid * master;

        ctx.beginPath();
        ctx.roundRect(pad, barTop, barW, barH, 10);
        ctx.fillStyle = "#111318";
        ctx.fill();
        ctx.strokeStyle = "#23262F";
        ctx.lineWidth = 1;
        ctx.stroke();

        let cursor = pad;
        for (const seg of SEGMENTS) {
          const segW = (seg.amount / PLAN.budget) * barW;
          const sliceW = Math.max(0, segW - 2);
          if (sliceW > 0.5) {
            ctx.beginPath();
            ctx.roundRect(cursor + 1, barTop + 4, sliceW, barH - 8, 6);
            ctx.fillStyle = SEGMENT_COLORS[colorIndex(seg.key)];
            ctx.fill();
          }
          cursor += segW;
        }

        const unspentW = Math.max(0, (PLAN.remaining / PLAN.budget) * barW);
        if (unspentW > 2) {
          ctx.save();
          ctx.beginPath();
          ctx.rect(pad + barW - unspentW, barTop, unspentW, barH);
          ctx.clip();
          ctx.strokeStyle = "rgba(242,244,248,0.18)";
          ctx.lineWidth = 1;
          ctx.beginPath();
          for (let x = pad + barW - unspentW - barH; x < pad + barW + barH; x += 7) {
            ctx.moveTo(x, barTop + barH);
            ctx.lineTo(x + barH, barTop);
          }
          ctx.stroke();
          ctx.restore();
        }
      }

      ctx.globalAlpha = 1;
    };

    dirtyRef.current = true;
  }, [geom]);

  // Track scroll progress; update the caption step only when it changes.
  useMotionValueEvent(scrollYProgress, "change", (v) => {
    progressRef.current = v;
    dirtyRef.current = true;
    const next = v < 0.16 ? 0 : v < 0.44 ? 1 : v < 0.84 ? 2 : 3;
    setStep((s) => (s === next ? s : next));
  });

  // Read the starting progress (for reloads in the middle of the page).
  useEffect(() => {
    progressRef.current = scrollYProgress.get();
    dirtyRef.current = true;
  }, [scrollYProgress]);

  // Draw on a requestAnimationFrame loop only while the story is on screen.
  useEffect(() => {
    const section = sectionRef.current;
    if (!section) return;
    let raf = 0;
    let running = false;

    const loop = () => {
      if (dirtyRef.current) {
        dirtyRef.current = false;
        drawRef.current(progressRef.current);
      }
      raf = requestAnimationFrame(loop);
    };
    const start = () => {
      if (running) return;
      running = true;
      raf = requestAnimationFrame(loop);
    };
    const stop = () => {
      running = false;
      cancelAnimationFrame(raf);
    };

    const io = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        if (entry?.isIntersecting) {
          dirtyRef.current = true;
          start();
        } else {
          stop();
        }
      },
      { threshold: 0.02 }
    );
    io.observe(section);
    return () => {
      io.disconnect();
      stop();
    };
  }, []);

  const overlayActive = step >= 3;
  const pad = geom?.pad ?? 24;
  const padTop = geom?.padTop ?? 96;
  const caption = STEPS[step] ?? STEPS[0];

  return (
    <section
      id="story"
      ref={sectionRef}
      aria-label="How a budget becomes one bar"
      className="relative h-[300vh] border-b border-line"
    >
      <div ref={stageRef} className="sticky top-0 h-[100svh] w-full overflow-hidden">
        <canvas ref={canvasRef} className="absolute inset-0 h-full w-full" aria-hidden="true" />

        {/* Captions for each phase */}
        <div
          className="pointer-events-none absolute inset-x-0 top-0 z-10"
          style={{ paddingLeft: pad, paddingRight: pad, paddingTop: padTop }}
        >
          <AnimatePresence mode="wait" initial={false}>
            <motion.div
              key={step}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: DUR.small, ease: EASE }}
              className="max-w-[560px]"
            >
              <h2 className="display-lg max-w-[18ch] text-ink">{caption.title}</h2>
              <p className="body-text mt-3 max-w-[46ch] text-muted">{caption.body}</p>
            </motion.div>
          </AnimatePresence>
        </div>

        {/* The live money bar, positioned to match the canvas bar exactly */}
        <motion.div
          className="absolute z-20"
          style={{
            left: pad,
            right: pad,
            top: geom?.barTop ?? 0,
            opacity: barOpacity,
            pointerEvents: overlayActive ? "auto" : "none",
          }}
          aria-hidden={!overlayActive}
          inert={!overlayActive}
        >
          <MoneyBar
            budget={PLAN.budget}
            segments={SEGMENTS}
            spent={PLAN.spent}
            remaining={PLAN.remaining}
            size="lg"
            showLegend={false}
          />
        </motion.div>
      </div>
    </section>
  );
}

export function DotStory() {
  const reduce = useReducedMotion();
  // Static states instead of the dot story when the visitor asks for less motion.
  return reduce ? <StaticStory /> : <AnimatedStory />;
}

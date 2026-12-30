import type { Metadata } from "next";
import Link from "next/link";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Spend It Right — AI Influencer Budget Planner",
  description: "Stress-testable creator investment planning with LightGBM, CQR, Campaign Auditor, and PuLP MILP.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="min-h-full bg-slate-950 text-slate-100 flex flex-col">
        <header className="border-b border-slate-800 bg-slate-900/80 backdrop-blur sticky top-0 z-30">
          <div className="max-w-[1440px] mx-auto px-6 py-3 flex items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2.5">
                <span className="inline-block w-2.5 h-2.5 rounded-full bg-emerald-400" />
                <span className="font-semibold tracking-tight text-lg text-white">Spend It Right</span>
              </div>
              <p className="text-xs text-slate-400">
                Most tools say who looks popular. We say what your money is likely to buy, what could go wrong, and what would change our mind.
              </p>
            </div>
            <nav className="flex items-center gap-2 text-sm">
              <Link href="/" className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-100 transition">
                Campaign Workspace
              </Link>
              <Link href="/analytics" className="px-3 py-1.5 rounded-lg bg-slate-800/60 hover:bg-slate-700 text-slate-300 transition">
                Model Scoreboards &amp; Backtest
              </Link>
            </nav>
          </div>
        </header>
        <main className="flex-1 max-w-[1440px] w-full mx-auto px-6 py-6">{children}</main>
      </body>
    </html>
  );
}

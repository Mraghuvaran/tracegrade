import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";

import "./globals.css";

const instrumentSerif = localFont({
  src: "../public/fonts/InstrumentSerif-Regular.ttf",
  weight: "400",
  style: "normal",
  display: "swap",
  variable: "--font-instrument-serif",
  preload: true,
});

export const metadata: Metadata = {
  title: "Tracegrade — Evidence for AI agent evaluations",
  description:
    "Open-source evaluation infrastructure for AI agents. Execution-graded tasks, repeated trials, confidence intervals, ICC reliability, regression gates, and one self-describing run artifact.",
  keywords: [
    "agent evaluation",
    "agent evals",
    "LLM evaluation",
    "AI agents",
    "evaluation infrastructure",
    "confidence intervals",
    "ICC reliability",
    "TOST equivalence",
    "Python",
  ],
  openGraph: {
    title: "Tracegrade — A number is not evidence",
    description:
      "Execution-graded agent evaluation with confidence intervals, ICC reliability, regression gates, and a self-describing run artifact.",
    type: "website",
  },
  twitter: {
    card: "summary",
    title: "Tracegrade — A number is not evidence",
    description:
      "Execution-graded agent evaluation with confidence intervals, ICC reliability, regression gates, and a self-describing run artifact.",
  },
};

export const viewport: Viewport = {
  themeColor: "#080a09",
  colorScheme: "dark",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className={instrumentSerif.variable}>
      <body>{children}</body>
    </html>
  );
}

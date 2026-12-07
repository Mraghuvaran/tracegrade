import type { Metadata } from "next";

import "./globals.css";

export const metadata: Metadata = {
  title: "Tracegrade - trajectory evals for AI agents",
  description:
    "Open-source Python framework for evaluating AI agents: grade tool calls, step efficiency, and final answers; run multiple trials; gate regressions in CI with confidence intervals.",
  keywords: ["agent evals", "LLM evaluation", "AI agents", "eval framework", "Python"],
  openGraph: {
    title: "Tracegrade - trajectory evals for AI agents",
    description:
      "Grade the whole trajectory, not just the answer. Open-source agent evals with pass@k, pass^k, and CI regression gates.",
    type: "website",
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}

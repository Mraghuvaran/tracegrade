"use client";

import { useEffect, useRef, useState } from "react";

import { CheckIcon, CopyIcon } from "./icons";

type CopyState = "idle" | "copied" | "failed";

type CopyButtonProps = {
  text: string;
  label?: string;
};

function legacyCopy(text: string): boolean {
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.style.position = "fixed";
  area.style.top = "0";
  area.style.left = "0";
  area.style.opacity = "0";
  document.body.appendChild(area);
  area.select();
  let copied = false;
  try {
    copied = document.execCommand("copy");
  } catch {
    copied = false;
  }
  document.body.removeChild(area);
  return copied;
}

export function CopyButton({ text, label }: CopyButtonProps) {
  const [state, setState] = useState<CopyState>("idle");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, []);

  async function copy() {
    if (timer.current) clearTimeout(timer.current);

    let copied = false;
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
        copied = true;
      } else {
        copied = legacyCopy(text);
      }
    } catch {
      copied = legacyCopy(text);
    }

    setState(copied ? "copied" : "failed");
    timer.current = setTimeout(() => setState("idle"), 1800);
  }

  const visual = state === "copied" ? "Copied" : state === "failed" ? "Retry" : "Copy";
  const announcement =
    state === "copied"
      ? "Copied to clipboard"
      : state === "failed"
        ? "Could not copy automatically. Select the command and copy it manually."
        : "";

  return (
    <span className="copy-wrap">
      <button
        className="copy-btn"
        type="button"
        onClick={copy}
        aria-label={label ?? "Copy command"}
      >
        {state === "copied" ? (
          <CheckIcon aria-hidden="true" />
        ) : (
          <CopyIcon aria-hidden="true" />
        )}
        <span aria-hidden="true">{visual}</span>
      </button>
      <span className="sr-only" role="status" aria-live="polite">
        {announcement}
      </span>
    </span>
  );
}

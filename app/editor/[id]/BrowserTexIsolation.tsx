"use client";

import { useLayoutEffect } from "react";

export function BrowserTexIsolation() {
  useLayoutEffect(() => {
    if (window.crossOriginIsolated ||
        !window.isSecureContext || (navigator.hardwareConcurrency || 1) < 4) return;

    // A soft navigation cannot change the document's cross-origin isolation policy.
    const entry = performance.getEntriesByType("navigation")[0];
    if (entry && !/^\/editor(?:\/|$)/.test(new URL(entry.name).pathname)) window.location.reload();
  }, []);

  return null;
}

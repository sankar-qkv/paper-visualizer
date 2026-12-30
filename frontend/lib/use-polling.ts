import { useEffect, useRef } from "react";

const EVERY = 3000; // milliseconds

/** Repeat a request while something is not finished. It pauses in a hidden tab and never asks twice at once. */
export function usePolling(active: boolean, ask: () => Promise<void>) {
  const latest = useRef(ask);
  useEffect(() => {
    latest.current = ask;
  });
  useEffect(() => {
    if (!active) return;
    let asking = false;
    const timer = setInterval(async () => {
      if (asking || document.hidden) return;
      asking = true;
      await latest.current().finally(() => (asking = false));
    }, EVERY);
    return () => clearInterval(timer);
  }, [active]);
}

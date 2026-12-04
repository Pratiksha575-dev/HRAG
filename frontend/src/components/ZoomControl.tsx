import { useEffect, useState } from "react";

/* Visible zoom buttons for the desktop app, beside Ctrl +, Ctrl - and Ctrl 0. In a web browser the browser's own zoom
 * does the job, so nothing is shown there. */
export default function ZoomControl({ className = "flex items-center" }: { className?: string }) {
  const [factor, setFactor] = useState(1);
  const bridge = window.hrag;
  useEffect(() => {
    bridge?.zoom?.("get").then(setFactor);
    return bridge?.onZoom?.(setFactor);
  }, []);
  if (!bridge?.zoom) return null;
  const b = "rounded px-1.5 py-1 text-slate-400 hover:bg-ink-800 hover:text-white";
  return (
    <div className={`text-xs ${className}`} role="group" aria-label="Zoom">
      <button className={b} onClick={() => bridge.zoom!("out").then(setFactor)} title="Zoom out (Ctrl -)" aria-label="Zoom out">A&minus;</button>
      <button className={`${b} tabular-nums`} onClick={() => bridge.zoom!("reset").then(setFactor)} title="Normal size (Ctrl 0)">{Math.round(factor * 100)}%</button>
      <button className={b} onClick={() => bridge.zoom!("in").then(setFactor)} title="Zoom in (Ctrl +)" aria-label="Zoom in">A+</button>
    </div>
  );
}

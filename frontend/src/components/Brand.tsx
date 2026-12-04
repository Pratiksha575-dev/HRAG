/* The application's own marks: HRAG (the whole project) and VYOMA (the assistant in the chat). The organisation's
 * name and emblem are data and shown quietly beside these. */

export const BOT_NAME = "VYOMA";

/** HRAG: one node above three, a hierarchy. */
export const ProductMark = ({ className = "h-10 w-10" }: { className?: string }) => (
  <svg viewBox="0 0 40 40" aria-hidden className={`shrink-0 ${className}`}>
    <rect x="1" y="1" width="38" height="38" rx="3" fill="none" stroke="rgb(var(--mark))" strokeWidth="1.5" />
    <path d="M20 14v6M10 26v-6h20v6M20 20v6" fill="none" stroke="currentColor" strokeWidth="1.6" />
    <rect x="16.5" y="7.5" width="7" height="7" rx="1" fill="rgb(var(--mark))" />
    {[10, 20, 30].map(x => <rect key={x} x={x - 3} y="26" width="6" height="6" rx="1" fill="currentColor" />)}
  </svg>
);

/** VYOMA, "the sky": an open horizon with the places knowledge comes from. */
export const BotMark = ({ className = "h-9 w-9" }: { className?: string }) => (
  <svg viewBox="0 0 40 40" aria-hidden className={`shrink-0 ${className}`}>
    <circle cx="20" cy="20" r="19" fill="rgb(var(--ink-900))" />
    <path d="M7 26a13 13 0 0 1 26 0" fill="none" stroke="rgb(var(--mark))" strokeWidth="1.8" strokeLinecap="round" />
    <path d="M13 26a7 7 0 0 1 14 0" fill="none" stroke="#fff" strokeOpacity=".75" strokeWidth="1.6" strokeLinecap="round" />
    <circle cx="20" cy="26" r="2.2" fill="#fff" />
    <circle cx="11" cy="13" r="1.3" fill="#fff" /><circle cx="29" cy="14" r="1.1" fill="rgb(var(--mark))" /><circle cx="21" cy="8" r="1" fill="#fff" fillOpacity=".7" />
  </svg>
);

/** "Dr. Meera Rao" is greeted as "Dr. Rao", "Anita Das" as "Anita". */
export function friendlyName(full: string | null | undefined, username: string): string {
  if (!full) return username;
  const words = full.split(/\s+/).filter(Boolean);
  if (/^(dr|mr|mrs|ms|prof|shri|smt)\.?$/i.test(words[0])) return words.length > 1 ? `${words[0]} ${words[words.length - 1]}` : full;
  return words[0];
}

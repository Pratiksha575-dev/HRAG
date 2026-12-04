/** Moving between screens, optionally carrying something to do on arrival. */
export type Tab = "home" | "chat" | "explore" | "upload" | "access" | "admin" | "audit";
export interface Intent {
  n: number;                 // distinguishes two requests with the same content
  ask?: string;              // chat: send this question
  session?: string;          // chat: open this conversation
  unit?: string;             // explorer: select this unit
  dept?: string;             // explorer: select this department
  find?: string;             // administration: search for this person or place
  section?: string;          // administration, requests and grants: open this tab
  viewDoc?: { id: string; filename: string };
}
export type Go = (tab: Tab, intent?: Omit<Intent, "n">) => void;

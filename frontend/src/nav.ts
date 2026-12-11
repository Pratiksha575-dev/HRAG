/** Moving between screens, optionally carrying something to do on arrival. */
export type Tab = "home" | "chat" | "explore" | "upload" | "analyse" | "access" | "admin" | "audit";
/** A project or a file chosen to ask about: the chat then answers from that alone. */
export interface ChatFocus { kind: "document" | "project"; id: string; name: string }
export interface Intent {
  n: number;                 // distinguishes two requests with the same content
  ask?: string;              // chat: send this question
  session?: string;          // chat: open this conversation
  focus?: ChatFocus;         // chat: start a new conversation about this project or file
  unit?: string;             // explorer: select this unit
  dept?: string;             // explorer: select this department; documents: show this department's files
  project?: string;          // documents: unfold this project's files
  find?: string;             // administration: search for this person or place
  section?: string;          // administration, requests and grants: open this tab
  analyse?: { id: string; filename: string };   // analyse: a stored CSV or Excel file
  viewDoc?: { id: string; filename: string };
}
export type Go = (tab: Tab, intent?: Omit<Intent, "n">) => void;

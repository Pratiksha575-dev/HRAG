/// <reference types="vite/client" />
interface Window {
  hrag?: {
    getConfig(): Promise<{ serverUrl?: string; certFingerprint?: string }>;
    setConfig(c: { serverUrl: string; certFingerprint?: string }): Promise<{ serverUrl: string; certFingerprint: string }>;
    zoom?(action: "in" | "out" | "reset" | "get"): Promise<number>;
    onZoom?(fn: (factor: number) => void): () => void;
  };
}

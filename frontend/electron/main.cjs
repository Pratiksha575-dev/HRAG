// Electron shell. Holds NO secrets and NO permission logic: it only stores the server address and
// (optionally) the pinned SHA-256 fingerprint of the server's self-signed certificate.
const { app, BrowserWindow, ipcMain, shell } = require("electron");
const fs = require("fs");
const path = require("path");

const cfgFile = () => path.join(app.getPath("userData"), "client-config.json");
function readCfg() {
  try { return JSON.parse(fs.readFileSync(cfgFile(), "utf8")); } catch { return {}; }
}
function writeCfg(c) { fs.writeFileSync(cfgFile(), JSON.stringify(c, null, 2)); }

ipcMain.handle("cfg:get", () => readCfg());
ipcMain.handle("cfg:set", (_e, c) => {
  const clean = {
    serverUrl: String(c.serverUrl || "").replace(/\/+$/, ""),
    certFingerprint: String(c.certFingerprint || "").trim().toUpperCase(),
  };
  if (!/^https?:\/\/[^\s]+$/.test(clean.serverUrl)) throw new Error("Server address must start with http:// or https://");
  writeCfg(clean);
  return clean;
});

// HTTPS on the LAN with a self-signed / internal-CA certificate: accept ONLY a certificate whose
// fingerprint equals the one the user pinned in settings. Anything else is rejected.
app.on("certificate-error", (event, _wc, url, _err, certificate, callback) => {
  const cfg = readCfg();
  // Electron reports "sha256/<base64>"; users paste hex (AB:CD:...) from openssl/Windows. Compare as base64.
  const toB64 = (s) => {
    s = (s || "").trim().replace(/^sha256[/=]/i, "");
    const hex = s.replace(/[:\s]/g, "");
    return /^[0-9a-fA-F]{64}$/.test(hex) ? Buffer.from(hex, "hex").toString("base64") : s;
  };
  if (process.env.HRAG_DEBUG_CERT) console.log("certificate-error", url, _err, certificate.fingerprint, "pinned:", cfg.certFingerprint);
  const pinned = toB64(cfg.certFingerprint);
  const actual = toB64(certificate.fingerprint);
  if (cfg.serverUrl && url.startsWith(cfg.serverUrl) && pinned && pinned === actual) {
    event.preventDefault();
    callback(true);
  } else {
    callback(false);
  }
});

// Zoom. Electron's built-in shortcut is Ctrl+Shift+= only, so "Ctrl +" appeared dead after zooming out. Handle every
// usual key (and Ctrl + mouse wheel) here and remember the choice.
const zoomFile = () => path.join(app.getPath("userData"), "zoom.json");
const clampZoom = (z) => Math.min(2, Math.max(0.6, Math.round((Number(z) || 1) * 10) / 10));
function readZoom() {
  try { return clampZoom(JSON.parse(fs.readFileSync(zoomFile(), "utf8")).factor); } catch { return 1; }
}
function applyZoom(wc, action) {
  const now = wc.getZoomFactor();
  const next = action === "in" ? clampZoom(now + 0.1) : action === "out" ? clampZoom(now - 0.1) : action === "reset" ? 1 : clampZoom(now);
  wc.setZoomFactor(next);
  try { fs.writeFileSync(zoomFile(), JSON.stringify({ factor: next })); } catch { /* zoom still applies */ }
  wc.send("zoom:changed", next);
  return next;
}
ipcMain.handle("zoom", (e, action) => applyZoom(e.sender, ["in", "out", "reset"].includes(action) ? action : "get"));

function createWindow() {
  const win = new BrowserWindow({
    width: 1280, height: 820, title: "HRAG",
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true, nodeIntegration: false, sandbox: true,
    },
  });
  win.setMenuBarVisibility(false);
  win.maximize();
  const wc = win.webContents;
  wc.on("before-input-event", (event, input) => {
    if (input.type !== "keyDown" || !(input.control || input.meta) || input.alt) return;
    const action = ["+", "="].includes(input.key) ? "in" : ["-", "_"].includes(input.key) ? "out" : input.key === "0" ? "reset" : null;
    if (action) { event.preventDefault(); applyZoom(wc, action); }
  });
  wc.on("zoom-changed", (_e, direction) => applyZoom(wc, direction === "in" ? "in" : "out"));
  wc.on("did-finish-load", () => { wc.setZoomFactor(readZoom()); wc.send("zoom:changed", readZoom()); });
  win.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: "deny" }; });
  if (process.env.HRAG_DEV_URL) win.loadURL(process.env.HRAG_DEV_URL);
  else win.loadFile(path.join(__dirname, "..", "dist", "index.html"));
}

app.whenReady().then(createWindow);
app.on("window-all-closed", () => app.quit());

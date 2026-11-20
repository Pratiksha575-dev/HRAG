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
  const pinned = (cfg.certFingerprint || "").replace(/^SHA256\//i, "");
  const actual = (certificate.fingerprint || "").replace(/^sha256\//i, "");
  const norm = (s) => s.replace(/[:\s]/g, "").toUpperCase();
  if (cfg.serverUrl && url.startsWith(cfg.serverUrl) && pinned && norm(pinned) === norm(actual)) {
    event.preventDefault();
    callback(true);
  } else {
    callback(false);
  }
});

function createWindow() {
  const win = new BrowserWindow({
    width: 1280, height: 820, title: "HRAG",
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true, nodeIntegration: false, sandbox: true,
    },
  });
  win.setMenuBarVisibility(false);
  win.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: "deny" }; });
  if (process.env.HRAG_DEV_URL) win.loadURL(process.env.HRAG_DEV_URL);
  else win.loadFile(path.join(__dirname, "..", "dist", "index.html"));
}

app.whenReady().then(createWindow);
app.on("window-all-closed", () => app.quit());

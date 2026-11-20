const { contextBridge, ipcRenderer } = require("electron");
contextBridge.exposeInMainWorld("hrag", {
  getConfig: () => ipcRenderer.invoke("cfg:get"),
  setConfig: (c) => ipcRenderer.invoke("cfg:set", c),
});

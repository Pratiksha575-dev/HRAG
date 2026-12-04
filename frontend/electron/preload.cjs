const { contextBridge, ipcRenderer } = require("electron");
contextBridge.exposeInMainWorld("hrag", {
  getConfig: () => ipcRenderer.invoke("cfg:get"),
  setConfig: (c) => ipcRenderer.invoke("cfg:set", c),
  zoom: (action) => ipcRenderer.invoke("zoom", action),
  onZoom: (fn) => {
    const listener = (_e, factor) => fn(factor);
    ipcRenderer.on("zoom:changed", listener);
    return () => ipcRenderer.removeListener("zoom:changed", listener);
  },
});

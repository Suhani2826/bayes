const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("buddy", {
  backendUrl: () => ipcRenderer.invoke("backend-url"),
  openPlayer: (jobId, view) => ipcRenderer.send("open-player", jobId, view),
  showMenu: () => ipcRenderer.send("bubble-menu"),
  quit: () => ipcRenderer.send("quit"),
  saveVideo: (jobId, title) => ipcRenderer.invoke("save-video", jobId, title),
  onToggleRecord: (fn) => ipcRenderer.on("toggle-record", fn),
  onBackendReady: (fn) => ipcRenderer.on("backend-ready", fn),
  onShowJob: (fn) => ipcRenderer.on("show-job", (_e, id) => fn(id)),
  onShowView: (fn) => ipcRenderer.on("show-view", (_e, view) => fn(view)),
});

const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("buddy", {
  backendUrl: () => ipcRenderer.invoke("backend-url"),
  openPlayer: (jobId, view) => ipcRenderer.send("open-player", jobId, view),
  showMenu: () => ipcRenderer.send("bubble-menu"),
  quit: () => ipcRenderer.send("quit"),
  saveFile: (jobId, title, ext) => ipcRenderer.invoke("save-file", jobId, title, ext),
  liveAsk: (text) => ipcRenderer.send("live-ask", text || ""),
  screenStatus: () => ipcRenderer.invoke("screen-status"),
  onToggleRecord: (fn) => ipcRenderer.on("toggle-record", fn),
  onBackendReady: (fn) => ipcRenderer.on("backend-ready", fn),
  onShowJob: (fn) => ipcRenderer.on("show-job", (_e, id) => fn(id)),
  onShowView: (fn) => ipcRenderer.on("show-view", (_e, view) => fn(view)),
  onAskText: (fn) => ipcRenderer.on("ask-text", (_e, text) => fn(text)),

  // Live screen tutor
  live: (msg) => ipcRenderer.send("live", msg),                       // bubble -> overlay (listening / ask / stop)
  onLive: (fn) => ipcRenderer.on("live", (_e, msg) => fn(msg)),       // overlay receives
  onPointer: (fn) => ipcRenderer.on("pointer", (_e, p) => fn(p)),     // mouse position (with the GNOME extension)
  liveState: (state) => ipcRenderer.send("live-state", state),        // overlay -> bubble (thinking / talking / idle)
  onLiveState: (fn) => ipcRenderer.on("live-state", (_e, s) => fn(s)),
  screenSource: () => ipcRenderer.invoke("screen-source"),
  screenshot: () => ipcRenderer.invoke("screenshot"),
  makeVideo: (topic) => ipcRenderer.send("make-video", topic),
  overlayDone: () => ipcRenderer.send("overlay-done"),
});

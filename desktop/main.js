// Floating "buddy" bubble, a full-screen overlay where the buddy cursor explains things on screen,
// and the video player window. Starts the Python backend if it isn't running.
const { app, BrowserWindow, Menu, desktopCapturer, dialog, globalShortcut, ipcMain, screen, session, shell } = require("electron");
const fs = require("fs");
const { execFile, spawn } = require("child_process");
const path = require("path");

const BACKEND = process.env.BACKEND_URL || "http://127.0.0.1:8765";
const ROOT = path.resolve(__dirname, "..");
const HOTKEY = process.env.BUDDY_HOTKEY || "CommandOrControl+Shift+Space";
const ICON = path.join(__dirname, "icon.png");

app.commandLine.appendSwitch("enable-transparent-visuals");
// Run through XWayland: native Wayland apps can't place windows, stay on top, or overlay the screen.
// (Screen sharing still goes through PipeWire, so it works on Wayland.)
if (process.env.XDG_SESSION_TYPE === "wayland") app.commandLine.appendSwitch("ozone-platform", "x11");
app.commandLine.appendSwitch("enable-features", "GlobalShortcutsPortal"); // global hotkey on Wayland

let bubble, player, overlay, backendProc;

async function backendUp() {
  try { return (await fetch(`${BACKEND}/health`)).ok; } catch { return false; }
}

async function ensureBackend() {
  if (await backendUp()) return;
  const py = path.join(ROOT, ".venv", "bin", "python");
  // From a terminal, show the backend's log there; from the app icon, write it to logs/server.log.
  let stdio = "inherit";
  if (!process.stdout.isTTY) {
    fs.mkdirSync(path.join(ROOT, "logs"), { recursive: true });
    const log = fs.openSync(path.join(ROOT, "logs", "server.log"), "a");
    stdio = ["ignore", log, log];
  }
  backendProc = spawn(py, ["-u", "-m", "server.app"], { cwd: ROOT, stdio });
  for (let i = 0; i < 60 && !(await backendUp()); i++) await new Promise(r => setTimeout(r, 500));
}

function createBubble() {
  const { workArea } = screen.getPrimaryDisplay();
  bubble = new BrowserWindow({
    width: 220, height: 96, x: workArea.x + workArea.width - 240, y: workArea.y + workArea.height - 120,
    frame: false, transparent: true, resizable: false, alwaysOnTop: true, skipTaskbar: true,
    hasShadow: false, icon: ICON, webPreferences: { preload: path.join(__dirname, "preload.js") },
  });
  bubble.setAlwaysOnTop(true, "screen-saver");
  bubble.setVisibleOnAllWorkspaces(true);
  bubble.loadFile("bubble.html");
}

// The overlay covers the whole primary screen, is transparent, and never takes clicks.
// It's only shown while the buddy is explaining something.
// The area covering every monitor (portal screenshots include all of them).
function allScreens() {
  const ds = screen.getAllDisplays().map(d => d.bounds);
  const x0 = Math.min(...ds.map(b => b.x)), y0 = Math.min(...ds.map(b => b.y));
  const x1 = Math.max(...ds.map(b => b.x + b.width)), y1 = Math.max(...ds.map(b => b.y + b.height));
  return { x: x0, y: y0, width: x1 - x0, height: y1 - y0 };
}
// 1px shorter than the screen: GNOME treats an undecorated window that exactly covers a monitor as
// "fullscreen" and would hide the top bar.
const overlayBounds = () => { const a = allScreens(); return { ...a, height: a.height - 1 }; };

function createOverlay() {
  const d = overlayBounds(), p = screen.getPrimaryDisplay().bounds, a = allScreens();
  overlay = new BrowserWindow({
    x: d.x, y: d.y, width: d.width, height: d.height, frame: false, transparent: true, resizable: false,
    movable: false, focusable: false, skipTaskbar: true, hasShadow: false, alwaysOnTop: true, show: false,
    webPreferences: { preload: path.join(__dirname, "preload.js"), backgroundThrottling: false },
  });
  overlay.setIgnoreMouseEvents(true);
  overlay.setAlwaysOnTop(true, "screen-saver");
  overlay.setVisibleOnAllWorkspaces(true);
  overlay.loadFile("overlay.html", { query: { ax: a.x, ay: a.y, aw: a.width, ah: a.height, px: p.x, py: p.y, pw: p.width, ph: p.height } });
}

// ---- Follow the mouse (needs the small GNOME extension in desktop/gnome-extension) ----
const POINTER = ["--session", "--dest", "org.gnome.Shell", "--object-path", "/io/github/ExplainerBuddy/Pointer"];
let following = false, pointerMon = null;
function startFollowing() {
  execFile("gdbus", ["call", ...POINTER, "--method", "io.github.ExplainerBuddy.Pointer.GetPosition"], { timeout: 3000 },
    (err, out) => {
      if (err) { console.log("pointer extension not active: the buddy waits by the bubble instead of following the mouse"); return; }
      following = true;
      sendPointer(out);
      showOverlay();
      overlay?.webContents.send("live", { type: "follow", on: true });
      pointerMon = spawn("gdbus", ["monitor", ...POINTER]);
      let buf = "";
      pointerMon.stdout.on("data", (d) => {
        buf += d; const lines = buf.split("\n"); buf = lines.pop();
        const last = lines.filter(l => l.includes(".Moved")).pop();
        if (last) sendPointer(last);
      });
    });
}
function sendPointer(text) {
  const m = /\((-?\d+),\s*(-?\d+)\)/.exec(text);
  if (m && overlay && !overlay.isDestroyed()) overlay.webContents.send("pointer", { x: +m[1], y: +m[2] });
}

function showOverlay() {
  if (!overlay || overlay.isDestroyed()) return;
  overlay.setBounds(overlayBounds());
  overlay.showInactive();
  overlay.setIgnoreMouseEvents(true);
  bubble?.moveTop(); // keep the bubble clickable above the overlay
}

// The Studio window. view: live | studio | library | settings | help ("type" focuses a new video,
// "history" = library). askText makes a video about it straight away.
function openPlayer(jobId, view = "", askText = "") {
  if (!player || player.isDestroyed()) {
    player = new BrowserWindow({
      width: 1240, height: 820, minWidth: 820, minHeight: 560, backgroundColor: "#0b0d12",
      title: "Explainer Buddy Studio", autoHideMenuBar: true, icon: ICON,
      webPreferences: { preload: path.join(__dirname, "preload.js") },
    });
    player.loadFile("studio.html", { query: { job: jobId || "", view, ask: askText || "" } });
  } else {
    if (jobId) player.webContents.send("show-job", jobId);
    if (view) player.webContents.send("show-view", view);
    if (askText) player.webContents.send("ask-text", askText);
    if (player.isMinimized()) player.restore();
    player.show();
    player.focus();
  }
}

app.whenReady().then(async () => {
  session.defaultSession.setPermissionRequestHandler((_wc, perm, cb) => cb(perm === "media"));
  session.defaultSession.setPermissionCheckHandler((_wc, perm) => perm === "media");
  createBubble();
  createOverlay();
  overlay.webContents.once("did-finish-load", startFollowing);
  ensureBackend().then(() => bubble.webContents.send("backend-ready"));

  // On X11 we can grab the hotkey ourselves. On Wayland only the desktop can, so a GNOME
  // custom shortcut runs `desktop/toggle.sh`, which reaches us through "second-instance" below.
  if (process.env.XDG_SESSION_TYPE !== "wayland" && !globalShortcut.register(HOTKEY, hotkeyPressed)) {
    console.warn(`Could not register hotkey ${HOTKEY}; click the bubble or run desktop/toggle.sh.`);
  }
});

function hotkeyPressed() {
  if (!bubble) return;
  // Like a cursor buddy: hop next to the mouse, then start/stop listening.
  const p = screen.getCursorScreenPoint();
  const { workArea } = screen.getDisplayNearestPoint(p);
  const x = Math.min(Math.max(p.x + 18, workArea.x), workArea.x + workArea.width - 220);
  const y = Math.min(Math.max(p.y + 18, workArea.y), workArea.y + workArea.height - 96);
  bubble.setPosition(Math.round(x), Math.round(y));
  bubble.showInactive();
  bubble.webContents.send("toggle-record");
}

// Only one buddy at a time. Launching again with --toggle presses the hotkey in the running one.
if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", (_e, argv) => {
    if (argv.includes("--toggle")) hotkeyPressed();
    else openPlayer(null, "library"); // clicked the app icon again: show their videos
  });
}

ipcMain.handle("backend-url", () => BACKEND);
ipcMain.on("open-player", (_e, jobId, view) => openPlayer(jobId, view));
// "Ask about my screen" from the Studio: get the Studio out of the way first, so I see what's behind it.
ipcMain.on("live-ask", (_e, text) => {
  if (player && !player.isDestroyed()) player.minimize();
  setTimeout(() => {
    if (!text) return hotkeyPressed();
    showOverlay();
    overlay?.webContents.send("live", { type: "ask", text });
  }, 450);
});
// What the Live Tutor tab shows about screen permissions. Only reads them; granting is up to the user
// (./enable-screen-features.sh).
ipcMain.handle("screen-status", () => new Promise((resolve) => {
  const wayland = process.env.XDG_SESSION_TYPE === "wayland";
  if (!wayland) return resolve({ wayland, screenshot: true, follow: following });
  execFile("gdbus", ["call", "--session", "--dest", "org.freedesktop.impl.portal.PermissionStore",
    "--object-path", "/org/freedesktop/impl/portal/PermissionStore",
    "--method", "org.freedesktop.impl.portal.PermissionStore.Lookup", "screenshot", "screenshot"], { timeout: 3000 },
    (err, out) => resolve({ wayland, follow: following,
                            screenshot: !err && !portalDenied && /'explainer-buddy':\s*\['yes'\]/.test(out || "") }));
}));
// ---- Live screen tutor ----
ipcMain.on("live", (_e, msg) => {
  if (msg.type === "listening" || msg.type === "ask") showOverlay();
  overlay?.webContents.send("live", msg);
});
ipcMain.on("live-state", (_e, state) => bubble?.webContents.send("live-state", state));
ipcMain.on("overlay-done", () => { if (!following) overlay?.hide(); });
ipcMain.on("make-video", (_e, topic) => openPlayer(null, "", topic));
// Silent screenshot of all monitors through the desktop portal (no dialog once permission is granted).
// Returns PNG bytes, or null if not allowed: then the overlay falls back to screen sharing.
let portalDenied = false;
ipcMain.handle("screenshot", () => new Promise((resolve) => {
  if (portalDenied) return resolve(null);
  execFile("/usr/bin/python3", [path.join(__dirname, "screenshot.py")], { timeout: 15000 }, (err, stdout) => {
    try {
      const r = JSON.parse(stdout.trim().split("\n").pop());
      if (!r.ok) {
        if (r.code === 2 || r.code === -1) portalDenied = true;  // not allowed / not registrable: stop trying this launch
        console.warn("portal screenshot unavailable:", r.error);
        return resolve(null);
      }
      const png = fs.readFileSync(r.path);
      fs.unlink(r.path, () => {});
      resolve(png);
    } catch (e) { console.warn("screenshot failed:", err?.message || e.message); resolve(null); }
  });
}));

// Pick the screen to look at. On Wayland this opens the system "Share your screen" dialog (once per launch).
ipcMain.handle("screen-source", async () => {
  try {
    const sources = await desktopCapturer.getSources({ types: ["screen"], thumbnailSize: { width: 0, height: 0 } });
    const primary = String(screen.getPrimaryDisplay().id);
    const src = sources.find(s => s.display_id === primary) || sources[0];
    return src ? { id: src.id } : null;
  } catch (e) {
    console.warn("screen capture unavailable:", e.message);
    return null;
  }
});

ipcMain.on("bubble-menu", () => {
  Menu.buildFromTemplate([
    { label: "Open Studio", click: () => openPlayer(null, "studio") },
    { label: "Make a video…", click: () => openPlayer(null, "type") },
    { label: "Library", click: () => openPlayer(null, "library") },
    { label: "Past screen explanations", click: () => openPlayer(null, "live") },
    { label: "Settings", click: () => openPlayer(null, "settings") },
    { label: "How to use", click: () => openPlayer(null, "help") },
    { label: "Choose which screen I can see", click: () => overlay?.webContents.send("live", { type: "reshare" }) },
    { type: "separator" },
    { label: "Quit Explainer Buddy", click: () => app.quit() },
  ]).popup({ window: bubble });
});
ipcMain.on("quit", () => app.quit());

// Export: copy a finished video (mp4) or its subtitles (srt) wherever the student picks (defaults to ~/Videos).
// ext: "mp4", "mp4c" (captions burned into the picture) or "srt".
ipcMain.handle("save-file", async (_e, jobId, title, ext) => {
  if (!/^[0-9a-f]{6,32}$/.test(jobId || "") || !["mp4", "mp4c", "srt"].includes(ext)) return { ok: false, error: "Bad request" };
  let file = ext === "srt" ? "video.srt" : "video.mp4";
  if (ext === "mp4c") {
    try {
      const r = await fetch(`${BACKEND}/jobs/${jobId}/export`, { method: "POST", headers: { "Content-Type": "application/json" },
                                                                   body: JSON.stringify({ captions: true }) });
      if (!r.ok) return { ok: false, error: (await r.json()).detail || r.statusText };
      file = (await r.json()).file;
    } catch (e) { return { ok: false, error: e.message }; }
  }
  const src = path.join(ROOT, "jobs", jobId, file);
  if (!fs.existsSync(src)) return { ok: false, error: "The video isn't finished yet." };
  const name = (title || "explainer").replace(/[^\w\- ]+/g, "").trim().slice(0, 60) || "explainer";
  const out = ext === "srt" ? "srt" : "mp4";
  const opts = { title: ext === "srt" ? "Export subtitles" : "Export video",
                 defaultPath: path.join(app.getPath("videos"), `${name}${ext === "mp4c" ? " (captions)" : ""}.${out}`),
                 filters: [out === "mp4" ? { name: "Video", extensions: ["mp4"] } : { name: "Subtitles", extensions: ["srt"] }] };
  const win = player && !player.isDestroyed() ? player : null;
  const { canceled, filePath } = win ? await dialog.showSaveDialog(win, opts) : await dialog.showSaveDialog(opts);
  if (canceled || !filePath) return { ok: false, canceled: true };
  await fs.promises.copyFile(src, filePath);
  shell.showItemInFolder(filePath);
  return { ok: true, path: filePath };
});

// Ctrl+C in the terminal should also stop the backend we started.
for (const sig of ["SIGINT", "SIGTERM", "SIGHUP"]) process.on(sig, () => app.quit());

app.on("will-quit", () => {
  globalShortcut.unregisterAll();
  if (backendProc) backendProc.kill();
  if (pointerMon) pointerMon.kill();
});
app.on("window-all-closed", () => {}); // keep running while the bubble exists

// Shared mic recording + "send question to backend" helpers.
window.Recorder = class {
  constructor() { this.rec = null; this.chunks = []; this.stream = null; this.level = 0; }

  get recording() { return !!this.rec && this.rec.state === "recording"; }

  async start(onLevel) {
    const audio = { echoCancellation: true, noiseSuppression: true };
    const mic = localStorage.getItem("micId");   // chosen in Settings; empty = system default
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: mic ? { ...audio, deviceId: { exact: mic } } : audio });
    } catch (e) {
      if (!mic) throw e;
      this.stream = await navigator.mediaDevices.getUserMedia({ audio });   // that mic was unplugged
    }
    this.chunks = []; this.peak = 0;
    this.rec = new MediaRecorder(this.stream, { mimeType: "audio/webm;codecs=opus" });
    this.rec.ondataavailable = (e) => e.data.size && this.chunks.push(e.data);
    this.rec.start();
    // Volume meter so the kid can see they're being heard.
    const ctx = new AudioContext();
    const an = ctx.createAnalyser();
    ctx.createMediaStreamSource(this.stream).connect(an);
    const buf = new Uint8Array(an.fftSize);
    const tick = () => {
      if (!this.recording) { ctx.close(); return; }
      an.getByteTimeDomainData(buf);
      let peak = 0; for (const v of buf) peak = Math.max(peak, Math.abs(v - 128));
      this.peak = Math.max(this.peak, peak / 128);
      onLevel && onLevel(peak / 128);
      requestAnimationFrame(tick);
    };
    tick();
  }

  stop() {
    return new Promise((resolve) => {
      this.rec.onstop = () => {
        this.stream.getTracks().forEach(t => t.stop());
        resolve(new Blob(this.chunks, { type: "audio/webm" }));
      };
      this.rec.stop();
    });
  }
};

// A muted microphone records perfect silence (every sample exactly zero), unlike a quiet room.
window.MUTED_MIC_TIP = "Your microphone is muted. Unmute it (the mic key on your keyboard, or Settings → Sound → Input), then try again.";

window.askBackend = async function ({ audio, text, previousJobId }) {
  const base = await window.buddy.backendUrl();
  const fd = new FormData();
  if (audio) fd.append("audio", audio, "question.webm");
  if (text) fd.append("text", text);
  if (previousJobId) fd.append("previous_job_id", previousJobId);
  const r = await fetch(`${base}/ask`, { method: "POST", body: fd });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
};

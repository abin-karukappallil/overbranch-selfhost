import { BrowserTexWorker } from "./client";

const endpoint = (process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000") + "/api/browser-tex/verification";
let running = false;

type RequestData = {
  id: string;
  main: string;
  engine: string;
  source: string;
  files: Record<string, string>;
};

async function verify(worker: BrowserTexWorker, request: RequestData, signal: AbortSignal) {
  const files = Object.entries(request.files)
    .filter(([path]) => path !== request.main)
    .map(([path, data]) => ({
      path, data: new Blob([Uint8Array.from(atob(data), c => c.charCodeAt(0))]),
    }));
  files.push({ path: request.main, data: new Blob([request.source]) });
  const input = {
    main: request.main, mainHeader: request.source.slice(0, 8192), files,
    engine: request.engine.toLowerCase().startsWith("xe") ? "XeLaTeX" :
      request.engine.toLowerCase().startsWith("lua") ? "LuaLaTeX" : "pdfLaTeX",
    profile: "core", offline: !navigator.onLine,
    packageUrl: new URL("/browser-tex/runtime/packages/", location.href).href,
  } as const;
  const progress = () => {};
  await worker.prepareFonts(input, signal, progress);
  const result = await worker.compile(input, signal, progress);
  if (!result.pdf) return { log: result.log };
  let binary = "";
  for (let i = 0; i < result.pdf.length; i += 32768)
    binary += String.fromCharCode(...result.pdf.subarray(i, i + 32768));
  return { log: result.log, pdf: btoa(binary) };
}

// A separate worker keeps speculative edits out of the visible PDF and SyncTeX state.
async function listen(channel: string) {
  const headers = { "X-OB-Browser": channel, "Content-Type": "application/json" };
  const worker = new BrowserTexWorker();
  try {
    while (running) {
      try {
        const response = await fetch(endpoint, { headers, cache: "no-store" });
        if (!response.ok) throw Error(response.statusText);
        if (response.status === 204) {
          worker.dispose();
          continue;
        }
        const request: RequestData = await response.json();
        const result = await verify(worker, request, AbortSignal.timeout(1190000))
          .catch(error => ({ log: String(error) }));
        await fetch(endpoint + "/" + request.id, {
          method: "POST", headers, body: JSON.stringify(result),
        });
      } catch {
        await new Promise(resolve => setTimeout(resolve, 3000));
      }
    }
  } finally {
    worker.dispose();
  }
}

export function verificationChannel() {
  const key = "ob-verification-channel";
  const channel = sessionStorage.getItem(key) || crypto.randomUUID();
  sessionStorage.setItem(key, channel);
  if (!running) {
    running = true;
    void listen(channel);
  }
  return channel;
}

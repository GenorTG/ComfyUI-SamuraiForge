import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

// ComfyUI's /free: unload_models empties VRAM, free_memory also drops the cached node outputs and models held in RAM.
async function free(ram) {
  const toast = (severity, detail) => app.extensionManager.toast.add({ severity, summary: "Samurai Forge", detail, life: 5000 });
  const response = await api.fetchApi("/free", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ unload_models: true, free_memory: ram }),
  });
  if (!response.ok) return toast("error", `Could not free memory (HTTP ${response.status}).`);
  const what = ram ? "VRAM and RAM" : "VRAM";
  const { queue_running } = await (await api.fetchApi("/queue")).json();
  toast("success", queue_running.length ? `${what} will be freed when the running job finishes.` : `Freeing ${what}.`);
}

app.registerExtension({
  name: "Samurai Forge.Memory",
  actionBarButtons: [
    { icon: "pi pi-eraser", label: "Free VRAM", tooltip: "Unload all models from VRAM (they stay in RAM)", onClick: () => free(false) },
    { icon: "pi pi-trash", label: "Free VRAM+RAM", tooltip: "Unload all models from VRAM and RAM and drop cached results", onClick: () => free(true) },
  ],
});

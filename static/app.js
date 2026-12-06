const input = document.querySelector("#url");
const jobs = document.querySelector("#jobs");

input.addEventListener("paste", (event) => {
  event.preventDefault();
  const url = event.clipboardData.getData("text").trim();
  input.value = url;
  if (url) start(url);
});

async function start(url) {
  const card = document.createElement("article");
  const title = document.createElement("h2");
  const status = document.createElement("p");
  const progress = document.createElement("progress");
  title.textContent = url;
  status.className = "status";
  status.textContent = "Preparando descarga…";
  progress.setAttribute("aria-label", "Progreso de descarga");
  card.append(title, status, progress);
  jobs.prepend(card);

  try {
    const response = await fetch("/api/jobs", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({url}),
    });
    const {id, error} = await response.json();
    if (!response.ok) throw new Error(error);
    const existing = jobs.querySelector(`[data-job="${id}"]`);
    if (existing) {
      card.remove();
      existing.scrollIntoView({block: "nearest"});
      return;
    }
    card.dataset.job = id;

    while (true) {
      const update = await fetch("/api/jobs/" + id);
      if (!update.ok) throw new Error("Se perdió el estado de la descarga.");
      const job = await update.json();
      title.textContent = job.title || url;
      if (job.state === "error") throw new Error(job.error);
      if (job.state === "done") {
        progress.remove();
        renderMedia(card, status, job, id);
        return;
      }
      status.textContent = {
        queued: "Preparando descarga…",
        resolving: "Buscando el archivo con Firecrawl…",
        downloading: "Descargando…",
        extracting: "Descargando de YouTube con yt-dlp…",
      }[job.state];
      if (job.state === "downloading" && job.total) {
        progress.max = job.total;
        progress.value = job.received;
        status.textContent += " " + Math.floor(100 * job.received / job.total) + "%";
      } else {
        progress.removeAttribute("value");
      }
      await new Promise(resolve => setTimeout(resolve, 450));
    }
  } catch (error) {
    progress.remove();
    delete card.dataset.job;
    status.textContent = error instanceof TypeError
      ? "Se perdió la conexión con BlackMamba Media. Vuelve a pegar el enlace."
      : error.message || "No se pudo iniciar la descarga.";
  }
}

function renderMedia(card, status, job, id) {
  const audio = job.mime?.startsWith("audio/") || /\.(mp3|m4a|ogg|oga|opus|wav|flac|aac)$/i.test(job.name);
  const player = makePlayer(audio, "/media/" + id);
  player.addEventListener("error", () => {
    status.textContent = "Archivo guardado. El navegador no pudo reproducir este formato.";
  });
  status.textContent = "Guardado en " + job.folder;
  card.append(player, saveLink(player, "Guardar una copia"));
  addCutter(card, id, player);
}

function makePlayer(audio, url) {
  const player = document.createElement(audio ? "audio" : "video");
  player.controls = true;
  player.preload = "metadata";
  player.src = url;
  return player;
}

function saveLink(player, label) {
  const link = document.createElement("a");
  link.href = player.src + "?download";
  link.textContent = label;
  return link;
}

function addCutter(card, id, player) {
  const panel = document.createElement("div");
  panel.className = "cutter";
  panel.innerHTML = `
    <div class="dial-group">
      <label for="parts-${id}">Número de partes</label>
      <div class="dial">
        <span class="dial-marker" aria-hidden="true"></span>
        <output for="parts-${id}" aria-hidden="true">4</output>
        <input type="range" id="parts-${id}" min="2" max="24" value="4" aria-describedby="dial-help-${id}">
      </div>
      <small id="dial-help-${id}">Arrastra arriba o abajo</small>
    </div>
    <div class="cut-controls">
      <p class="estimate"></p>
      <button type="button">Dividir en 4 partes</button>
      <p class="cut-status" role="status"></p>
    </div>
    <div class="clips"></div>`;
  const range = panel.querySelector("input");
  const dial = panel.querySelector(".dial");
  const output = panel.querySelector("output");
  const button = panel.querySelector("button");
  const estimate = panel.querySelector(".estimate");
  const status = panel.querySelector(".cut-status");
  const clips = panel.querySelector(".clips");
  const update = () => {
    const count = Number(range.value);
    const duration = player.duration;
    dial.style.setProperty("--angle", (-135 + 270 * (count - 2) / 22) + "deg");
    output.value = count;
    button.textContent = "Dividir en " + count + " partes";
    estimate.textContent = Number.isFinite(duration) ? formatTime(duration / count) + " aprox. por parte" : "";
  };
  range.addEventListener("input", update);
  player.addEventListener("loadedmetadata", update);
  let drag;
  range.addEventListener("pointerdown", event => {
    if (event.button !== 0) return;
    event.preventDefault();
    range.focus();
    range.setPointerCapture(event.pointerId);
    drag = {y: event.clientY, value: Number(range.value)};
  });
  range.addEventListener("pointermove", event => {
    if (!drag) return;
    range.value = drag.value + Math.round((drag.y - event.clientY) / 7);
    update();
  });
  range.addEventListener("lostpointercapture", () => { drag = null; });
  button.addEventListener("click", async () => {
    button.disabled = true;
    range.disabled = true;
    status.textContent = "Preparando los cortes…";
    try {
      const response = await fetch("/api/jobs/" + id + "/cuts", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({count: Number(range.value)}),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error);
      while (true) {
        const update = await fetch("/api/cuts/" + result.id);
        if (!update.ok) throw new Error("Se perdió el estado del corte.");
        const cut = await update.json();
        if (cut.state === "error") throw new Error(cut.error);
        if (cut.state === "done") {
          status.textContent = "Guardadas en " + cut.folder;
          clips.replaceChildren(...cut.parts.map(part => {
            const clip = document.createElement("div");
            const title = document.createElement("h3");
            title.textContent = `Parte ${part.number} · ${formatTime(part.start)} a ${formatTime(part.end)}`;
            const preview = makePlayer(part.mime.startsWith("audio/"), "/cuts/" + result.id + "/" + part.number);
            preview.preload = "none";
            clip.append(title, preview, saveLink(preview, "Guardar parte " + part.number));
            return clip;
          }));
          clips.append(sunoBatchButton(result.id, status, true), sunoBatchButton(result.id, status, false));
          break;
        }
        status.textContent = cut.completed + " de " + cut.count + " partes procesadas";
        await new Promise(resolve => setTimeout(resolve, 450));
      }
    } catch (error) {
      status.textContent = error.message || "No se pudo dividir el archivo.";
    } finally {
      range.disabled = false;
      button.disabled = false;
    }
  });
  update();
  card.append(panel);
}

function formatTime(seconds) {
  const tenths = Math.round(seconds * 10);
  const minutes = Math.floor(tenths / 600);
  const remaining = ((tenths % 600) / 10).toFixed(1).padStart(4, "0");
  return minutes + ":" + remaining;
}

async function showRecent() {
  try {
    const response = await fetch("/api/recent");
    const ids = await response.json();
    for (const id of ids) {
      const detail = await fetch("/api/jobs/" + id);
      if (!detail.ok) continue;
      const job = await detail.json();
      if (jobs.querySelector(`[data-job="${id}"]`)) continue;
      const card = document.createElement("article");
      card.dataset.job = id;
      const title = document.createElement("h2");
      const status = document.createElement("p");
      title.textContent = job.title || job.name;
      status.className = "status";
      card.append(title, status);
      renderMedia(card, status, job, id);
      jobs.append(card);
    }
  } catch {
    // Pasting a new link remains available if recent files cannot be listed.
  }
}

showRecent();

function sunoBatchButton(id, status, timeline) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "suno-button";
  button.textContent = timeline ? "Enviar lote a Suno Studio" : "Preparar MP3 para Suno";
  button.addEventListener("click", async () => {
    button.disabled = true;
    status.textContent = timeline ? "Preparando el lote en Safari…" : "Preparando MP3 numerados…";
    try {
      const response = await fetch("/api/cuts/" + id + (timeline ? "/suno-timeline" : "/suno"), {method: "POST"});
      const batch = await response.json();
      if (!response.ok) throw new Error(batch.error);
      status.textContent = timeline
        ? batch.count + " partes listas. Elige el punto de inicio en Suno Studio."
        : batch.count + " MP3 listos en " + batch.folder +
        (batch.safari ? ". Suno Studio está abierto en Safari." : ".");
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
  return button;
}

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

    while (true) {
      const update = await fetch("/api/jobs/" + id);
      if (!update.ok) throw new Error("Se perdió el estado de la descarga.");
      const job = await update.json();
      title.textContent = job.title || url;
      if (job.state === "error") throw new Error(job.error);
      if (job.state === "done") {
        const player = document.createElement(job.mime?.startsWith("audio/") ||
          /\.(mp3|m4a|ogg|oga|opus|wav|flac|aac)$/i.test(job.name) ? "audio" : "video");
        player.controls = true;
        player.preload = "metadata";
        player.src = "/media/" + id;
        player.addEventListener("error", () => {
          status.textContent = "Archivo guardado. El navegador no pudo reproducir este formato.";
        });
        const save = document.createElement("a");
        save.href = player.src + "?download";
        save.textContent = "Guardar una copia";
        progress.remove();
        status.textContent = "Guardado en " + job.folder;
        card.append(player, save);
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
    status.textContent = error instanceof TypeError
      ? "Se perdió la conexión con BlackMamba Media. Vuelve a pegar el enlace."
      : error.message || "No se pudo iniciar la descarga.";
  }
}

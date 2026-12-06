(() => {
  const key = "__blackMambaMediaSunoBatch";
  window[key]?.close();
  const banner = document.createElement("div");
  banner.setAttribute("role", "status");
  Object.assign(banner.style, {
    position: "fixed", top: "65px", left: "50%", transform: "translateX(-50%)",
    zIndex: "2147483647", background: "#172014", color: "#fff", padding: "12px 18px",
    border: "1px solid #b6f296", borderRadius: "9px", font: "15px system-ui",
  });
  const text = document.createElement("span");
  text.textContent = "BlackMamba Media · preparando el lote…";
  const cancel = document.createElement("button");
  cancel.textContent = "Cancelar";
  cancel.type = "button";
  cancel.style.marginLeft = "12px";
  banner.append(text, cancel);
  document.body.append(banner);
  const state = {
    files: new Map(),
    close() {
      document.removeEventListener("click", place, true);
      banner.remove();
      delete window[key];
    },
    append(name, mime, encoded) {
      if (!this.files.has(name)) this.files.set(name, {mime, chunks: []});
      this.files.get(name).chunks.push(Uint8Array.from(atob(encoded), c => c.charCodeAt(0)));
    },
    ready() {
      text.textContent = "BlackMamba Media · haz clic en la línea de tiempo para colocar " +
        this.files.size + " partes numeradas.";
      document.addEventListener("click", place, true);
    },
  };
  function place(event) {
    const target = event.target;
    if (banner.contains(target)) return;
    const receiver = target.closest(".eo4lc9911");
    event.preventDefault();
    event.stopImmediatePropagation();
    if (!receiver || target.closest("button, input, [role=button]")) {
      text.textContent = "Elige una posición sobre el área de clips de la línea de tiempo.";
      return;
    }
    const transfer = new DataTransfer();
    for (const [name, {mime, chunks}] of state.files) {
      transfer.items.add(new File(chunks, name, {type: mime}));
    }
    state.close();
    const options = {bubbles: true, cancelable: true, dataTransfer: transfer,
      clientX: event.clientX, clientY: event.clientY};
    target.dispatchEvent(new DragEvent("dragover", options));
    target.dispatchEvent(new DragEvent("drop", options));
  }
  cancel.addEventListener("click", () => state.close());
  window[key] = state;
  return "ready";
})()

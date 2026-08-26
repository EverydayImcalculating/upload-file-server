(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const ID_RE = /[0-9a-f]{32}/i;

  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
      document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
      tab.classList.add("active");
      $(`panel-${tab.dataset.tab}`).classList.add("active");
    });
  });

  function copyText(text) {
    // navigator.clipboard only exists in secure contexts (HTTPS or
    // localhost). This app is often reached over plain HTTP on a private
    // network (e.g. a NetBird tunnel), so fall back to the older
    // execCommand path when the Clipboard API isn't available.
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).catch(() => copyTextFallback(text));
      return;
    }
    copyTextFallback(text);
  }

  function copyTextFallback(text) {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    try {
      document.execCommand("copy");
    } catch {
      /* ignore */
    }
    document.body.removeChild(ta);
  }

  const ICON_EYE =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
    'stroke-linecap="round" stroke-linejoin="round" width="16" height="16">' +
    '<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>';
  const ICON_EYE_OFF =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
    'stroke-linecap="round" stroke-linejoin="round" width="16" height="16">' +
    '<path d="M17.9 17.9A10.6 10.6 0 0 1 12 20C5 20 1 12 1 12a18.5 18.5 0 0 1 5-5.9M9.9 4.24A10.6 10.6 0 0 1 12 4c7 0 11 8 11 8a18.6 18.6 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"/>' +
    '<line x1="1" y1="1" x2="23" y2="23"/></svg>';

  function humanSize(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    const units = ["KB", "MB", "GB"];
    let val = bytes;
    let u = -1;
    do { val /= 1024; u++; } while (val >= 1024 && u < units.length - 1);
    return `${val.toFixed(1)} ${units[u]}`;
  }

  function showError(el, msg) {
    el.textContent = msg;
    el.classList.add("show");
  }
  function hideError(el) {
    el.classList.remove("show");
    el.textContent = "";
  }

  function showCopiedToast(anchorEl) {
    const rect = anchorEl.getBoundingClientRect();
    const toast = document.createElement("div");
    toast.className = "copy-toast";
    toast.textContent = "Copied!";
    toast.style.left = `${rect.left + rect.width / 2}px`;
    toast.style.top = `${rect.top}px`;
    document.body.appendChild(toast);
    toast.addEventListener("animationend", () => toast.remove());
  }

  function sparkleBurst(anchorEl) {
    const rect = anchorEl.getBoundingClientRect();
    const cx = rect.left + rect.width / 2;
    const cy = rect.top + rect.height / 2;
    const glyphs = ["✨", "⭐", "✦", "✧"];
    const count = 40;
    const W = window.innerWidth;
    const H = window.innerHeight;
    // Distance from the button to the viewport edge in a given direction,
    // so the burst reaches the actual screen edges from wherever it starts.
    function edgeDistance(dx, dy) {
      let t = Infinity;
      if (dx > 0) t = Math.min(t, (W - cx) / dx);
      if (dx < 0) t = Math.min(t, (0 - cx) / dx);
      if (dy > 0) t = Math.min(t, (H - cy) / dy);
      if (dy < 0) t = Math.min(t, (0 - cy) / dy);
      return t;
    }
    for (let i = 0; i < count; i++) {
      const p = document.createElement("span");
      p.className = "sparkle";
      p.textContent = glyphs[i % glyphs.length];
      const angle = (Math.PI * 2 * i) / count + Math.random() * 0.4;
      const dirX = Math.cos(angle);
      const dirY = Math.sin(angle);
      const dist = edgeDistance(dirX, dirY) * (0.7 + Math.random() * 0.3);
      p.style.left = `${cx}px`;
      p.style.top = `${cy}px`;
      p.style.setProperty("--dx", `${dirX * dist}px`);
      p.style.setProperty("--dy", `${dirY * dist}px`);
      p.style.animationDelay = `${Math.random() * 150}ms`;
      document.body.appendChild(p);
      p.addEventListener("animationend", () => p.remove());
    }
  }

  function showSuccessPopup() {
    const popup = document.createElement("div");
    popup.className = "success-popup";
    popup.innerHTML =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" ' +
      'stroke-linecap="round" stroke-linejoin="round" width="20" height="20">' +
      '<path d="M20 6 9 17l-5-5"/></svg><span>Upload successful</span>';
    document.body.appendChild(popup);
    popup.addEventListener("animationend", () => popup.remove());
  }

  function generatePassphrase() {
    const words = [
      "amber","anchor","basalt","binder","canyon","cider","comet","delta",
      "ember","falcon","glacier","harbor","indigo","juniper","kestrel","lumen",
      "meadow","nectar","onyx","pebble","quartz","raven","sable","tundra",
      "umbra","velvet","willow","xenon","yonder","zephyr","copper","forge",
    ];
    const bytes = new Uint32Array(4);
    crypto.getRandomValues(bytes);
    const parts = Array.from(bytes, (n) => words[n % words.length]);
    const suffix = (crypto.getRandomValues(new Uint32Array(1))[0] % 9000) + 1000;
    return `${parts.join("-")}-${suffix}`;
  }

  const dropzone = $("dropzone");
  const fileInput = $("file-input");
  const dropzoneEmpty = $("dropzone-empty");
  const dropzoneFile = $("dropzone-file");
  let selectedFile = null;

  function setFile(f) {
    selectedFile = f;
    hideError($("upload-error"));
    if (!f) {
      dropzoneEmpty.style.display = "";
      dropzoneFile.style.display = "none";
      return;
    }
    $("file-name").textContent = f.name;
    $("file-size").textContent = humanSize(f.size);
    dropzoneEmpty.style.display = "none";
    dropzoneFile.style.display = "flex";
  }

  dropzone.addEventListener("click", (e) => {
    if (e.target.closest("#file-remove")) return;
    fileInput.click();
  });
  fileInput.addEventListener("change", () => setFile(fileInput.files[0] || null));

  $("file-remove").addEventListener("click", (e) => {
    e.stopPropagation();
    fileInput.value = "";
    setFile(null);
  });

  ["dragenter", "dragover"].forEach((ev) =>
    dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.add("drag"); })
  );
  ["dragleave", "drop"].forEach((ev) =>
    dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.remove("drag"); })
  );
  dropzone.addEventListener("drop", (e) => {
    const f = e.dataTransfer.files[0];
    if (f) setFile(f);
  });

  $("toggle-pass").addEventListener("click", (e) => {
    const inp = $("passphrase");
    const hidden = inp.type === "password";
    inp.type = hidden ? "text" : "password";
    e.currentTarget.innerHTML = hidden ? ICON_EYE_OFF : ICON_EYE;
  });
  $("gen-pass").addEventListener("click", (e) => {
    $("passphrase").type = "text";
    $("passphrase").value = generatePassphrase();
    $("toggle-pass").innerHTML = ICON_EYE_OFF;
    const btn = e.currentTarget;
    btn.classList.remove("spin");
    void btn.offsetWidth; // restart animation
    btn.classList.add("spin");
  });
  $("copy-pass-inline").addEventListener("click", (e) => {
    copyText($("passphrase").value);
    showCopiedToast(e.currentTarget);
  });

  // Auto-fill a strong passphrase on load so the uploader doesn't have to
  // think of one; they can still edit it or hit regenerate.
  $("passphrase").value = generatePassphrase();
  $("toggle-pass").innerHTML = ICON_EYE_OFF;

  $("show-result-btn").addEventListener("click", (e) => {
    const result = $("upload-result");
    const revealed = result.classList.toggle("show");
    e.currentTarget.textContent = revealed ? "Hide link" : "Show link";
  });

  $("copy-link").addEventListener("click", (e) => {
    copyText($("result-link").textContent);
    showCopiedToast(e.currentTarget);
  });
  $("copy-pass").addEventListener("click", (e) => {
    copyText($("result-pass").textContent);
    showCopiedToast(e.currentTarget);
  });

  $("upload-btn").addEventListener("click", () => {
    const errEl = $("upload-error");
    hideError(errEl);
    $("upload-result").classList.remove("show");

    const passphrase = $("passphrase").value;

    if (!selectedFile) return showError(errEl, "Choose a file first.");
    if (passphrase.length < 10) return showError(errEl, "Passphrase must be at least 10 characters.");

    const form = new FormData();
    form.append("file", selectedFile);
    form.append("passphrase", passphrase);
    form.append("expiry_hours", $("expiry").value);

    const btn = $("upload-btn");
    const progress = $("upload-progress");
    const bar = $("upload-progress-bar");
    btn.disabled = true;
    progress.classList.add("show");
    bar.style.width = "0%";

    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/upload");
    xhr.upload.addEventListener("progress", (e) => {
      if (e.lengthComputable) bar.style.width = `${(e.loaded / e.total) * 100}%`;
    });
    xhr.onload = () => {
      btn.disabled = false;
      progress.classList.remove("show");
      let data;
      try { data = JSON.parse(xhr.responseText); } catch { data = {}; }
      if (xhr.status >= 200 && xhr.status < 300) {
        const link = `${location.origin}/#d/${data.id}`;
        $("result-link").textContent = link;
        $("result-pass").textContent = passphrase;
        $("upload-result").classList.remove("show");
        const showBtn = $("show-result-btn");
        showBtn.textContent = "Show link";
        showBtn.classList.add("show");
        sparkleBurst(btn);
        showSuccessPopup();
        setFile(null);
        fileInput.value = "";
        $("passphrase").value = generatePassphrase();
      } else {
        showError(errEl, data.detail || `Upload failed (${xhr.status}).`);
      }
    };
    xhr.onerror = () => {
      btn.disabled = false;
      progress.classList.remove("show");
      showError(errEl, "Network error during upload.");
    };
    xhr.send(form);
  });

  // ---- download ----
  $("dl-toggle-pass").addEventListener("click", (e) => {
    const inp = $("dl-pass");
    const hidden = inp.type === "password";
    inp.type = hidden ? "text" : "password";
    e.currentTarget.innerHTML = hidden ? ICON_EYE_OFF : ICON_EYE;
  });
  $("dl-toggle-pass").innerHTML = ICON_EYE_OFF;

  function parseFilename(disposition) {
    if (!disposition) return "download";
    const star = disposition.match(/filename\*=UTF-8''([^;]+)/i);
    if (star) return decodeURIComponent(star[1]);
    const plain = disposition.match(/filename="?([^"; ]+)"?/i);
    return plain ? plain[1] : "download";
  }

  $("download-btn").addEventListener("click", () => {
    const errEl = $("download-error");
    hideError(errEl);

    const raw = $("dl-id").value.trim();
    const match = raw.match(ID_RE);
    const passphrase = $("dl-pass").value;

    if (!match) return showError(errEl, "Enter a valid file link or ID.");
    if (!passphrase) return showError(errEl, "Passphrase is required.");

    const fileId = match[0].toLowerCase();
    const btn = $("download-btn");
    const progress = $("dl-progress");
    const bar = $("dl-progress-bar");
    btn.disabled = true;
    progress.classList.add("show");
    bar.style.width = "0%";

    const xhr = new XMLHttpRequest();
    xhr.open("GET", `/api/files/${fileId}/download`);
    xhr.setRequestHeader("X-Passphrase", passphrase);
    xhr.responseType = "blob";
    xhr.addEventListener("progress", (e) => {
      if (e.lengthComputable) bar.style.width = `${(e.loaded / e.total) * 100}%`;
    });
    xhr.onload = async () => {
      btn.disabled = false;
      progress.classList.remove("show");
      if (xhr.status >= 200 && xhr.status < 300) {
        const filename = parseFilename(xhr.getResponseHeader("Content-Disposition"));
        const url = URL.createObjectURL(xhr.response);
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 4000);
      } else {
        let detail = `Download failed (${xhr.status}).`;
        try {
          const text = await xhr.response.text();
          detail = JSON.parse(text).detail || detail;
        } catch { /* ignore */ }
        showError(errEl, detail);
      }
    };
    xhr.onerror = () => {
      btn.disabled = false;
      progress.classList.remove("show");
      showError(errEl, "Network error during download.");
    };
    xhr.send();
  });

  // Deep link: #d/<id>
  if (location.hash.startsWith("#d/")) {
    document.querySelector('.tab[data-tab="download"]').click();
    $("dl-id").value = location.hash.slice(3);
  }
})();

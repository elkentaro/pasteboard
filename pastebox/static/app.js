(() => {
  "use strict";

  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || "";
  const encoder = new TextEncoder();
  const decoder = new TextDecoder();
  const b64url = {
    encode(bytes) {
      let binary = "";
      for (let i = 0; i < bytes.length; i += 0x8000) {
        binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
      }
      return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    },
    decode(text) {
      const normalized = text.replace(/-/g, "+").replace(/_/g, "/");
      const binary = atob(normalized + "=".repeat((4 - normalized.length % 4) % 4));
      return Uint8Array.from(binary, char => char.charCodeAt(0));
    }
  };

  function formatBytes(value) {
    const units = ["B", "KB", "MB", "GB"];
    let size = value;
    let unit = 0;
    while (size >= 1024 && unit < units.length - 1) { size /= 1024; unit += 1; }
    return `${unit === 0 ? size : size.toFixed(1)} ${units[unit]}`;
  }

  function encryptBytes(bytes, key) {
    if (!window.nacl) throw new Error("The local encryption library did not load.");
    const nonce = nacl.randomBytes(nacl.secretbox.nonceLength);
    const box = nacl.secretbox(bytes, nonce, key);
    const output = new Uint8Array(nonce.length + box.length);
    output.set(nonce);
    output.set(box, nonce.length);
    return output;
  }

  function decryptBytes(bytes, key) {
    const nonceLength = nacl.secretbox.nonceLength;
    if (bytes.length <= nonceLength) throw new Error("Encrypted data is incomplete.");
    const result = nacl.secretbox.open(bytes.subarray(nonceLength), bytes.subarray(0, nonceLength), key);
    if (!result) throw new Error("The key is incorrect or the data is damaged.");
    return result;
  }

  function linkify(element, text) {
    element.textContent = "";
    const expression = /(https?:\/\/[^\s<>"']+)/gi;
    let offset = 0;
    for (const match of text.matchAll(expression)) {
      element.append(document.createTextNode(text.slice(offset, match.index)));
      const anchor = document.createElement("a");
      anchor.href = match[0];
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      anchor.textContent = match[0];
      element.append(anchor);
      offset = match.index + match[0].length;
    }
    element.append(document.createTextNode(text.slice(offset)));
  }

  const menuToggle = document.querySelector(".menu-toggle");
  const menuPanel = document.getElementById("main-menu");
  if (menuToggle && menuPanel) {
    const closeMenu = () => {
      menuPanel.hidden = true;
      menuToggle.setAttribute("aria-expanded", "false");
      menuToggle.setAttribute("aria-label", "Open navigation menu");
    };
    menuToggle.addEventListener("click", () => {
      const opening = menuPanel.hidden;
      menuPanel.hidden = !opening;
      menuToggle.setAttribute("aria-expanded", String(opening));
      menuToggle.setAttribute("aria-label", opening ? "Close navigation menu" : "Open navigation menu");
    });
    document.addEventListener("click", event => {
      if (!menuPanel.hidden && !event.target.closest(".menu")) closeMenu();
    });
    document.addEventListener("keydown", event => {
      if (event.key === "Escape") {
        closeMenu();
        menuToggle.focus();
      }
    });
  }

  document.querySelectorAll(".linkify").forEach(element => linkify(element, element.textContent));
  document.querySelectorAll("form[data-confirm]").forEach(form => {
    form.addEventListener("submit", event => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });
  const batchDeleteForm = document.getElementById("batch-delete-form");
  if (batchDeleteForm) {
    const selectAll = document.getElementById("select-all-pastes");
    const checkboxes = [...batchDeleteForm.querySelectorAll(".paste-select")];
    const deleteButton = document.getElementById("delete-selected");
    const selectedCount = document.getElementById("selected-count");
    const updateSelection = () => {
      const selected = checkboxes.filter(checkbox => checkbox.checked).length;
      selectedCount.textContent = `${selected} selected`;
      deleteButton.disabled = selected === 0;
      selectAll.checked = checkboxes.length > 0 && selected === checkboxes.length;
      selectAll.indeterminate = selected > 0 && selected < checkboxes.length;
    };
    selectAll.addEventListener("change", () => {
      checkboxes.forEach(checkbox => { checkbox.checked = selectAll.checked; });
      updateSelection();
    });
    checkboxes.forEach(checkbox => checkbox.addEventListener("change", updateSelection));
    batchDeleteForm.addEventListener("submit", event => {
      const selected = checkboxes.filter(checkbox => checkbox.checked).length;
      if (selected === 0 || !window.confirm(batchDeleteForm.dataset.confirmSelected)) {
        event.preventDefault();
      }
    });
    updateSelection();
  }
  document.querySelectorAll("[data-copy]").forEach(button => {
    button.addEventListener("click", async event => {
      event.preventDefault();
      const input = document.getElementById(button.dataset.copy);
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(input.value);
      } else {
        input.select();
        document.execCommand("copy");
      }
      const previous = button.textContent;
      button.textContent = "Copied";
      setTimeout(() => { button.textContent = previous; }, 1200);
    });
  });

  async function thumbnailFor(file) {
    const url = URL.createObjectURL(file);
    try {
      const image = new Image();
      image.src = url;
      await image.decode();
      const maximum = 720;
      const scale = Math.min(1, maximum / Math.max(image.naturalWidth, image.naturalHeight));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
      canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
      return await new Promise((resolve, reject) =>
        canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error("Could not create thumbnail.")), "image/jpeg", .82)
      );
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  function uploadWithProgress(formData, onProgress) {
    return new Promise((resolve, reject) => {
      const request = new XMLHttpRequest();
      request.open("POST", "/api/uploads");
      request.setRequestHeader("X-CSRF-Token", csrf);
      request.upload.addEventListener("progress", event => {
        if (event.lengthComputable) onProgress(event.loaded / event.total);
      });
      request.addEventListener("load", () => {
        let result = {};
        try { result = JSON.parse(request.responseText); } catch (_) {}
        if (request.status >= 200 && request.status < 300) resolve(result);
        else reject(new Error(result.error || `Upload failed (${request.status}).`));
      });
      request.addEventListener("error", () => reject(new Error("Network error during upload.")));
      request.send(formData);
    });
  }

  function initializeCreateForm() {
    const form = document.getElementById("paste-form");
    if (!form) return;
    const limits = JSON.parse(form.dataset.limits);
    const batchToken = form.dataset.batchToken;
    const input = document.getElementById("image-input");
    const dropZone = document.getElementById("drop-zone");
    const list = document.getElementById("upload-list");
    const text = document.getElementById("text");
    const title = document.getElementById("title");
    const createButton = document.getElementById("create-button");
    const errorBox = document.getElementById("form-error");
    const encryptionInputs = [...form.querySelectorAll('input[name="encrypted"]')];
    const uploads = [];
    let key = null;
    let dirty = false;
    let submitting = false;

    const encrypted = () => form.querySelector('input[name="encrypted"]:checked').value === "1";
    const showError = message => {
      errorBox.textContent = message;
      errorBox.hidden = !message;
    };
    const textBytes = () => encoder.encode(text.value).length;
    const totalBytes = () => textBytes() + uploads.filter(item => !item.removed).reduce((sum, item) => sum + item.file.size, 0);
    const refreshTotals = () => {
      document.getElementById("text-size").textContent = formatBytes(textBytes());
      document.getElementById("total-size").textContent = `Total original content: ${formatBytes(totalBytes())} / ${formatBytes(limits.paste_bytes)}`;
    };
    const lockEncryption = () => {
      encryptionInputs.forEach(control => { control.disabled = true; control.closest(".choice").classList.add("disabled"); });
    };
    const unlockEncryptionIfEmpty = () => {
      if (uploads.some(item => !item.removed)) return;
      encryptionInputs.forEach(control => { control.disabled = false; control.closest(".choice").classList.remove("disabled"); });
      key = null;
    };

    async function removeItem(item) {
      item.removed = true;
      item.element.remove();
      if (item.uploadId) {
        await fetch(`/api/uploads/${encodeURIComponent(item.uploadId)}`, {
          method: "DELETE",
          headers: {"X-CSRF-Token": csrf, "X-Batch-Token": batchToken}
        });
      }
      refreshTotals();
      unlockEncryptionIfEmpty();
    }

    async function addFile(file) {
      showError("");
      const activeCount = uploads.filter(item => !item.removed).length;
      if (activeCount >= limits.images) throw new Error(`A paste can contain at most ${limits.images} images.`);
      if (!["image/jpeg", "image/png", "image/gif"].includes(file.type)) throw new Error(`${file.name}: unsupported image type.`);
      if (file.size > limits.image_bytes) throw new Error(`${file.name}: exceeds ${formatBytes(limits.image_bytes)}.`);
      if (totalBytes() + file.size > limits.paste_bytes) throw new Error(`${file.name}: would exceed the total paste limit.`);

      dirty = true;
      lockEncryption();
      if (encrypted() && !key) key = nacl.randomBytes(nacl.secretbox.keyLength);
      const element = document.createElement("div");
      element.className = "upload-item";
      const preview = document.createElement("img");
      preview.alt = "";
      preview.src = URL.createObjectURL(file);
      const details = document.createElement("div");
      const name = document.createElement("strong");
      name.textContent = file.name;
      const status = document.createElement("div");
      status.className = "status";
      status.textContent = "Preparing…";
      const progress = document.createElement("progress");
      progress.max = 1; progress.value = 0;
      details.append(name, status, progress);
      const remove = document.createElement("button");
      remove.type = "button"; remove.className = "button"; remove.textContent = "Remove";
      remove.disabled = true;
      element.append(preview, details, remove);
      list.append(element);
      const item = {file, element, uploadId: null, removed: false, promise: null};
      uploads.push(item);
      remove.addEventListener("click", () => removeItem(item).catch(error => showError(error.message)));
      refreshTotals();

      item.promise = (async () => {
        const thumbnail = await thumbnailFor(file);
        let imagePayload = file;
        let thumbnailPayload = thumbnail;
        let originalName = file.name;
        if (encrypted()) {
          status.textContent = "Encrypting…";
          imagePayload = new Blob([encryptBytes(new Uint8Array(await file.arrayBuffer()), key)]);
          thumbnailPayload = new Blob([encryptBytes(new Uint8Array(await thumbnail.arrayBuffer()), key)]);
          originalName = b64url.encode(encryptBytes(encoder.encode(file.name), key));
        }
        if (item.removed) return;
        const data = new FormData();
        data.append("batch_token", batchToken);
        data.append("encrypted", encrypted() ? "1" : "0");
        data.append("original_name", originalName);
        data.append("original_mime", file.type);
        data.append("original_size", String(file.size));
        data.append("image", imagePayload, encrypted() ? "payload.bin" : file.name);
        data.append("thumbnail", thumbnailPayload, "thumbnail.bin");
        status.textContent = "Uploading…";
        const result = await uploadWithProgress(data, ratio => { progress.value = ratio; });
        item.uploadId = result.id;
        status.textContent = `Uploaded · ${formatBytes(file.size)}`;
        progress.value = 1;
        remove.disabled = false;
      })().catch(error => {
        status.textContent = "Upload failed";
        element.classList.add("failed");
        remove.disabled = false;
        throw error;
      });
      return item.promise;
    }

    async function addFiles(fileList) {
      for (const file of fileList) {
        try { await addFile(file); } catch (error) { showError(error.message); }
      }
      input.value = "";
    }

    document.getElementById("choose-images").addEventListener("click", () => input.click());
    input.addEventListener("change", () => addFiles([...input.files]));
    dropZone.addEventListener("dragover", event => { event.preventDefault(); dropZone.classList.add("dragover"); });
    dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
    dropZone.addEventListener("drop", event => {
      event.preventDefault(); dropZone.classList.remove("dragover"); addFiles([...event.dataTransfer.files]);
    });
    dropZone.addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); input.click(); }
    });
    [text, title].forEach(control => control.addEventListener("input", () => { dirty = true; refreshTotals(); }));
    encryptionInputs.forEach(control => control.addEventListener("change", () => { dirty = true; }));
    window.addEventListener("beforeunload", event => {
      if (dirty && !submitting) { event.preventDefault(); event.returnValue = ""; }
    });

    form.addEventListener("submit", async event => {
      event.preventDefault();
      showError("");
      createButton.disabled = true;
      createButton.textContent = "Waiting for uploads…";
      try {
        await Promise.all(uploads.filter(item => !item.removed).map(item => item.promise));
        const active = uploads.filter(item => !item.removed && item.uploadId);
        if (!text.value.trim() && active.length === 0) throw new Error("Add text or at least one image.");
        if (textBytes() > limits.text_bytes) throw new Error("Text exceeds the configured limit.");
        if (totalBytes() > limits.paste_bytes) throw new Error("Paste exceeds the total size limit.");
        createButton.textContent = encrypted() ? "Encrypting text…" : "Creating paste…";
        let storedText = text.value;
        if (encrypted() && text.value) {
          if (!key) key = nacl.randomBytes(nacl.secretbox.keyLength);
          storedText = b64url.encode(encryptBytes(encoder.encode(text.value), key));
        }
        const response = await fetch("/api/pastes", {
          method: "POST",
          headers: {"Content-Type": "application/json", "X-CSRF-Token": csrf},
          body: JSON.stringify({
            title: title.value,
            text: storedText,
            plaintext_text_bytes: textBytes(),
            encrypted: encrypted(),
            batch_token: batchToken,
            upload_ids: active.map(item => item.uploadId)
          })
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || "Could not create paste.");
        const shareUrl = result.share_url + (encrypted() ? `#k=${b64url.encode(key)}` : "");
        localStorage.setItem(`pastebox-delete-${result.id}`, result.delete_url);
        document.getElementById("share-url").value = shareUrl;
        document.getElementById("delete-url").value = result.delete_url;
        document.getElementById("open-paste").href = shareUrl;
        const qr = document.getElementById("qr-code");
        qr.replaceChildren(kjua({text: shareUrl, render: "svg", size: 220, ecLevel: "M"}));
        submitting = true; dirty = false;
        form.hidden = true;
        document.getElementById("created-result").hidden = false;
        window.scrollTo({top: 0, behavior: "smooth"});
      } catch (error) {
        showError(error.message);
        createButton.disabled = false;
        createButton.textContent = "Create paste";
      }
    });
    refreshTotals();
  }

  async function fetchAndDecrypt(url, key) {
    const response = await fetch(url);
    if (!response.ok) throw new Error("Could not load encrypted content.");
    return decryptBytes(new Uint8Array(await response.arrayBuffer()), key);
  }

  function downloadBlob(blob, name) {
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url; anchor.download = name; anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  }

  function initializePasteView() {
    const view = document.getElementById("paste-view");
    if (!view) return;
    const encrypted = view.dataset.encrypted === "1";
    const creatorUrl = localStorage.getItem(`pastebox-delete-${view.dataset.pasteId}`);
    if (creatorUrl) {
      const creatorLink = document.createElement("a");
      creatorLink.className = "button";
      creatorLink.href = creatorUrl;
      creatorLink.textContent = "Delete this paste";
      document.getElementById("creator-actions").append(creatorLink);
    }
    const textElement = document.getElementById("paste-text");
    if (!encrypted) {
      if (textElement) linkify(textElement, textElement.textContent);
      return;
    }
    const keyPanel = document.getElementById("key-required");
    const keyInput = document.getElementById("decryption-key");
    const errorBox = document.getElementById("decrypt-error");
    const content = document.getElementById("paste-content");
    let currentKey = null;
    const items = [...document.querySelectorAll(".gallery-item")];

    async function decryptView(keyText) {
      errorBox.hidden = true;
      try {
        const key = b64url.decode(keyText);
        if (key.length !== nacl.secretbox.keyLength) throw new Error("Invalid decryption key.");
        currentKey = key;
        if (textElement) {
          const response = await fetch(`${location.pathname}/text`);
          const data = await response.json();
          linkify(textElement, decoder.decode(decryptBytes(b64url.decode(data.content), key)));
        }
        for (const item of items) {
          const filename = decoder.decode(decryptBytes(b64url.decode(item.dataset.name), key));
          const imageBytes = item.dataset.thumbUrl
            ? await fetchAndDecrypt(item.dataset.thumbUrl, key)
            : await fetchAndDecrypt(item.dataset.url, key);
          const imageUrl = URL.createObjectURL(new Blob([imageBytes], {type: "image/jpeg"}));
          const image = document.createElement("img");
          image.src = imageUrl; image.alt = ""; image.loading = "lazy";
          const open = document.createElement("a");
          open.href = "#"; open.append(image);
          open.addEventListener("click", async event => {
            event.preventDefault();
            const original = await fetchAndDecrypt(item.dataset.url, key);
            const url = URL.createObjectURL(new Blob([original], {type: item.dataset.mime}));
            window.open(url, "_blank", "noopener");
            setTimeout(() => URL.revokeObjectURL(url), 60000);
          });
          const caption = document.createElement("figcaption");
          const label = document.createElement("span"); label.textContent = filename;
          const download = document.createElement("a"); download.href = "#"; download.textContent = "Download";
          download.addEventListener("click", async event => {
            event.preventDefault();
            const original = await fetchAndDecrypt(item.dataset.url, key);
            downloadBlob(new Blob([original], {type: item.dataset.mime}), filename);
          });
          caption.append(label, download);
          item.replaceChildren(open, caption);
          item.dataset.decryptedName = filename;
        }
        keyPanel.hidden = true;
        content.hidden = false;
      } catch (error) {
        errorBox.textContent = error.message;
        errorBox.hidden = false;
      }
    }

    document.getElementById("apply-key").addEventListener("click", () => decryptView(keyInput.value.trim()));
    keyInput.addEventListener("keydown", event => { if (event.key === "Enter") decryptView(keyInput.value.trim()); });
    const fragment = new URLSearchParams(location.hash.slice(1)).get("k");
    if (fragment) { keyInput.value = fragment; decryptView(fragment); }

    document.getElementById("download-all")?.addEventListener("click", async () => {
      if (!currentKey) { errorBox.textContent = "Decrypt the paste first."; errorBox.hidden = false; return; }
      const files = {};
      for (const item of items) {
        files[item.dataset.decryptedName] = await fetchAndDecrypt(item.dataset.url, currentKey);
      }
      downloadBlob(new Blob([fflate.zipSync(files)], {type: "application/zip"}), `${view.dataset.pasteId}-images.zip`);
    });
  }

  initializeCreateForm();
  initializePasteView();
})();

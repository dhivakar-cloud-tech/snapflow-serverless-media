(() => {
  const CFG = window.SNAPFLOW_CONFIG || {
    MODE: "local",
    API_BASE_URL: "",
    AWS_REGION: "ap-southeast-2",
    COGNITO_CLIENT_ID: "",
  };
  const IS_AWS = CFG.MODE === "aws";
  const API_BASE = (CFG.API_BASE_URL || "").replace(/\/$/, "");
  const COGNITO_ENDPOINT = `https://cognito-idp.${CFG.AWS_REGION || "ap-southeast-2"}.amazonaws.com/`;

  const state = {
    token: localStorage.getItem("snapflow_token") || "",
    user: JSON.parse(localStorage.getItem("snapflow_user") || "null"),
    authMode: "login", // "login" | "signup" | "verify"
    pendingEmail: "",
    items: [],
    selectedFile: null,
    previewUrl: "",
    activeModalItem: null,
    selectedVariantIdx: 0,
    pollTimer: null,
  };

  const $ = (id) => document.getElementById(id);

  function formatBytes(bytes) {
    if (!bytes && bytes !== 0) return "—";
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  function resolveVariantUrl(v) {
    if (!v) return "";
    if (v.cdn_url && v.cdn_url.startsWith("http")) return v.cdn_url;
    return v.cdn_path || "";
  }

  async function cognitoCall(targetAction, body) {
    const res = await fetch(COGNITO_ENDPOINT, {
      method: "POST",
      headers: {
        "Content-Type": "application/x-amz-json-1.1",
        "X-Amz-Target": `AWSCognitoIdentityProviderService.${targetAction}`,
      },
      body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.message || data.__type || "Cognito request failed");
    }
    return data;
  }

  async function api(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (state.token) {
      headers["Authorization"] = `Bearer ${state.token}`;
    }
    const resp = await fetch(`${API_BASE}${path}`, { ...options, headers });
    if (resp.status === 401) {
      leaveApp();
      throw new Error("Session expired. Please sign in again.");
    }
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({ detail: resp.statusText }));
      throw new Error(err.detail || "Request failed");
    }
    return resp.json();
  }

  function showView(view) {
    const isGallery = view === "gallery";
    $("view-gallery").classList.toggle("hidden", !isGallery);
    $("view-upload").classList.toggle("hidden", isGallery);
    $("nav-gallery").classList.toggle("active", isGallery);
    $("nav-upload").classList.toggle("active", !isGallery);
    if (isGallery) {
      loadGallery();
    }
  }

  function enterApp() {
    $("auth-screen").classList.add("hidden");
    $("app-shell").classList.remove("hidden");
    const name = state.user?.name || "User";
    $("user-name").textContent = name;
    $("user-avatar").textContent = name.charAt(0).toUpperCase();
    $("user-email-badge").textContent = state.user?.email ? `Signed in as ${state.user.email}` : "";
    showView("gallery");
  }

  function leaveApp() {
    localStorage.removeItem("snapflow_token");
    localStorage.removeItem("snapflow_user");
    state.token = "";
    state.user = null;
    $("app-shell").classList.add("hidden");
    $("auth-screen").classList.remove("hidden");
  }

  // ---- Auth (Local User DB OR Live Amazon Cognito) ----
  function updateAuthUI() {
    const mode = state.authMode;
    $("auth-error").classList.add("hidden");
    $("name-field-wrap").classList.toggle("hidden", mode !== "signup");
    $("password-field-wrap").classList.toggle("hidden", mode === "verify");
    $("verify-code-wrap").classList.toggle("hidden", mode !== "verify");
    $("password-input").required = mode !== "verify";

    if (mode === "signup") {
      $("auth-heading").textContent = "Create your SnapFlow account";
      $("auth-subtitle").textContent = "Save your email & password to keep your uploaded images private to your account";
      $("auth-submit-btn").textContent = "Create Account";
      $("auth-switch-prompt").textContent = "Already have an account?";
      $("btn-toggle-auth").textContent = "Sign in";
      $("email-input").value = "";
      $("password-input").value = "";
    } else if (mode === "verify") {
      $("auth-heading").textContent = "Verify your email";
      $("auth-subtitle").textContent = `Enter the 6-digit Cognito verification code sent to ${state.pendingEmail}`;
      $("auth-submit-btn").textContent = "Confirm Account";
      $("auth-switch-prompt").textContent = "Already verified?";
      $("btn-toggle-auth").textContent = "Back to Sign in";
    } else {
      $("auth-heading").textContent = "Sign in to SnapFlow";
      $("auth-subtitle").textContent = "Enter your saved email and password to view your personal media workspace";
      $("auth-submit-btn").textContent = "Sign In";
      $("auth-switch-prompt").textContent = "Don't have an account?";
      $("btn-toggle-auth").textContent = "Sign up";
    }
  }

  $("btn-toggle-auth").addEventListener("click", () => {
    state.authMode = state.authMode === "login" ? "signup" : "login";
    updateAuthUI();
  });

  $("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("auth-error").classList.add("hidden");
    const email = $("email-input").value.trim().toLowerCase();
    const password = $("password-input").value;

    try {
      if (IS_AWS) {
        if (state.authMode === "signup") {
          await cognitoCall("SignUp", {
            ClientId: CFG.COGNITO_CLIENT_ID,
            Username: email,
            Password: password,
            UserAttributes: [{ Name: "email", Value: email }],
          });
          state.pendingEmail = email;
          state.authMode = "verify";
          updateAuthUI();
          return;
        }
        if (state.authMode === "verify") {
          await cognitoCall("ConfirmSignUp", {
            ClientId: CFG.COGNITO_CLIENT_ID,
            Username: state.pendingEmail || email,
            ConfirmationCode: $("verify-code-input").value.trim(),
          });
          state.authMode = "login";
          updateAuthUI();
          $("email-input").value = state.pendingEmail || email;
          return;
        }
        const authRes = await cognitoCall("InitiateAuth", {
          AuthFlow: "USER_PASSWORD_AUTH",
          ClientId: CFG.COGNITO_CLIENT_ID,
          AuthParameters: { USERNAME: email, PASSWORD: password },
        });
        const idToken = authRes.AuthenticationResult?.IdToken;
        if (!idToken) throw new Error("Cognito did not return an ID token.");
        state.token = idToken;
        state.user = {
          email,
          name: email.split("@")[0].replace(".", " ").title ? email.split("@")[0] : email.split("@")[0],
          provider: "Amazon Cognito (AWS)",
        };
      } else {
        const isSignup = state.authMode === "signup";
        const endpoint = isSignup ? "/api/auth/signup" : "/api/auth/login";
        const payload = isSignup
          ? { name: $("name-input").value, email, password }
          : { email, password };
        const res = await fetch(endpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Authentication failed");
        state.token = data.token;
        state.user = data.user;
      }

      localStorage.setItem("snapflow_token", state.token);
      localStorage.setItem("snapflow_user", JSON.stringify(state.user));
      enterApp();
    } catch (err) {
      $("auth-error").textContent = err.message;
      $("auth-error").classList.remove("hidden");
    }
  });

  $("btn-logout").addEventListener("click", leaveApp);
  $("nav-gallery").addEventListener("click", () => showView("gallery"));
  $("nav-upload").addEventListener("click", () => {
    resetUploadUI();
    showView("upload");
  });
  $("btn-new-upload").addEventListener("click", () => {
    resetUploadUI();
    showView("upload");
  });
  $("btn-empty-upload").addEventListener("click", () => {
    resetUploadUI();
    showView("upload");
  });
  $("btn-refresh").addEventListener("click", loadGallery);
  $("search-input").addEventListener("input", renderGallery);

  // ---- Split Gallery (Your Images + Default Images) ----
  async function loadGallery() {
    try {
      const data = await api("/api/images");
      state.items = data.items || [];
      renderGallery();
    } catch (err) {
      console.error(err);
    }
  }

  function buildAssetCard(item) {
    const variants = item.variants || [];
    const best = variants.find((v) => v.key === "medium_800") || variants[0];
    const webHd = variants.find((v) => v.key === "web_1080") || variants[variants.length - 1];
    const isReady = item.status === "READY";

    let savingsHtml = "";
    if (isReady && item.orig_size_bytes && webHd) {
      const pct = Math.max(0, Math.round((1 - webHd.size_bytes / item.orig_size_bytes) * 100));
      savingsHtml = `${formatBytes(item.orig_size_bytes)} → ${formatBytes(webHd.size_bytes)} <span class="asset-savings">(-${pct}%)</span>`;
    } else {
      savingsHtml = `Status: ${item.status}`;
    }

    const typeBadge = item.is_default
      ? `<span class="asset-type-badge">Default Image</span>`
      : `<span class="asset-type-badge user-own">Your Upload</span>`;

    const footerTag = item.is_default
      ? "Default Image • CloudFront Edge"
      : `Uploaded by ${state.user?.email || "you"} • CloudFront Edge`;

    const card = document.createElement("div");
    card.className = "asset-card";
    card.innerHTML = `
      <div class="asset-thumb-wrap">
        ${best ? `<img src="${resolveVariantUrl(best)}" alt="${item.filename}" loading="lazy" />` : ""}
        <span class="asset-badge status-pill ${isReady ? "ready" : "processing"}">
          ${isReady ? "● READY" : "● PROCESSING"}
        </span>
        ${typeBadge}
      </div>
      <div class="asset-body">
        <div class="asset-title">${item.filename}</div>
        <div class="asset-stats">${savingsHtml}</div>
        <span class="edge-tag">${footerTag}</span>
      </div>
    `;
    if (isReady) {
      card.addEventListener("click", () => openModal(item));
    }
    return card;
  }

  function renderGallery() {
    const query = $("search-input").value.trim().toLowerCase();
    const filtered = state.items.filter((i) =>
      (i.filename || "").toLowerCase().includes(query)
    );

    const userItems = filtered.filter((i) => !i.is_default);
    const defaultItems = filtered.filter((i) => i.is_default);

    const totalUserCount = state.items.filter((i) => !i.is_default).length;
    const totalDefaultCount = state.items.filter((i) => i.is_default).length;

    $("gallery-count").textContent = `${state.items.length} total`;
    $("user-images-count").textContent = String(totalUserCount);
    $("default-images-count").textContent = String(totalDefaultCount);

    const userGrid = $("user-gallery-grid");
    const defaultGrid = $("default-gallery-grid");
    userGrid.innerHTML = "";
    defaultGrid.innerHTML = "";

    if (totalUserCount === 0) {
      $("user-gallery-empty").classList.remove("hidden");
    } else {
      $("user-gallery-empty").classList.add("hidden");
      userItems.forEach((item) => userGrid.appendChild(buildAssetCard(item)));
    }

    defaultItems.forEach((item) => defaultGrid.appendChild(buildAssetCard(item)));
  }

  // ---- Upload Flow ----
  function resetUploadUI() {
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
    state.selectedFile = null;
    $("file-input").value = "";
    $("dropzone-empty").classList.remove("hidden");
    $("dropzone-preview").classList.add("hidden");
    $("btn-start-upload").disabled = true;
    $("upload-card").classList.remove("hidden");
    $("processing-card").classList.add("hidden");
    $("proc-done-actions").classList.add("hidden");
  }

  function handleFileSelect(file) {
    if (!file) return;
    state.selectedFile = file;
    if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
    state.previewUrl = URL.createObjectURL(file);

    $("preview-thumb").src = state.previewUrl;
    $("preview-name").textContent = file.name;
    $("preview-info").textContent = `Ready to upload • ${formatBytes(file.size)} • ${file.type || "image"}`;
    $("dropzone-empty").classList.add("hidden");
    $("dropzone-preview").classList.remove("hidden");
    $("btn-start-upload").disabled = false;
  }

  $("dropzone").addEventListener("click", (e) => {
    if (e.target.id === "btn-change-file") return;
    $("file-input").click();
  });
  $("btn-change-file").addEventListener("click", (e) => {
    e.stopPropagation();
    $("file-input").click();
  });
  $("file-input").addEventListener("change", (e) => handleFileSelect(e.target.files[0]));

  $("dropzone").addEventListener("dragover", (e) => {
    e.preventDefault();
    $("dropzone").classList.add("dragover");
  });
  $("dropzone").addEventListener("dragleave", () => $("dropzone").classList.remove("dragover"));
  $("dropzone").addEventListener("drop", (e) => {
    e.preventDefault();
    $("dropzone").classList.remove("dragover");
    handleFileSelect(e.dataTransfer.files[0]);
  });

  function updateStepper(stage, isReady) {
    document.querySelectorAll(".step").forEach((el) => {
      const num = Number(el.dataset.step);
      el.classList.remove("done", "active");
      const dot = el.querySelector(".step-dot");
      if (isReady || num < stage) {
        el.classList.add("done");
        dot.textContent = "✓";
      } else if (num === stage) {
        el.classList.add("active");
        dot.textContent = String(num);
      } else {
        dot.textContent = String(num);
      }
    });
  }

  $("btn-start-upload").addEventListener("click", async () => {
    if (!state.selectedFile) return;
    const selectedVariants = Array.from(
      document.querySelectorAll('input[name="variant"]:checked')
    ).map((c) => c.value);

    $("upload-card").classList.add("hidden");
    $("processing-card").classList.remove("hidden");
    $("proc-thumb").src = state.previewUrl;
    $("proc-filename").textContent = state.selectedFile.name;
    $("proc-badge").className = "status-pill processing";
    $("proc-badge").textContent = "Status: UPLOADING";
    $("proc-progress-bar").style.width = "15%";
    updateStepper(1, false);

    try {
      const presign = await api("/api/upload-url", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          filename: state.selectedFile.name,
          content_type: state.selectedFile.type || "image/jpeg",
          variants: selectedVariants.length ? selectedVariants : ["thumb_300", "medium_800", "web_1080"],
        }),
      });
      $("proc-job-id").textContent = `Job ID: ${presign.image_id}`;

      $("proc-progress-bar").style.width = "65%";
      const putResp = await fetch(presign.upload_url, {
        method: "PUT",
        headers: { "Content-Type": state.selectedFile.type || "image/jpeg" },
        body: state.selectedFile,
      });
      if (!putResp.ok) throw new Error("Direct S3 upload failed");

      $("proc-progress-bar").style.width = "100%";
      $("proc-upload-label").textContent = "Uploaded to Private S3 (100%) — processing via SQS → Worker Lambda";
      $("proc-badge").textContent = "Status: PROCESSING";
      updateStepper(2, false);

      state.pollTimer = setInterval(async () => {
        try {
          const job = await api(`/api/images/${presign.image_id}`);
          const ready = job.status === "READY";
          updateStepper(job.stage || (ready ? 4 : 3), ready);
          if (ready) {
            clearInterval(state.pollTimer);
            state.pollTimer = null;
            $("proc-badge").className = "status-pill ready";
            $("proc-badge").textContent = "Status: READY";
            $("proc-done-actions").classList.remove("hidden");
          }
        } catch (err) {
          console.error(err);
        }
      }, IS_AWS ? 1200 : 450);
    } catch (err) {
      $("proc-badge").textContent = `Error: ${err.message}`;
    }
  });

  $("btn-upload-another").addEventListener("click", resetUploadUI);
  $("btn-view-in-gallery").addEventListener("click", () => showView("gallery"));

  // ---- Detail Modal ----
  function openModal(item) {
    state.activeModalItem = item;
    const variants = item.variants || [];
    state.selectedVariantIdx = Math.max(0, variants.length - 1);

    $("modal-category").textContent = item.is_default ? "Default Image / Detail" : "Your Image / Detail";
    $("modal-filename").textContent = item.filename;
    $("modal-dimensions").textContent =
      `Original: ${item.orig_width || "?"} × ${item.orig_height || "?"} px • ${formatBytes(item.orig_size_bytes)}`;

    if (item.is_default) {
      $("modal-ttl").textContent = "Default Image • Shared across all users";
      $("btn-delete-asset").classList.add("hidden");
    } else {
      const daysLeft = item.expires_at
        ? Math.max(1, Math.ceil((item.expires_at - Date.now() / 1000) / 86400))
        : 7;
      $("modal-ttl").textContent = `Auto-expires in ${daysLeft} days (DynamoDB TTL)`;
      $("btn-delete-asset").classList.remove("hidden");
    }

    renderModalVariants();
    $("detail-modal").classList.remove("hidden");
  }

  function renderModalVariants() {
    const item = state.activeModalItem;
    const variants = item?.variants || [];
    const list = $("modal-variants");
    list.innerHTML = "";

    variants.forEach((v, idx) => {
      const url = resolveVariantUrl(v);
      const row = document.createElement("div");
      row.className = `variant-row ${idx === state.selectedVariantIdx ? "selected" : ""}`;
      row.innerHTML = `
        <div>
          <div class="variant-row-title">${v.label} — ${formatBytes(v.size_bytes)}</div>
          <div class="muted small">${v.width} × ${v.height} • ${v.format}</div>
        </div>
        <a class="variant-dl" href="${url}" target="_blank" download="${item.filename.replace(/\.[^.]+$/, "")}_${v.key}.webp">Download</a>
      `;
      row.addEventListener("click", (e) => {
        if (e.target.tagName === "A") return;
        state.selectedVariantIdx = idx;
        renderModalVariants();
      });
      list.appendChild(row);
    });

    const active = variants[state.selectedVariantIdx] || variants[0];
    if (active) {
      const url = resolveVariantUrl(active);
      $("modal-image").src = url;
      $("modal-cdn-url").value = url.startsWith("http") ? url : `${window.location.origin}${url}`;
    }
  }

  $("btn-close-modal").addEventListener("click", () => {
    $("detail-modal").classList.add("hidden");
    $("copy-toast").classList.add("hidden");
  });

  $("btn-copy-link").addEventListener("click", async () => {
    await navigator.clipboard.writeText($("modal-cdn-url").value);
    $("copy-toast").classList.remove("hidden");
    setTimeout(() => $("copy-toast").classList.add("hidden"), 2000);
  });

  $("btn-delete-asset").addEventListener("click", async () => {
    if (!state.activeModalItem || state.activeModalItem.is_default) return;
    await api(`/api/images/${state.activeModalItem.image_id}`, { method: "DELETE" });
    $("detail-modal").classList.add("hidden");
    loadGallery();
  });

  // Boot
  $("cognito-mode-label").textContent = IS_AWS
    ? `Secured by Amazon Cognito (${CFG.AWS_REGION})`
    : "Secured by Amazon Cognito (Local User Database)";

  if (IS_AWS) {
    $("email-input").value = "";
    $("password-input").value = "";
  }

  if (state.token && state.user) {
    enterApp();
  }
})();

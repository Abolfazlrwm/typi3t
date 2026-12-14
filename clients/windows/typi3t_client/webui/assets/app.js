/* typi3t web shell — no framework, no CDN. */
(function () {
  "use strict";

  const PAGE_META = {
    home: { title: "دیکته", sub: "دیکتهٔ فارسی آفلاین، در محل نشانگر" },
    studio: { title: "استودیو", sub: "فایل صوتی → متن ویرایش‌شده" },
    translate: { title: "ترجمه", sub: "متنی و شنیداری، با provider قابل انتخاب" },
    models: { title: "مدل‌ها", sub: "وضعیت فایل‌های محلی و مسیرها" },
    settings: { title: "تنظیمات", sub: "موتور، دیکته، صدا و دیکشنری" },
  };

  const ICONS = {
    mic: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0"/><path d="M12 18v3"/></svg>',
    chip: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3"/></svg>',
    speaker: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 10v4h4l5 4V6L8 10H4Z"/><path d="M16 9a4 4 0 0 1 0 6"/><path d="M18.5 6.5a8 8 0 0 1 0 11"/></svg>',
    core: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v3M12 18v3M3 12h3M18 12h3"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.4"/></svg>',
  };

  const BACKENDS = { shenava: "Shenava", tinyasr: "tinyasr", fake: "آزمایشی" };
  const SOURCES = { microphone: "میکروفن", system: "صدای سیستم" };
  const PROFILES = { normal: "عادی", classroom: "کلاس درس" };
  const MODES = { "push-to-talk": "نگه‌داشتن", toggle: "تغییر وضعیت" };

  const state = {
    page: "home",
    values: null,
    meta: null,
    devices: [],
    deviceDefault: null,
    deviceError: "",
    models: null,
    history: [],
    replacements: {},
    dirty: false,
    hotkeyCapture: false,
    pingFailures: 0,
    warnedOffline: false,
    studio: {
      job: null,
      running: false,
      uploading: false,
      pollTimer: null,
      history: [],
      plain: false,
    },
    translate: {
      settings: null,
      languages: [],
      providers: [],
      engines: [],
      loaded: false,
      busy: false,
      voicesLoaded: false,
    },
  };

  let busyCount = 0;
  let checkTimer = null;

  // ── tiny helpers ───────────────────────────────────────────
  const $ = (selector, root) => (root || document).querySelector(selector);
  const $$ = (selector, root) => Array.from((root || document).querySelectorAll(selector));

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function escapeAttr(value) {
    return escapeHtml(value);
  }

  function prettyKey(part) {
    const key = String(part || "").toLowerCase();
    const names = {
      ctrl: "Ctrl", control: "Ctrl", alt: "Alt", shift: "Shift", win: "Win",
      meta: "Win", space: "Space", enter: "Enter", escape: "Esc", esc: "Esc",
      backspace: "Backspace", delete: "Delete", insert: "Insert", tab: "Tab",
      pageup: "PgUp", pagedown: "PgDn", home: "Home", end: "End",
      left: "←", right: "→", up: "↑", down: "↓",
    };
    if (names[key]) return names[key];
    if (/^f\d{1,2}$/.test(key)) return key.toUpperCase();
    return key.length === 1 ? key.toUpperCase() : key;
  }

  function prettyHotkey(spec) {
    const parts = String(spec || "").split("+").filter(Boolean);
    return parts.length ? parts.map(prettyKey).join(" + ") : "—";
  }

  function formatBytes(bytes) {
    const value = Number(bytes || 0);
    if (!value) return "۰";
    const units = ["بایت", "کیلوبایت", "مگابایت", "گیگابایت"];
    let index = 0;
    let size = value;
    while (size >= 1024 && index < units.length - 1) {
      size /= 1024;
      index += 1;
    }
    const text = new Intl.NumberFormat("fa-IR", {
      maximumFractionDigits: size < 10 ? 1 : 0,
    }).format(size);
    return text + " " + units[index];
  }

  function radioValue(name) {
    const input = document.querySelector('input[name="' + name + '"]:checked');
    return input ? input.value : "";
  }

  function setRadio(name, value) {
    $$('input[name="' + name + '"]').forEach((input) => {
      input.checked = input.value === value;
    });
  }

  function setStatus(selector, message, kind) {
    const node = $(selector);
    if (!node) return;
    node.textContent = message;
    node.className = "status-line" + (kind ? " " + kind : "");
  }

  function toast(message, kind, timeout) {
    const box = $("#toasts");
    const node = document.createElement("div");
    node.className = "toast " + (kind || "info");
    node.textContent = message;
    box.appendChild(node);
    const delay = timeout === undefined ? 4200 : timeout;
    if (delay > 0) {
      setTimeout(() => {
        node.classList.add("out");
        setTimeout(() => node.remove(), 220);
      }, delay);
    }
  }

  function setBusy(on) {
    busyCount = Math.max(0, busyCount + (on ? 1 : -1));
    $("#busy").classList.toggle("hidden", busyCount === 0);
  }

  async function api(path, options) {
    const opts = options || {};
    const init = { method: opts.method || "GET", headers: {}, cache: "no-store" };
    if (opts.body !== undefined) {
      init.method = opts.method || "POST";
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(opts.body);
    }
    const response = await fetch(path, init);
    let data = {};
    try {
      data = await response.json();
    } catch (error) {
      data = {};
    }
    if (!response.ok) {
      throw new Error(data.error || "HTTP " + response.status);
    }
    return data;
  }

  // ── routing ────────────────────────────────────────────────
  function showPage(page, updateUrl) {
    if (!PAGE_META[page]) page = "home";
    state.page = page;
    $$(".nav-item").forEach((item) => {
      item.classList.toggle("active", item.dataset.page === page);
    });
    $$(".page").forEach((section) => {
      section.classList.toggle("active", section.id === "page-" + page);
    });
    $("#page-title").textContent = PAGE_META[page].title;
    $("#page-sub").textContent = PAGE_META[page].sub;
    document.title = "typi3t — " + PAGE_META[page].title;
    if (updateUrl !== false) {
      const url = new URL(location.href);
      if (page === "home") url.searchParams.delete("page");
      else url.searchParams.set("page", page);
      history.replaceState(null, "", url);
    }
    window.scrollTo(0, 0);
    if (page === "models" && !state.models) refreshModels();
    if (page === "home") loadHistory();
    if (page === "studio") loadStudioHistory();
    if (page === "translate") loadTranslate();
    if (page !== "studio") {
      const audio = $("#studio-audio");
      if (audio) audio.pause();
    }
    if (page !== "translate") {
      const audio = $("#translate-audio");
      if (audio) audio.pause();
    }
  }

  // ── config ─────────────────────────────────────────────────
  function markDirty(dirty) {
    state.dirty = !!dirty;
    $("#dirty-dot").classList.toggle("dirty", state.dirty);
    $("#save-state").textContent = state.dirty
      ? "تغییرات ذخیره نشده"
      : "تغییرات ذخیره شده است";
  }

  function applyConfig(payload) {
    state.values = payload.values || {};
    state.meta = payload.meta || {};
    state.replacements = Object.assign({}, state.values.replacements || {});
    const values = state.values;
    const meta = state.meta;

    $("#version").textContent = meta.version || "0.1.0";
    setRadio("backend", values.backend || "shenava");
    setRadio("hotkey_mode", values.hotkey_mode || "push-to-talk");
    setRadio("capture_source", values.capture_source || "microphone");

    const modelDir =
      values.model_dir || (meta.shenava && meta.shenava.ok ? meta.shenava.path : "");
    const tinyDir =
      values.tinyasr_dir || (meta.tinyasr && meta.tinyasr.ok ? meta.tinyasr.path : "");

    $("#model_dir").value = modelDir || "";
    $("#tinyasr_dir").value = tinyDir || "";
    $("#tinyasr_beam").value = values.tinyasr_beam == null ? 4 : values.tinyasr_beam;
    $("#tinyasr_langs").value = values.tinyasr_langs || "fa";
    $("#hotkey").value = values.hotkey || "";
    $("#language").value = values.language || "fa";
    $("#inject_method").value = values.inject_method || "sendinput";
    $("#overlay_style").value = values.overlay_style || "pill";
    $("#streaming").checked = !!values.streaming;
    $("#preview").checked = !!values.preview;
    $("#cancel_on_escape").checked = values.cancel_on_escape !== false;
    $("#save_history").checked = values.save_history !== false;
    $("#polish").checked = !!values.polish;
    $("#polish_prompt").value = values.polish_prompt || "";
    $("#prefer_wasapi").checked = !!values.prefer_wasapi;
    $("#profile").value = values.profile || "normal";
    $("#autostart").checked = !!meta.autostart;

    renderHotkeyChips(values.hotkey);
    updateEngineHint();
    updateSourceUi();
    renderDevices();
    renderRules();
    renderHomeStats();
    updateCoreState(meta.core_running);
    checkPaths();
    markDirty(false);
  }

  function renderHotkeyChips(spec) {
    const box = $("#hero-hotkey");
    const parts = String(spec || "").split("+").filter(Boolean);
    if (!parts.length) {
      box.innerHTML = "";
      return;
    }
    box.innerHTML = parts
      .map(
        (part, index) =>
          '<span class="key">' +
          escapeHtml(prettyKey(part)) +
          "</span>" +
          (index < parts.length - 1 ? '<span class="plus">+</span>' : "")
      )
      .join("");
  }

  // ── dictation history ──────────────────────────────────────
  function renderHistory() {
    const list = $("#history-list");
    if (!list) return;
    const entries = state.history || [];
    if (!entries.length) {
      list.innerHTML =
        '<p class="dictation-empty">هنوز دیکته‌ای ثبت نشده است. اولین بار که متن تایپ شد، اینجا می‌آید.</p>';
      return;
    }
    list.innerHTML = entries
      .map(
        (entry) =>
          '<article class="dictation-item">' +
          '<div class="dictation-meta">' +
          '<span class="dictation-when">' +
          escapeHtml(formatWhen(entry.ts)) +
          "</span>" +
          '<span class="dictation-actions">' +
          '<button type="button" class="link-btn" data-history-copy="' +
          escapeAttr(entry.id) +
          '">کپی</button>' +
          '<button type="button" class="link-btn danger" data-history-delete="' +
          escapeAttr(entry.id) +
          '">حذف</button>' +
          "</span>" +
          "</div>" +
          '<p class="dictation-text" dir="auto">' +
          escapeHtml(entry.text) +
          "</p>" +
          "</article>"
      )
      .join("");
  }

  async function loadHistory() {
    try {
      const data = await api("/api/history");
      state.history = data.entries || [];
    } catch (error) {
      state.history = [];
    }
    renderHistory();
  }

  async function copyHistoryEntry(id) {
    const entry = (state.history || []).find((item) => item.id === id);
    if (!entry) return;
    try {
      await navigator.clipboard.writeText(entry.text);
      toast("متن در کلیپ‌بورد کپی شد.", "success");
    } catch (error) {
      toast("کپی نشد: " + error.message, "error");
    }
  }

  async function deleteHistoryEntry(id) {
    try {
      await api("/api/history/delete", { body: { id: id } });
      state.history = (state.history || []).filter((item) => item.id !== id);
      renderHistory();
    } catch (error) {
      toast("حذف نشد: " + error.message, "error");
    }
  }

  async function clearHistory() {
    const entries = state.history || [];
    if (!entries.length) return;
    try {
      await api("/api/history/clear", { body: {} });
      state.history = [];
      renderHistory();
      toast("تاریخچه پاک شد.", "success");
    } catch (error) {
      toast("پاک نشد: " + error.message, "error");
    }
  }

  function renderHomeStats() {
    if (!state.values) return;
    const values = state.values;
    const meta = state.meta || {};
    const engineOk =
      values.backend === "shenava"
        ? !!(meta.shenava && meta.shenava.ok)
        : values.backend === "tinyasr"
        ? !!(meta.tinyasr && meta.tinyasr.ok)
        : true;

    const stats = [
      {
        icon: "mic",
        label: "هات‌کی",
        value: prettyHotkey(values.hotkey),
        note: MODES[values.hotkey_mode] || "نگه‌داشتن",
      },
      {
        icon: "chip",
        label: "موتور تشخیص",
        value: BACKENDS[values.backend] || values.backend,
        note: engineOk ? "مدل آماده است" : "مدل پیدا نشد",
        noteClass: engineOk ? "ok" : "warn",
      },
      {
        icon: "speaker",
        label: "منبع صدا",
        value: SOURCES[values.capture_source] || values.capture_source,
        note: PROFILES[values.profile] || values.profile,
      },
      {
        icon: "core",
        label: "هستهٔ محلی",
        value: meta.core_running ? "فعال" : "خاموش",
        note: meta.core_running ? "آمادهٔ دیکته" : "با اجرای typi3t روشن می‌شود",
        noteClass: meta.core_running ? "ok" : "warn",
      },
    ];

    $("#home-stats").innerHTML = stats
      .map(
        (stat) =>
          '<article class="card stat">' +
          '<div class="stat-top">' +
          ICONS[stat.icon] +
          "<span>" +
          escapeHtml(stat.label) +
          "</span></div>" +
          '<div class="stat-value" dir="auto">' +
          escapeHtml(stat.value) +
          "</div>" +
          '<div class="stat-note ' +
          (stat.noteClass || "") +
          '">' +
          escapeHtml(stat.note) +
          "</div></article>"
      )
      .join("");
  }

  function updateCoreState(running) {
    const box = $("#core-state");
    box.classList.toggle("ok", !!running);
    box.classList.toggle("off", !running);
    $("#core-state-text").textContent = running ? "هسته فعال است" : "هسته خاموش است";
  }

  function updateEngineHint() {
    const backend = radioValue("backend");
    const hints = {
      shenava:
        "Shenava موتور پیش‌فرض فارسی است؛ مدل ۴۳۸ مگابایتی همراه برنامه نصب می‌شود.",
      tinyasr:
        "tinyasr سبک‌تر و سریع‌تر است، اما مجوز GPL-3.0 دارد و در بستهٔ نصب نیست.",
      fake: "backend آزمایشی برای بررسی رابط؛ هیچ تشخیص واقعی انجام نمی‌شود.",
    };
    $("#engine-hint").textContent = hints[backend] || "";
  }

  function updateSourceUi() {
    const system = radioValue("capture_source") === "system";
    $("#device").disabled = system;
    $("#devices-refresh").disabled = system;
    $("#source-hint").textContent = system
      ? "صدای بلندگوها ضبط می‌شود (WASAPI loopback)؛ مناسب کلاس و جلسهٔ آنلاین."
      : "صدای میکروفن ضبط می‌شود؛ دستگاه را از فهرست زیر انتخاب کن.";
  }

  // ── devices ────────────────────────────────────────────────
  function renderDevices() {
    const select = $("#device");
    if (!select) return;
    const values = state.values || {};
    const wantedKey = values.device_key || "";
    const wantedIndex = values.device;

    const options = ['<option value="">خودکار (پیش‌فرض ویندوز)</option>'];
    if (state.deviceError) {
      options.push(
        '<option value="" disabled>(' +
          escapeHtml(state.deviceError) +
          ")</option>"
      );
    }
    state.devices.forEach((device) => {
      const marker =
        device.index === state.deviceDefault ? " — پیش‌فرض" : "";
      options.push(
        '<option value="' +
          device.index +
          '" data-key="' +
          escapeAttr(device.key) +
          '">[' +
          device.index +
          "] " +
          escapeHtml(device.name || "?") +
          marker +
          " (" +
          escapeHtml(device.host_api || "?") +
          ")</option>"
      );
    });
    select.innerHTML = options.join("");

    let selected = "";
    if (wantedKey) {
      const match = state.devices.find((device) => device.key === wantedKey);
      if (match) selected = String(match.index);
    }
    if (!selected && wantedIndex !== null && wantedIndex !== undefined && wantedIndex !== "") {
      selected = String(wantedIndex);
    }
    select.value = selected;
  }

  function selectedDeviceKey() {
    const select = $("#device");
    if (!select || !select.value) return "";
    const option = select.selectedOptions[0];
    return option ? option.dataset.key || "" : "";
  }

  async function loadDevices() {
    try {
      const data = await api("/api/devices");
      state.devices = data.devices || [];
      state.deviceDefault = data.default == null ? null : data.default;
      state.deviceError = data.ok ? "" : data.error || "دستگاه‌ها خوانده نشدند";
    } catch (error) {
      state.devices = [];
      state.deviceError = error.message;
    }
    renderDevices();
  }

  async function probeSource() {
    const source = radioValue("capture_source") || "microphone";
    const body = { source: source };
    if (source === "microphone") {
      const value = $("#device").value;
      body.device = value === "" ? null : Number(value);
    }
    const meter = $("#probe-meter");
    meter.className = "meter";
    meter.firstElementChild.style.width = "10%";
    setStatus(
      "#probe-status",
      source === "system"
        ? "در حال تست صدای سیستم… یک صدا پخش کن."
        : "در حال تست میکروفن… یک لحظه صحبت کن."
    );
    try {
      const result = await api("/api/probe", { body: body });
      const level = Number(result.level || 0);
      meter.firstElementChild.style.width =
        Math.max(4, Math.min(100, Math.round(level * 100))) + "%";
      meter.classList.add(result.good ? "good" : "bad");
      setStatus(
        "#probe-status",
        result.label +
          ": اوج صدا " +
          level.toFixed(3) +
          " — " +
          (result.good ? "خوب" : "کم بود؛ دستگاه یا پخش صدا را بررسی کن."),
        result.good ? "ok" : "warn"
      );
    } catch (error) {
      meter.classList.add("bad");
      setStatus("#probe-status", "تست نشد: " + error.message, "bad");
    }
  }

  // ── model checks ───────────────────────────────────────────
  function scheduleCheck() {
    clearTimeout(checkTimer);
    checkTimer = setTimeout(checkPaths, 450);
  }

  async function checkPaths() {
    const model = $("#model_dir").value.trim();
    const tiny = $("#tinyasr_dir").value.trim();
    try {
      const result = await api("/api/check", {
        body: { model_dir: model, tinyasr_dir: tiny },
      });
      setStatus(
        "#model-status",
        result.shenava_ok
          ? "مدل Shenava سالم است (model.onnx + tokens.txt)."
          : "model.onnx یا tokens.txt پیدا نشد.",
        result.shenava_ok ? "ok" : "bad"
      );
      setStatus(
        "#tinyasr-status",
        result.tinyasr_ok
          ? "فایل‌های tinyasr کامل هستند."
          : "tinyasr.dll، en-fa.tzf یا silero_vad.onnx پیدا نشد.",
        result.tinyasr_ok ? "ok" : "bad"
      );
    } catch (error) {
      setStatus("#model-status", "بررسی ممکن نشد: " + error.message, "bad");
    }
  }

  // ── models page ────────────────────────────────────────────
  async function refreshModels() {
    try {
      const data = await api("/api/models");
      state.models = data;
      renderModels(data);
    } catch (error) {
      $("#model-cards").innerHTML =
        '<div class="card"><p class="hint">مدل‌ها خوانده نشدند: ' +
        escapeHtml(error.message) +
        "</p></div>";
    }
  }

  function renderModels(data) {
    const cards = [
      {
        key: "shenava",
        title: "Shenava",
        role: "موتور پیش‌فرض فارسی",
        hint: "model.onnx + tokens.txt",
        info: data.shenava,
      },
      {
        key: "tinyasr",
        title: "tinyasr",
        role: "اختیاری · fa/en · GPL-3.0",
        hint: "tinyasr.dll + en-fa.tzf + silero_vad.onnx",
        info: data.tinyasr,
      },
      {
        key: "diarization",
        title: "دیاریزیشن",
        role: "pyannote + CAM++",
        hint: "segmentation.onnx + embedding.onnx",
        info: data.diarization,
      },
    ];

    $("#model-cards").innerHTML = cards
      .map((card) => {
        const info = card.info || {};
        let badge = '<span class="badge idle">نصب نشده</span>';
        if (info.ok) badge = '<span class="badge ok">آماده</span>';
        else if (info.exists) badge = '<span class="badge bad">ناقص</span>';
        return (
          '<article class="card model-card">' +
          '<div class="model-head"><div>' +
          '<div class="model-name">' +
          escapeHtml(card.title) +
          "</div>" +
          '<div class="model-role">' +
          escapeHtml(card.role) +
          "</div></div>" +
          badge +
          "</div>" +
          '<div class="model-path">' +
          escapeHtml(info.path || "—") +
          "</div>" +
          '<div class="model-meta"><span>' +
          (info.bytes ? formatBytes(info.bytes) : "—") +
          "</span><span>" +
          escapeHtml(card.hint) +
          "</span></div>" +
          '<div class="model-actions"><button type="button" class="btn ghost small" data-open-folder="' +
          card.key +
          '">باز کردن پوشه</button></div>' +
          "</article>"
        );
      })
      .join("");
  }

  async function openFolder(key) {
    try {
      await api("/api/open-folder", { body: { key: key } });
    } catch (error) {
      toast("پوشه باز نشد: " + error.message, "error");
    }
  }

  // ── rules ──────────────────────────────────────────────────
  function renderRules() {
    const entries = Object.entries(state.replacements || {});
    const box = $("#rules");
    if (!entries.length) {
      box.innerHTML =
        '<div class="empty">هنوز قاعده‌ای ثبت نشده است. اولین اسم یا اصطلاح را اضافه کن.</div>';
      return;
    }
    box.innerHTML = entries
      .map(
        ([heard, fixed]) =>
          '<div class="rule-row">' +
          '<span class="rule-heard" title="' +
          escapeAttr(heard) +
          '">' +
          escapeHtml(heard) +
          "</span>" +
          '<span class="rule-arrow">←</span>' +
          '<span class="rule-fixed" title="' +
          escapeAttr(fixed) +
          '">' +
          escapeHtml(fixed || "—") +
          "</span>" +
          '<button type="button" class="icon-btn" title="حذف" data-rule="' +
          encodeURIComponent(heard) +
          '">×</button></div>'
      )
      .join("");
  }

  function addRule() {
    const heard = $("#rule-heard").value.trim();
    const fixed = $("#rule-fixed").value.trim();
    if (!heard) {
      toast("عبارت شنیده‌شده خالی است.", "warn");
      $("#rule-heard").focus();
      return;
    }
    state.replacements[heard] = fixed;
    $("#rule-heard").value = "";
    $("#rule-fixed").value = "";
    $("#rule-heard").focus();
    renderRules();
    markDirty(true);
  }

  // ── hotkey capture ─────────────────────────────────────────
  function startHotkeyCapture() {
    state.hotkeyCapture = true;
    $("#hotkey").classList.add("capturing");
    const button = $("#hotkey-capture");
    button.textContent = "کلیدها را بزن…";
    button.classList.add("primary");
  }

  function stopHotkeyCapture() {
    state.hotkeyCapture = false;
    $("#hotkey").classList.remove("capturing");
    const button = $("#hotkey-capture");
    button.textContent = "ضبط کلید";
    button.classList.remove("primary");
  }

  function normalizeKey(raw) {
    const key = String(raw || "").toLowerCase();
    if (["control", "ctrl", "alt", "altgraph", "shift", "meta", "os", "win"].includes(key)) {
      return undefined; // modifier only: keep waiting
    }
    const names = {
      " ": "space",
      spacebar: "space",
      esc: "escape",
      escape: "escape",
      return: "enter",
      enter: "enter",
      tab: "tab",
      backspace: "backspace",
      insert: "insert",
      delete: "delete",
      del: "delete",
      home: "home",
      end: "end",
      pageup: "pageup",
      pagedown: "pagedown",
      arrowup: "up",
      arrowdown: "down",
      arrowleft: "left",
      arrowright: "right",
    };
    if (names[key]) return names[key];
    if (/^f([1-9]|1[0-9]|2[0-4])$/.test(key)) return key;
    if (/^[a-z]$/.test(key)) return key;
    if (/^[0-9]$/.test(key)) return key;
    return null; // unsupported by the backend parser
  }

  // ── save / close ───────────────────────────────────────────
  function readForm() {
    return {
      backend: radioValue("backend"),
      model_dir: $("#model_dir").value.trim(),
      tinyasr_dir: $("#tinyasr_dir").value.trim(),
      tinyasr_beam: Number($("#tinyasr_beam").value || 4),
      tinyasr_langs: $("#tinyasr_langs").value.trim() || "fa",
      hotkey: $("#hotkey").value.trim(),
      hotkey_mode: radioValue("hotkey_mode"),
      language: $("#language").value.trim() || "fa",
      inject_method: $("#inject_method").value,
      overlay_style: $("#overlay_style").value,
      streaming: $("#streaming").checked,
      preview: $("#preview").checked,
      cancel_on_escape: $("#cancel_on_escape").checked,
      save_history: $("#save_history").checked,
      polish: $("#polish").checked,
      polish_prompt: $("#polish_prompt").value.trim(),
      capture_source: radioValue("capture_source") || "microphone",
      device: $("#device").value === "" ? null : Number($("#device").value),
      device_key: selectedDeviceKey(),
      prefer_wasapi: $("#prefer_wasapi").checked,
      profile: $("#profile").value,
      replacements: Object.assign({}, state.replacements),
      autostart: $("#autostart").checked,
    };
  }

  async function saveSettings() {
    if (!state.values) return;
    const payload = readForm();
    setBusy(true);
    try {
      const result = await api("/api/config", { body: payload });
      applyConfig(result);
      if (result.meta) renderModelsFromMeta(result.meta);
      toast(result.message || "ذخیره شد.", "success");
      (result.warnings || []).forEach((warning) => toast(warning, "warn", 7000));
    } catch (error) {
      toast("ذخیره نشد: " + error.message, "error", 9000);
    } finally {
      setBusy(false);
    }
  }

  function renderModelsFromMeta(meta) {
    if (!state.models) return;
    state.models.shenava = meta.shenava;
    state.models.tinyasr = meta.tinyasr;
    renderModels(state.models);
  }

  async function browseField(name) {
    const input = document.querySelector('[name="' + name + '"]');
    if (!input) return;
    setBusy(true);
    try {
      toast("پنجرهٔ انتخاب پوشه باز شد؛ اگر دیده نشد Alt+Tab بزن.", "info", 3500);
      const result = await api("/api/browse", {
        body: { initial: input.value.trim() },
      });
      if (result.path) {
        input.value = result.path;
        markDirty(true);
        scheduleCheck();
      }
    } catch (error) {
      toast("انتخاب پوشه ممکن نشد: " + error.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function closeShell() {
    setBusy(true);
    $("#save-state").textContent = "در حال بستن…";
    try {
      await api("/api/quit", { body: {} });
    } catch (error) {
      /* the server may drop the socket while closing */
    }
    setTimeout(() => window.close(), 250);
  }

  // ── studio ─────────────────────────────────────────────────
  const STUDIO_EXTENSIONS = ["wav", "mp3", "m4a", "ogg", "flac", "webm"];
  const STUDIO_STATUS = {
    uploaded: "آپلود شد",
    running: "در حال رونویسی",
    done: "آماده",
    error: "خطا",
    cancelled: "لغو شد",
  };

  function formatClock(seconds) {
    const total = Math.max(0, Math.round(Number(seconds) || 0));
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    const mm = String(minutes).padStart(2, "0");
    const ss = String(secs).padStart(2, "0");
    return hours ? hours + ":" + mm + ":" + ss : mm + ":" + ss;
  }

  function formatWhen(timestamp) {
    try {
      return new Intl.DateTimeFormat("fa-IR", {
        dateStyle: "short",
        timeStyle: "short",
      }).format(new Date(Number(timestamp) * 1000));
    } catch (error) {
      return "";
    }
  }

  function faNumber(value) {
    return new Intl.NumberFormat("fa-IR").format(Number(value) || 0);
  }

  function autoGrow(textarea) {
    textarea.style.height = "auto";
    textarea.style.height = textarea.scrollHeight + 2 + "px";
  }

  function studioText() {
    return $$("#studio-segments .seg-text")
      .map((node) => node.value.trim())
      .filter(Boolean)
      .join("\n");
  }

  function updateStudioCount() {
    const text = $$("#studio-segments .seg-text")
      .map((node) => node.value.trim())
      .join(" ");
    const words = text.trim() ? text.trim().split(/\s+/).length : 0;
    const count = $("#studio-count");
    if (count) {
      count.textContent =
        faNumber($$("#studio-segments .segment").length) +
        " قطعه · " +
        faNumber(words) +
        " واژه";
    }
  }

  function studioShowRun(running) {
    $("#studio-run").hidden = !running;
    if (running) $("#studio-options").hidden = true;
  }

  function studioUseJob(job) {
    state.studio.job = job;
    $("#studio-drop").hidden = true;
    $("#studio-upload").hidden = false;
    $("#studio-file-name").textContent = job.name || "—";
    $("#studio-file-duration").textContent = job.duration
      ? formatClock(job.duration)
      : "";
    $("#studio-progress-bar").style.width = "100%";
    setStatus(
      "#studio-upload-status",
      job.duration ? "فایل آماده است · " + formatClock(job.duration) : "فایل آماده است.",
      "ok"
    );

    const running = job.status === "running";
    const done = job.status === "done";
    studioShowRun(running);
    $("#studio-options").hidden = running || done;
    $("#studio-editor").hidden = !done;
    if (!running && !done) {
      setStatus(
        "#studio-status",
        job.error || (job.status === "cancelled" ? "لغو شد." : ""),
        job.status === "error" ? "bad" : job.status === "cancelled" ? "warn" : ""
      );
    } else if (running) {
      setStatus("#studio-status", "", "");
    }
    if (done) renderStudioEditor(job);
    renderStudioHistory();
  }

  function studioReset(keepHistory) {
    stopStudioPoll();
    state.studio.job = null;
    state.studio.running = false;
    state.studio.uploading = false;
    state.studio.plain = false;
    const audio = $("#studio-audio");
    if (audio) {
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
    }
    $("#studio-drop").hidden = false;
    $("#studio-upload").hidden = true;
    $("#studio-options").hidden = true;
    $("#studio-run").hidden = true;
    $("#studio-editor").hidden = true;
    $("#studio-file").value = "";
    $("#studio-progress").classList.remove("indeterminate");
    $("#studio-progress-bar").style.width = "0";
    setStatus("#studio-upload-status", "", "");
    setStatus("#studio-status", "", "");
    setStatus("#studio-save-status", "", "");
    if (!keepHistory) renderStudioHistory();
  }

  function studioUpload(file) {
    if (!file) return;
    if (state.studio.uploading) return;
    const extension = (String(file.name).split(".").pop() || "").toLowerCase();
    if (STUDIO_EXTENSIONS.indexOf(extension) < 0) {
      toast("این پسوند پشتیبانی نمی‌شود؛ WAV یا MP3/M4A/FLAC بده.", "warn");
      return;
    }
    if (file.size > 1024 * 1024 * 1024) {
      toast("حجم فایل بیشتر از ۱ گیگابایت است.", "warn");
      return;
    }
    studioReset(true);
    state.studio.uploading = true;
    $("#studio-drop").hidden = true;
    $("#studio-upload").hidden = false;
    $("#studio-file-name").textContent = file.name;
    $("#studio-file-duration").textContent = "";
    setStatus("#studio-upload-status", "در حال آپلود…", "");
    $("#studio-progress").classList.remove("indeterminate");
    $("#studio-progress-bar").style.width = "2%";

    const request = new XMLHttpRequest();
    request.open(
      "POST",
      "/api/studio/upload?name=" + encodeURIComponent(file.name)
    );
    request.setRequestHeader("Content-Type", "application/octet-stream");
    request.upload.onprogress = (event) => {
      if (!event.lengthComputable || !event.total) return;
      const percent = Math.max(2, Math.round((event.loaded / event.total) * 100));
      $("#studio-progress-bar").style.width = percent + "%";
      setStatus(
        "#studio-upload-status",
        "در حال آپلود… " + faNumber(percent) + "٪",
        ""
      );
    };
    request.onerror = () => {
      state.studio.uploading = false;
      setStatus("#studio-upload-status", "آپلود ناموفق بود؛ دوباره تلاش کن.", "bad");
      $("#studio-progress").classList.add("indeterminate");
    };
    request.onload = () => {
      state.studio.uploading = false;
      let data = {};
      try {
        data = JSON.parse(request.responseText || "{}");
      } catch (error) {
        data = {};
      }
      if (request.status !== 200 || !data.ok) {
        setStatus(
          "#studio-upload-status",
          "آپلود نشد: " + (data.error || "HTTP " + request.status),
          "bad"
        );
        $("#studio-progress").classList.add("indeterminate");
        return;
      }
      studioUseJob(data.job);
      loadStudioHistory();
      $("#studio-start").focus();
    };
    request.send(file);
  }

  async function startStudioJob() {
    const job = state.studio.job;
    if (!job) return;
    const diarize = $("#studio-diarize").checked;
    setBusy(true);
    try {
      const data = await api("/api/studio/transcribe", {
        body: {
          id: job.id,
          diarize: diarize,
          speakers: diarize ? Number($("#studio-speakers").value) : -1,
        },
      });
      studioUseJob(data.job);
      studioPoll();
      loadStudioHistory();
    } catch (error) {
      setStatus("#studio-status", "شروع نشد: " + error.message, "bad");
    } finally {
      setBusy(false);
    }
  }

  function stopStudioPoll() {
    if (state.studio.pollTimer) {
      clearTimeout(state.studio.pollTimer);
      state.studio.pollTimer = null;
    }
  }

  function studioPoll() {
    stopStudioPoll();
    const job = state.studio.job;
    if (!job) return;
    const identifier = job.id;
    state.studio.running = true;
    studioShowRun(true);
    $("#studio-run-text").textContent =
      "در حال رونویسی… " +
      (job.diarize ? "با تفکیک گوینده. " : "") +
      "بسته به طول فایل چند دقیقه طول می‌کشد.";

    const tick = async () => {
      if (!state.studio.job || state.studio.job.id !== identifier) return;
      let latest;
      try {
        latest = (await api("/api/studio/job?id=" + encodeURIComponent(identifier))).job;
      } catch (error) {
        state.studio.pollTimer = setTimeout(tick, 1800);
        return;
      }
      if (!state.studio.job || state.studio.job.id !== identifier) return;
      studioUseJob(latest);
      if (latest.status === "running") {
        state.studio.pollTimer = setTimeout(tick, 900);
        return;
      }
      state.studio.running = false;
      loadStudioHistory();
      if (latest.status === "done") {
        toast("رونویسی آماده شد؛ متن را ویرایش و ذخیره کن.", "success", 6000);
      } else if (latest.status === "cancelled") {
        toast("رونویسی لغو شد.", "warn");
      } else {
        toast("رونویسی ناموفق: " + (latest.error || "خطای نامشخص"), "error", 9000);
      }
    };
    state.studio.pollTimer = setTimeout(tick, 500);
  }

  async function cancelStudioJob() {
    const job = state.studio.job;
    if (!job || !state.studio.running) return;
    try {
      await api("/api/studio/cancel", { body: { id: job.id } });
      toast("درخواست لغو فرستاده شد…", "info");
    } catch (error) {
      toast("لغو نشد: " + error.message, "error");
    }
  }

  function renderStudioEditor(job) {
    $("#studio-editor-name").textContent = job.name || "—";
    const meta = [formatClock(job.duration)];
    meta.push(faNumber((job.segments || []).length) + " قطعه");
    if (job.diarize) meta.push("تفکیک گوینده");
    $("#studio-editor-meta").textContent = meta.join(" · ");

    const audio = $("#studio-audio");
    const source = "/api/studio/audio?id=" + encodeURIComponent(job.id);
    if (audio.getAttribute("src") !== source) {
      audio.src = source;
    }
    audio.ontimeupdate = () => highlightStudioSegment(audio.currentTime);

    const box = $("#studio-segments");
    box.innerHTML = (job.segments || [])
      .map((segment, index) => {
        const speaker = segment.speaker
          ? '<span class="speaker-chip">گوینده ' + faNumber(segment.speaker) + "</span>"
          : '<span class="speaker-chip none">—</span>';
        return (
          '<div class="segment" data-index="' +
          index +
          '">' +
          '<button type="button" class="seg-time" data-seek="' +
          segment.start +
          '">' +
          formatClock(segment.start) +
          " → " +
          formatClock(segment.end) +
          "</button>" +
          speaker +
          '<textarea class="seg-text" rows="1" dir="rtl" spellcheck="false">' +
          escapeHtml(segment.text || "") +
          "</textarea></div>"
        );
      })
      .join("");

    $$("#studio-segments .seg-text").forEach((node) => {
      autoGrow(node);
      node.addEventListener("input", () => {
        autoGrow(node);
        updateStudioCount();
      });
    });
    $("#studio-plain").hidden = !state.studio.plain;
    $("#studio-plain-text").value = studioText();
    updateStudioCount();
  }

  function highlightStudioSegment(currentTime) {
    const rows = $$("#studio-segments .segment");
    if (!rows.length || !state.studio.job) return;
    const segments = state.studio.job.segments || [];
    let active = -1;
    for (let index = 0; index < segments.length; index += 1) {
      if (
        currentTime >= segments[index].start &&
        currentTime < segments[index].end
      ) {
        active = index;
        break;
      }
    }
    rows.forEach((row, index) => {
      row.classList.toggle("playing", index === active);
    });
  }

  function collectStudioSegments() {
    if (!state.studio.job) return [];
    const segments = state.studio.job.segments || [];
    return $$("#studio-segments .segment")
      .map((row) => {
        const origin = segments[Number(row.dataset.index)] || {};
        const text = row.querySelector(".seg-text").value.trim();
        return {
          start: origin.start || 0,
          end: origin.end || 0,
          speaker: origin.speaker || null,
          text: text,
        };
      })
      .filter((segment) => segment.text);
  }

  async function saveStudio() {
    const job = state.studio.job;
    if (!job) return;
    const segments = collectStudioSegments();
    if (!segments.length) {
      toast("متنی برای ذخیره وجود ندارد.", "warn");
      return;
    }
    setBusy(true);
    try {
      const result = await api("/api/studio/save", {
        body: {
          id: job.id,
          format: $("#studio-format").value,
          segments: segments,
        },
      });
      if (result.cancelled) {
        toast("ذخیره لغو شد.", "info");
      } else {
        setStatus("#studio-save-status", "ذخیره شد: " + result.path, "ok");
        toast("فایل ذخیره شد.", "success");
      }
    } catch (error) {
      setStatus("#studio-save-status", "ذخیره نشد: " + error.message, "bad");
      toast("ذخیره نشد: " + error.message, "error", 8000);
    } finally {
      setBusy(false);
    }
  }

  async function copyStudioText() {
    const text = studioText();
    if (!text) {
      toast("متنی برای کپی نیست.", "warn");
      return;
    }
    try {
      await navigator.clipboard.writeText(text);
      toast("متن کپی شد.", "success");
    } catch (error) {
      toast("کپی نشد؛ از نمای «متن یکجا» دستی انتخاب کن.", "warn", 6000);
    }
  }

  function toggleStudioPlain() {
    state.studio.plain = !state.studio.plain;
    const plain = $("#studio-plain");
    plain.hidden = !state.studio.plain;
    if (state.studio.plain) {
      $("#studio-plain-text").value = studioText();
    }
  }

  async function loadStudioHistory() {
    try {
      const data = await api("/api/studio/history");
      state.studio.history = data.jobs || [];
    } catch (error) {
      return;
    }
    renderStudioHistory();
  }

  function renderStudioHistory() {
    const box = $("#studio-history");
    if (!box) return;
    const jobs = state.studio.history || [];
    if (!jobs.length) {
      box.innerHTML = '<div class="empty">هنوز فایلی رونویسی نشده است.</div>';
      return;
    }
    const active = state.studio.job ? state.studio.job.id : "";
    box.innerHTML = jobs
      .map((job) => {
        const badge =
          job.status === "done"
            ? '<span class="badge ok">آماده</span>'
            : job.status === "running"
            ? '<span class="badge idle">در حال کار</span>'
            : job.status === "error"
            ? '<span class="badge bad">خطا</span>'
            : '<span class="badge idle">آپلود</span>';
        return (
          '<div class="history-item' +
          (job.id === active ? " active" : "") +
          '" data-studio-job="' +
          job.id +
          '" role="button" tabindex="0">' +
          '<div class="history-main"><div class="history-name">' +
          escapeHtml(job.name) +
          '</div><div class="history-meta">' +
          escapeHtml(formatWhen(job.created)) +
          " · " +
          formatClock(job.duration) +
          "</div></div>" +
          badge +
          '<button type="button" class="history-del" data-studio-delete="' +
          job.id +
          '" title="حذف">×</button></div>'
        );
      })
      .join("");
  }

  async function openStudioJob(identifier) {
    try {
      const data = await api("/api/studio/job?id=" + encodeURIComponent(identifier));
      studioUseJob(data.job);
      if (data.job.status === "running") studioPoll();
    } catch (error) {
      toast("فایل باز نشد: " + error.message, "error");
    }
  }

  async function deleteStudioJob(identifier) {
    if (!confirm("این فایل صوتی و متن آن حذف شود؟")) return;
    try {
      await api("/api/studio/delete", { body: { id: identifier } });
      if (state.studio.job && state.studio.job.id === identifier) studioReset();
      await loadStudioHistory();
      toast("حذف شد.", "success");
    } catch (error) {
      toast("حذف نشد: " + error.message, "error");
    }
  }

  function bindStudio() {
    const drop = $("#studio-drop");
    const input = $("#studio-file");
    if (!drop || !input) return;

    drop.addEventListener("click", () => input.click());
    drop.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        input.click();
      }
    });
    ["dragenter", "dragover"].forEach((name) => {
      drop.addEventListener(name, (event) => {
        event.preventDefault();
        drop.classList.add("drag");
      });
    });
    ["dragleave", "drop"].forEach((name) => {
      drop.addEventListener(name, (event) => {
        event.preventDefault();
        drop.classList.remove("drag");
      });
    });
    drop.addEventListener("drop", (event) => {
      const files = event.dataTransfer ? event.dataTransfer.files : null;
      if (files && files.length) studioUpload(files[0]);
    });
    input.addEventListener("change", () => {
      if (input.files && input.files.length) studioUpload(input.files[0]);
    });

    $("#studio-diarize").addEventListener("change", () => {
      $("#studio-speakers-field").classList.toggle(
        "disabled",
        !$("#studio-diarize").checked
      );
      $("#studio-speakers").disabled = !$("#studio-diarize").checked;
    });
    $("#studio-speakers").disabled = true;

    $("#studio-start").addEventListener("click", startStudioJob);
    $("#studio-cancel").addEventListener("click", cancelStudioJob);
    $("#studio-clear").addEventListener("click", () => studioReset());
    $("#studio-again").addEventListener("click", () => {
      $("#studio-editor").hidden = true;
      $("#studio-options").hidden = false;
      setStatus("#studio-status", "", "");
    });
    $("#studio-translate").addEventListener("click", () => {
      const text = studioText();
      if (!text) {
        toast("متنی برای ترجمه نیست.", "warn");
        return;
      }
      try {
        sessionStorage.setItem("typi3t.translate.text", text);
      } catch (error) {
        /* private mode is unlikely inside the app window */
      }
      showPage("translate");
      toast("متن استودیو به صفحهٔ ترجمه رفت.", "success");
    });
    $("#studio-save").addEventListener("click", saveStudio);
    $("#studio-copy").addEventListener("click", copyStudioText);
    $("#studio-toggle-plain").addEventListener("click", toggleStudioPlain);
    $("#studio-history-refresh").addEventListener("click", loadStudioHistory);

    $("#studio-history").addEventListener("click", (event) => {
      const remove = event.target.closest("[data-studio-delete]");
      if (remove) {
        event.stopPropagation();
        deleteStudioJob(remove.dataset.studioDelete);
        return;
      }
      const item = event.target.closest("[data-studio-job]");
      if (item) openStudioJob(item.dataset.studioJob);
    });
    $("#studio-history").addEventListener("keydown", (event) => {
      if (event.key !== "Enter") return;
      const item = event.target.closest("[data-studio-job]");
      if (item) openStudioJob(item.dataset.studioJob);
    });

    $("#studio-segments").addEventListener("click", (event) => {
      const seek = event.target.closest("[data-seek]");
      if (!seek) return;
      const audio = $("#studio-audio");
      const seconds = Number(seek.dataset.seek) || 0;
      audio.currentTime = Math.max(0, seconds - 0.05);
      audio.play().catch(() => {});
    });

    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape" || state.hotkeyCapture) return;
      if (state.studio.running) {
        cancelStudioJob();
        return;
      }
      const audio = $("#studio-audio");
      if (audio && !audio.paused) audio.pause();
    });
  }

  // ── translate ──────────────────────────────────────────────
  function translateSettings() {
    return state.translate.settings || {};
  }

  function translateParams() {
    const settings = translateSettings();
    return {
      provider: ($("#translate-provider-select").value || settings.provider || "openai"),
      base_url: ($("#translate-base-url").value || settings.base_url || "").trim(),
      model: ($("#translate-model").value || settings.model || "").trim(),
    };
  }

  function updateTranslateCount() {
    const text = $("#translate-input").value;
    const words = text.trim() ? text.trim().split(/\s+/).length : 0;
    $("#translate-count").textContent =
      faNumber(text.length) + " نویسه · " + faNumber(words) + " واژه";
  }

  function renderTranslateHeader() {
    const settings = translateSettings();
    const providers = state.translate.providers || [];
    const preset = providers.find((item) => item.code === settings.provider);
    const label = preset ? preset.label : "provider تنظیم نشده";
    const model = settings.model || "—";
    $("#translate-provider-label").textContent = label + " · " + model;
    const ready =
      settings.provider === "openai"
        ? !!settings.has_key
        : !!settings.base_url && !!settings.model;
    const dot = $("#translate-dot");
    dot.classList.toggle("ok", ready);
    dot.classList.toggle("bad", !ready);
    $("#translate-provider-hint").textContent = preset ? preset.hint : "";
  }

  function renderTranslateLanguages() {
    const languages = state.translate.languages || [];
    const source = $("#translate-source");
    const target = $("#translate-target");
    const settings = translateSettings();
    source.innerHTML = languages
      .map(
        (item) =>
          '<option value="' +
          escapeAttr(item.code) +
          '">' +
          escapeHtml(item.label) +
          (item.code === "auto" ? "" : " (" + escapeHtml(item.code) + ")") +
          "</option>"
      )
      .join("");
    target.innerHTML = languages
      .filter((item) => item.code !== "auto")
      .map(
        (item) =>
          '<option value="' +
          escapeAttr(item.code) +
          '">' +
          escapeHtml(item.label) +
          " (" +
          escapeHtml(item.code) +
          ")</option>"
      )
      .join("");
    source.value = settings.source || "auto";
    target.value = settings.target || "fa";
  }

  function fillTranslateForm() {
    const settings = translateSettings();
    const providers = state.translate.providers || [];
    const select = $("#translate-provider-select");
    select.innerHTML = providers
      .map(
        (item) =>
          '<option value="' +
          escapeAttr(item.code) +
          '">' +
          escapeHtml(item.label) +
          "</option>"
      )
      .join("");
    select.value = settings.provider || "openai";
    $("#translate-base-url").value = settings.base_url || "";
    $("#translate-model").value = settings.model || "";
    $("#translate-key").value = "";
    $("#translate-key-state").textContent = settings.has_key
      ? "کلید ذخیره شده است."
      : "کلید ذخیره نشده است.";
    $("#translate-key-state").classList.toggle("ok", !!settings.has_key);
    const speed = $("#translate-tts-speed");
    if (speed) speed.value = settings.tts_speed || 1;
    if (state.translate.engines.length) {
      renderTtsEngines();
    } else {
      const voice = $("#translate-voice");
      if (settings.voice && !$$("#translate-voice option").some((node) => node.value === settings.voice)) {
        const option = document.createElement("option");
        option.value = settings.voice;
        option.textContent = settings.voice;
        voice.appendChild(option);
      }
      voice.value = settings.voice || "";
    }
    renderTranslateHeader();
  }

  function applyStudioTranslateText() {
    let pending = "";
    try {
      pending = sessionStorage.getItem("typi3t.translate.text") || "";
      if (pending) sessionStorage.removeItem("typi3t.translate.text");
    } catch (error) {
      pending = "";
    }
    if (!pending) return;
    $("#translate-input").value = pending;
    $("#translate-output").value = "";
    updateTranslateCount();
    setStatus(
      "#translate-status",
      "متن استودیو بارگذاری شد؛ زبان مقصد را انتخاب و ترجمه کن.",
      "ok"
    );
  }

  async function loadTranslate(force) {
    if (state.translate.loaded && !force) {
      applyStudioTranslateText();
      return;
    }
    try {
      const data = await api("/api/translate/settings");
      state.translate.settings = data.settings || {};
      state.translate.languages = data.languages || [];
      state.translate.providers = data.providers || [];
      state.translate.loaded = true;
      renderTranslateLanguages();
      fillTranslateForm();
      loadTranslateVoices();
      applyStudioTranslateText();
    } catch (error) {
      setStatus("#translate-status", "تنظیمات ترجمه خوانده نشد: " + error.message, "bad");
    }
  }

  function ttsEngines() {
    return state.translate.engines || [];
  }

  function activeTtsEngine() {
    const code = $("#translate-tts-engine").value || "sapi";
    return ttsEngines().find((item) => item.code === code) || null;
  }

  function ttsVoiceOptions(engine) {
    const seen = new Map();
    (engine.catalog || []).forEach((item) => seen.set(item.code, item));
    (engine.voices || []).forEach((item) => seen.set(item.code, item));
    return Array.from(seen.values());
  }

  function renderTtsVoices(preferred) {
    const engine = activeTtsEngine();
    const select = $("#translate-voice");
    const options = engine ? ttsVoiceOptions(engine) : [];
    const current = preferred !== undefined ? preferred : select.value;
    select.innerHTML =
      '<option value="">پیش‌فرض موتور</option>' +
      options
        .map(
          (item) =>
            '<option value="' +
            escapeAttr(item.code) +
            '">' +
            escapeHtml(item.label || item.code) +
            "</option>"
        )
        .join("");
    select.value = options.some((item) => item.code === current) ? current : "";
    const install = $("#translate-tts-install");
    const canInstall = engine && (engine.code === "piper" || engine.code === "ava");
    install.hidden = !canInstall || !!(engine && engine.available);
    if (engine) {
      install.textContent = engine.code === "piper" ? "نصب Piper" : "نصب tiny-ava";
      const missing = (engine.missing || []).join("، ");
      $("#translate-tts-hint").textContent =
        (engine.hint || "") + (engine.available || !missing ? "" : " · ناقص: " + missing);
    } else {
      $("#translate-tts-hint").textContent = "";
    }
  }

  function renderTtsEngines() {
    const settings = translateSettings();
    const select = $("#translate-tts-engine");
    const engines = ttsEngines();
    select.innerHTML = engines
      .map(
        (item) =>
          '<option value="' +
          escapeAttr(item.code) +
          '">' +
          escapeHtml(item.label) +
          (item.available ? "" : " (نصب نشده)") +
          "</option>"
      )
      .join("");
    const wanted = settings.tts_engine || "sapi";
    select.value = engines.some((item) => item.code === wanted)
      ? wanted
      : (engines[0] && engines[0].code) || "sapi";
    renderTtsVoices(settings.voice || "");
  }

  async function loadTranslateVoices() {
    if (state.translate.voicesLoaded) return;
    state.translate.voicesLoaded = true;
    try {
      const data = await api("/api/translate/voices", { body: {} });
      state.translate.engines = data.engines || [];
      if (!state.translate.engines.length && data.voices) {
        state.translate.engines = [
          {
            code: "sapi",
            label: "صدای ویندوز (SAPI)",
            available: true,
            missing: [],
            hint: "",
            catalog: [],
            voices: data.voices.map((name) => ({ code: name, label: name })),
          },
        ];
      }
      renderTtsEngines();
    } catch (error) {
      state.translate.voicesLoaded = false;
      setStatus("#translate-settings-status", "فهرست صداها خوانده نشد: " + error.message, "bad");
    }
  }

  async function installTtsModel() {
    const engine = activeTtsEngine();
    if (!engine || (engine.code !== "piper" && engine.code !== "ava")) return;
    let voice = $("#translate-voice").value;
    if (engine.code === "piper" && !voice) {
      voice = (engine.catalog && engine.catalog[0] && engine.catalog[0].code) || "fa_IR-gyro-medium";
    }
    setBusy(true);
    setStatus(
      "#translate-settings-status",
      "در حال دانلود مدل… بسته به سرعت اتصال چند دقیقه طول می‌کشد.",
      ""
    );
    try {
      const data = await api("/api/translate/tts/install", {
        body: { engine: engine.code, voice: voice },
      });
      if (data.engines) state.translate.engines = data.engines;
      renderTtsEngines();
      if (voice) {
        state.translate.voicesLoaded = true;
        $("#translate-voice").value = voice;
      }
      setStatus("#translate-settings-status", "نصب کامل شد.", "ok");
      toast("مدل صدا نصب شد.", "success");
    } catch (error) {
      setStatus("#translate-settings-status", "نصب نشد: " + error.message, "bad");
      toast("نصب مدل ناموفق: " + error.message, "error", 9000);
    } finally {
      setBusy(false);
    }
  }

  async function saveTranslateSettings() {
    const params = translateParams();
    const voice = $("#translate-voice").value;
    const payload = {
      provider: params.provider,
      base_url: params.base_url,
      model: params.model,
      source: $("#translate-source").value,
      target: $("#translate-target").value,
      voice: voice,
      tts_engine: $("#translate-tts-engine").value || "sapi",
      tts_speed: Number($("#translate-tts-speed").value || 1),
    };
    const key = $("#translate-key").value.trim();
    if (key) payload.api_key = key;
    setBusy(true);
    try {
      const data = await api("/api/translate/settings", { body: payload });
      state.translate.settings = data.settings || {};
      fillTranslateForm();
      setStatus("#translate-settings-status", "تنظیمات ذخیره شد.", "ok");
      toast("تنظیمات ترجمه ذخیره شد.", "success");
      renderTranslateLanguages();
    } catch (error) {
      setStatus("#translate-settings-status", "ذخیره نشد: " + error.message, "bad");
    } finally {
      setBusy(false);
    }
  }

  async function clearTranslateKey() {
    if (!confirm("کلید API از Windows Credential Manager حذف شود؟")) return;
    const params = translateParams();
    setBusy(true);
    try {
      const data = await api("/api/translate/settings", {
        body: {
          provider: params.provider,
          base_url: params.base_url,
          model: params.model,
          source: $("#translate-source").value,
          target: $("#translate-target").value,
          voice: $("#translate-voice").value,
          clear_key: true,
        },
      });
      state.translate.settings = data.settings || {};
      fillTranslateForm();
      setStatus("#translate-settings-status", "کلید حذف شد.", "warn");
    } catch (error) {
      setStatus("#translate-settings-status", "حذف نشد: " + error.message, "bad");
    } finally {
      setBusy(false);
    }
  }

  async function testTranslate() {
    const params = translateParams();
    const payload = {
      provider: params.provider,
      base_url: params.base_url,
      model: params.model,
      api_key: $("#translate-key").value.trim(),
    };
    setBusy(true);
    setStatus("#translate-settings-status", "در حال تست اتصال…", "");
    try {
      const data = await api("/api/translate/test", { body: payload });
      setStatus(
        "#translate-settings-status",
        "اتصال برقرار است · " + faNumber(data.models) + " مدل روی سرور.",
        "ok"
      );
      toast("اتصال به provider برقرار است.", "success");
    } catch (error) {
      setStatus("#translate-settings-status", "تست ناموفق: " + error.message, "bad");
    } finally {
      setBusy(false);
    }
  }

  async function translateNow() {
    if (state.translate.busy) return;
    const text = $("#translate-input").value.trim();
    if (!text) {
      toast("متنی برای ترجمه نیست.", "warn");
      return;
    }
    if (text.length > 50000) {
      toast("متن بیش از ۵۰٬۰۰۰ نویسه است؛ کوتاه‌ترش کن.", "warn");
      return;
    }
    const params = translateParams();
    const source = $("#translate-source").value;
    const target = $("#translate-target").value;
    if (source === target) {
      $("#translate-output").value = text;
      $("#translate-meta").textContent = "همان زبان";
      return;
    }
    state.translate.busy = true;
    setBusy(true);
    setStatus("#translate-status", "در حال ترجمه…", "");
    const started = performance.now();
    try {
      const data = await api("/api/translate/run", {
        body: {
          text: text,
          source: source,
          target: target,
          provider: params.provider,
          base_url: params.base_url,
          model: params.model,
        },
      });
      $("#translate-output").value = data.translation || "";
      const seconds = Math.max(0, Math.round((performance.now() - started) / 100) / 10);
      $("#translate-meta").textContent =
        (data.provider || params.provider) +
        " · " +
        (data.model || params.model) +
        " · " +
        faNumber(data.chunks || 0) +
        " قطعه · " +
        faNumber(seconds) +
        " ثانیه";
      setStatus("#translate-status", "ترجمه آماده است.", "ok");
      state.translate.settings.source = source;
      state.translate.settings.target = target;
    } catch (error) {
      $("#translate-output").value = "";
      setStatus("#translate-status", "ترجمه نشد: " + error.message, "bad");
      toast("ترجمه ناموفق: " + error.message, "error", 9000);
    } finally {
      state.translate.busy = false;
      setBusy(false);
    }
  }

  async function speakTranslation() {
    const text = $("#translate-output").value.trim();
    const audio = $("#translate-audio");
    if (!text) {
      toast("اول ترجمه کن.", "warn");
      return;
    }
    if (!audio.paused) {
      audio.pause();
      setStatus("#translate-status", "پخش متوقف شد.", "");
      return;
    }
    setBusy(true);
    setStatus("#translate-status", "در حال ساخت صدا…", "");
    try {
      const data = await api("/api/translate/tts", {
        body: {
          text: text,
          engine: $("#translate-tts-engine").value || "sapi",
          voice: $("#translate-voice").value,
          speed: Number($("#translate-tts-speed").value || 1),
        },
      });
      audio.src = "/api/translate/audio?id=" + encodeURIComponent(data.id);
      await audio.play().catch(() => {});
      setStatus(
        "#translate-status",
        "پخش صدا · " + formatClock(data.duration || 0),
        "ok"
      );
    } catch (error) {
      setStatus("#translate-status", "صدا ساخته نشد: " + error.message, "bad");
      toast("TTS ناموفق: " + error.message, "error", 8000);
    } finally {
      setBusy(false);
    }
  }

  function swapTranslate() {
    const source = $("#translate-source");
    const target = $("#translate-target");
    if (source.value === "auto") {
      toast("برای جابه‌جایی، اول زبان مبدأ را انتخاب کن.", "warn");
      return;
    }
    const previousSource = source.value;
    source.value = target.value;
    target.value = previousSource;
    const input = $("#translate-input");
    const output = $("#translate-output");
    if (output.value.trim()) {
      const text = input.value;
      input.value = output.value;
      output.value = text;
      updateTranslateCount();
    }
  }

  function bindTranslate() {
    const toggle = $("#translate-settings-toggle");
    if (!toggle) return;
    toggle.addEventListener("click", () => {
      const panel = $("#translate-provider-panel");
      panel.hidden = !panel.hidden;
      if (!panel.hidden) loadTranslateVoices();
    });
    $("#translate-provider-select").addEventListener("change", () => {
      const providers = state.translate.providers || [];
      const preset = providers.find(
        (item) => item.code === $("#translate-provider-select").value
      );
      if (!preset) return;
      const base = $("#translate-base-url");
      const model = $("#translate-model");
      const knownBase = providers.map((item) => item.base_url).filter(Boolean);
      const knownModel = providers.map((item) => item.model).filter(Boolean);
      if (!base.value.trim() || knownBase.indexOf(base.value.trim()) >= 0) {
        base.value = preset.base_url || "";
      }
      if (!model.value.trim() || knownModel.indexOf(model.value.trim()) >= 0) {
        model.value = preset.model || "";
      }
      $("#translate-provider-hint").textContent = preset.hint || "";
    });

    $("#translate-save-settings").addEventListener("click", saveTranslateSettings);
    $("#translate-clear-key").addEventListener("click", clearTranslateKey);
    $("#translate-test").addEventListener("click", testTranslate);
    $("#translate-tts-install").addEventListener("click", installTtsModel);
    $("#translate-tts-engine").addEventListener("change", () => renderTtsVoices(""));
    $("#translate-button").addEventListener("click", translateNow);
    $("#translate-tts").addEventListener("click", speakTranslation);
    $("#translate-swap").addEventListener("click", swapTranslate);
    $("#translate-clear").addEventListener("click", () => {
      $("#translate-input").value = "";
      $("#translate-output").value = "";
      $("#translate-meta").textContent = "";
      updateTranslateCount();
      setStatus("#translate-status", "", "");
      $("#translate-input").focus();
    });
    $("#translate-copy").addEventListener("click", async () => {
      const text = $("#translate-output").value.trim();
      if (!text) {
        toast("ترجمه‌ای برای کپی نیست.", "warn");
        return;
      }
      try {
        await navigator.clipboard.writeText(text);
        toast("ترجمه کپی شد.", "success");
      } catch (error) {
        $("#translate-output").select();
        toast("کپی نشد؛ متن انتخاب شد، Ctrl+C بزن.", "warn", 6000);
      }
    });
    $("#translate-input").addEventListener("input", updateTranslateCount);
    $("#translate-input").addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
        event.preventDefault();
        translateNow();
      }
    });
    $("#translate-audio").addEventListener("ended", () => {
      setStatus("#translate-status", "پایان پخش.", "");
    });

    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape" || state.page !== "translate") return;
      const audio = $("#translate-audio");
      if (audio && !audio.paused) {
        audio.pause();
        setStatus("#translate-status", "پخش متوقف شد.", "");
      }
    });
  }

  // ── heartbeat ──────────────────────────────────────────────
  function startHeartbeat() {
    setInterval(async () => {
      try {
        await api("/api/ping");
        state.pingFailures = 0;
        state.warnedOffline = false;
        if (state.meta) updateCoreState(state.meta.core_running);
      } catch (error) {
        state.pingFailures += 1;
        updateCoreState(false);
        $("#core-state-text").textContent = "اتصال قطع شد";
        if (state.pingFailures >= 3 && !state.warnedOffline) {
          state.warnedOffline = true;
          toast("ارتباط با سرویس محلی قطع شد. پنجره را ببند و دوباره باز کن.", "error", 0);
        }
      }
    }, 5000);
  }

  // ── events ─────────────────────────────────────────────────
  function bindEvents() {
    document.addEventListener("click", (event) => {
      const pageButton = event.target.closest("[data-page]");
      if (pageButton) {
        showPage(pageButton.dataset.page);
        return;
      }
      const folderButton = event.target.closest("[data-open-folder]");
      if (folderButton) {
        openFolder(folderButton.dataset.openFolder);
        return;
      }
      const browseButton = event.target.closest("[data-browse]");
      if (browseButton) {
        browseField(browseButton.dataset.browse);
        return;
      }
      const ruleButton = event.target.closest("[data-rule]");
      if (ruleButton) {
        delete state.replacements[decodeURIComponent(ruleButton.dataset.rule)];
        renderRules();
        markDirty(true);
      }
    });

    $("#settings-form").addEventListener("submit", (event) => {
      event.preventDefault();
      saveSettings();
    });
    $("#settings-form").addEventListener("input", onFormChanged);
    $("#settings-form").addEventListener("change", onFormChanged);

    $("#hotkey-capture").addEventListener("click", () => {
      if (state.hotkeyCapture) stopHotkeyCapture();
      else startHotkeyCapture();
    });

    $("#devices-refresh").addEventListener("click", loadDevices);
    $("#device-probe").addEventListener("click", probeSource);
    $("#rule-add-btn").addEventListener("click", addRule);
    $("#rule-heard").addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        addRule();
      }
    });
    $("#rule-fixed").addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        addRule();
      }
    });

    $("#models-refresh").addEventListener("click", refreshModels);
    $("#history-refresh").addEventListener("click", loadHistory);
    $("#history-clear").addEventListener("click", clearHistory);
    $("#history-list").addEventListener("click", (event) => {
      const copy = event.target.closest("[data-history-copy]");
      if (copy) {
        copyHistoryEntry(copy.getAttribute("data-history-copy"));
        return;
      }
      const remove = event.target.closest("[data-history-delete]");
      if (remove) deleteHistoryEntry(remove.getAttribute("data-history-delete"));
    });
    $("#settings-close").addEventListener("click", closeShell);
    $("#open-config-folder").addEventListener("click", () => openFolder("config"));
    $("#studio-drop").addEventListener("click", () => {
      toast("استودیو در فاز بعدی فعال می‌شود؛ زیرساخت رونویسی از قبل در هسته هست.", "info", 6000);
    });

    document.addEventListener("keydown", (event) => {
      if (!state.hotkeyCapture) return;
      event.preventDefault();
      event.stopPropagation();
      if (event.key === "Escape") {
        stopHotkeyCapture();
        return;
      }
      const modifiers = [];
      if (event.ctrlKey) modifiers.push("ctrl");
      if (event.altKey) modifiers.push("alt");
      if (event.shiftKey) modifiers.push("shift");
      if (event.metaKey) modifiers.push("win");

      const key = normalizeKey(event.key);
      if (key === undefined) return; // modifier only: keep waiting
      if (key === null) {
        toast("این کلید پشتیبانی نمی‌شود؛ حرف، رقم، F1–F24 یا کلیدهای نام‌دار را بزن.", "warn", 6000);
        return;
      }
      const isFunctionKey = /^f([1-9]|1[0-9]|2[0-4])$/.test(key);
      if (!modifiers.length && !isFunctionKey) {
        toast("هات‌کی باید حداقل یک Modifier داشته باشد (Ctrl / Alt / Shift / Win)، مگر کلید F1–F24 باشد.", "warn", 7000);
        return;
      }
      const value = modifiers.concat([key]).join("+");
      $("#hotkey").value = value;
      renderHotkeyChips(value);
      stopHotkeyCapture();
      markDirty(true);
    });

    bindStudio();
    bindTranslate();

    window.addEventListener("pagehide", () => {
      try {
        // Include the page epoch so a reload's late beacon cannot stop the
        // server under the freshly loaded document.
        const match = document.cookie.match(/(?:^|;\s*)typi3t_page=([^;]+)/);
        const payload = match ? { page: match[1] } : {};
        navigator.sendBeacon(
          "/api/close",
          new Blob([JSON.stringify(payload)], { type: "application/json" })
        );
      } catch (error) {
        /* best effort */
      }
    });
  }

  function onFormChanged(event) {
    markDirty(true);
    const target = event.target;
    if (!target) return;
    if (target.name === "backend") {
      updateEngineHint();
      scheduleCheck();
    }
    if (target.name === "capture_source") updateSourceUi();
    if (target.name === "model_dir" || target.name === "tinyasr_dir") scheduleCheck();
    if (target.name === "hotkey") renderHotkeyChips(target.value);
  }

  // ── boot ───────────────────────────────────────────────────
  async function boot() {
    const url = new URL(location.href);
    if (url.searchParams.has("t")) {
      url.searchParams.delete("t");
      history.replaceState(null, "", url);
    }

    bindEvents();
    showPage(url.searchParams.get("page") || "home", false);
    window.addEventListener("focus", () => {
      if (state.page === "home") loadHistory();
    });

    try {
      const [config, devices] = await Promise.all([
        api("/api/config"),
        api("/api/devices").catch((error) => ({
          ok: false,
          error: error.message,
          devices: [],
        })),
      ]);
      state.devices = devices.devices || [];
      state.deviceDefault = devices.default == null ? null : devices.default;
      state.deviceError = devices.ok ? "" : devices.error || "دستگاه‌ها خوانده نشدند";
      applyConfig(config);
      refreshModels();
    } catch (error) {
      toast("اتصال به سرویس محلی برقرار نشد: " + error.message, "error", 0);
      return;
    }
    startHeartbeat();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();

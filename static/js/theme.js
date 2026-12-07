// Theme detection (auto-detect light/dark, default to DARK if none detected) + toggle persistence
(function () {
  const STORAGE_KEY = "pp_theme";

  function detectInitialTheme() {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === "light" || saved === "dark") return saved;
    } catch (_) {}

    if (typeof window.matchMedia === "function") {
      if (window.matchMedia("(prefers-color-scheme: light)").matches) {
        return "light";
      }
      if (window.matchMedia("(prefers-color-scheme: dark)").matches) {
        return "dark";
      }
    }
    // Explicit dark default if no preference detected
    return "dark";
  }

  function applyTheme(theme, persist) {
    document.documentElement.setAttribute("data-theme", theme);
    if (persist) {
      try {
        localStorage.setItem(STORAGE_KEY, theme);
      } catch (_) {}
    }
    updateToggleButtons(theme);
  }

  function updateToggleButtons(theme) {
    const buttons = document.querySelectorAll("[data-theme-toggle]");
    buttons.forEach((btn) => {
      const next = theme === "dark" ? "light" : "dark";
      btn.setAttribute("aria-label", `Switch to ${next} mode`);
      btn.setAttribute("title", `Switch to ${next} mode`);
      btn.innerHTML =
        theme === "dark"
          ? '<span aria-hidden="true">☀️</span><span class="theme-label">Light</span>'
          : '<span aria-hidden="true">🌙</span><span class="theme-label">Dark</span>';
    });
  }

  window.PPTheme = {
    get: () => document.documentElement.getAttribute("data-theme") || "dark",
    toggle: () => {
      const next = window.PPTheme.get() === "dark" ? "light" : "dark";
      applyTheme(next, true);
    },
    init: () => {
      applyTheme(detectInitialTheme(), false);
      document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
        btn.addEventListener("click", () => window.PPTheme.toggle());
      });
    },
  };

  // Apply immediately
  applyTheme(detectInitialTheme(), false);

  // Sync labels once DOM ready
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => window.PPTheme.init());
  } else {
    window.PPTheme.init();
  }

  // Listen for OS theme changes only when user hasn't manually overridden
  if (typeof window.matchMedia === "function") {
    const mq = window.matchMedia("(prefers-color-scheme: light)");
    const onChange = (e) => {
      try {
        if (localStorage.getItem(STORAGE_KEY)) return;
      } catch (_) {}
      applyTheme(e.matches ? "light" : "dark", false);
    };
    if (mq.addEventListener) mq.addEventListener("change", onChange);
  }
})();

// Small shared helpers
window.PP = {
  basePath: (window.__APP_CONFIG__ && window.__APP_CONFIG__.basePath) || "",
  url(path) {
    const bp = window.PP.basePath || "";
    if (!path.startsWith("/")) path = "/" + path;
    return bp + path;
  },
  esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  },
  toast(msg) {
    let el = document.getElementById("pp-toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "pp-toast";
      el.className = "toast";
      document.body.appendChild(el);
    }
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(el._timer);
    el._timer = setTimeout(() => el.classList.remove("show"), 2600);
  },
  getSlugFromPath() {
    const bp = window.PP.basePath || "";
    let p = window.location.pathname;
    if (bp && p.startsWith(bp)) p = p.slice(bp.length);
    const m = p.match(/^\/s\/([^/]+)/);
    return m ? decodeURIComponent(m[1]) : "";
  },
};

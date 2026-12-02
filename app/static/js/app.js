/* Theme persistence, sidebar toggle, Lucide icon init, and toast auto-dismissal */

(function () {
  const savedTheme = localStorage.getItem("pdm-theme") || "light";
  document.documentElement.setAttribute("data-theme", savedTheme);
})();

function toggleTheme() {
  const current = document.documentElement.getAttribute("data-theme") || "light";
  const next = current === "dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", next);
  localStorage.setItem("pdm-theme", next);
  updateThemeIcon();
}

function updateThemeIcon() {
  const btn = document.getElementById("themeToggleBtn");
  if (!btn) return;
  const isDark = document.documentElement.getAttribute("data-theme") === "dark";
  btn.setAttribute("aria-label", isDark ? "Switch to light theme" : "Switch to dark theme");
  btn.innerHTML = isDark ? '<i data-lucide="sun"></i>' : '<i data-lucide="moon"></i>';
  if (window.lucide) window.lucide.createIcons();
}

function toggleSidebar() {
  const sidebar = document.getElementById("appSidebar");
  const backdrop = document.getElementById("sidebarBackdrop");
  if (!sidebar) return;
  if (window.innerWidth <= 960) {
    sidebar.classList.toggle("mobile-open");
    if (backdrop) backdrop.classList.toggle("open");
  } else {
    sidebar.classList.toggle("collapsed");
    document.body.classList.toggle("sidebar-collapsed");
  }
}

function closeMobileSidebar() {
  const sidebar = document.getElementById("appSidebar");
  const backdrop = document.getElementById("sidebarBackdrop");
  if (sidebar) sidebar.classList.remove("mobile-open");
  if (backdrop) backdrop.classList.remove("open");
}

window.addEventListener("DOMContentLoaded", function () {
  if (window.lucide) window.lucide.createIcons();
  updateThemeIcon();

  // Auto-dismiss toasts after 5 seconds
  setTimeout(function () {
    document.querySelectorAll(".toast-stack .toast").forEach(function (el) {
      el.style.transition = "opacity 0.3s ease";
      el.style.opacity = "0";
      setTimeout(function () { el.remove(); }, 300);
    });
  }, 5000);
});

document.addEventListener("htmx:afterSwap", function () {
  if (window.lucide) window.lucide.createIcons();
});


// Keyboard shortcut '/' focuses global search; Escape clears results
document.addEventListener("keydown", function (e) {
  const input = document.getElementById("globalSearchInput");
  if (!input) return;
  const tag = (e.target && e.target.tagName) || "";
  if (e.key === "/" && tag !== "INPUT" && tag !== "TEXTAREA" && tag !== "SELECT") {
    e.preventDefault();
    input.focus();
  } else if (e.key === "Escape") {
    const box = document.getElementById("searchResults");
    if (box) box.innerHTML = "";
    input.blur();
  }
});

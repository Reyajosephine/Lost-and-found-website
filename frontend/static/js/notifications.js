/* Notifications badge, dropdown, and full Notification Center */
(function () {
  async function loadNotifications(renderFullPage = false) {
    const badge = document.getElementById("notif-badge");
    const dropList = document.getElementById("notif-dropdown-list");
    const pageList = document.getElementById("notifications-page-list");
    if (!badge && !dropList && !pageList) return;

    try {
      const res = await CF.api.get("/notifications?limit=40");
      const items = res.data || [];
      const unread = items.filter((n) => !n.is_read).length;

      if (badge) {
        if (unread > 0) {
          badge.textContent = unread > 99 ? "99+" : String(unread);
          badge.classList.remove("hidden");
        } else {
          badge.classList.add("hidden");
        }
      }

      if (dropList) {
        if (items.length === 0) {
          dropList.innerHTML = `<div class="p-6 text-center text-xs text-gray-500">No notifications yet.</div>`;
        } else {
          dropList.innerHTML = items
            .slice(0, 6)
            .map(
              (n) => `
              <button type="button" onclick="CFNotifications.markRead('${CF.escapeHtml(n.id)}')" class="w-full text-left p-3.5 hover:bg-[#F7FAF8] transition-colors ${n.is_read ? "opacity-70" : "bg-[#E8F5EC]/40"}">
                <div class="flex items-center justify-between gap-2">
                  <span class="text-xs font-bold text-[#172B22]">${CF.escapeHtml(n.title)}</span>
                  ${n.is_read ? "" : '<span class="w-2 h-2 rounded-full bg-[#126B45] shrink-0"></span>'}
                </div>
                <p class="text-xs text-gray-600 mt-1 line-clamp-2">${CF.escapeHtml(n.message)}</p>
                <span class="text-[10px] text-gray-400 mt-1 block">${CF.formatDateTime(n.created_at)}</span>
              </button>
            `
            )
            .join("");
        }
      }

      if (renderFullPage && pageList) {
        if (items.length === 0) {
          pageList.innerHTML = `
            <div class="cf-card p-10 text-center">
              <p class="text-sm font-semibold text-[#172B22]">You're all caught up</p>
              <p class="text-xs text-gray-500 mt-1">Recovery alerts, consent requests, and message updates appear here.</p>
            </div>
          `;
        } else {
          pageList.innerHTML = items
            .map(
              (n) => `
              <div class="cf-card p-4 flex items-start justify-between gap-4 ${n.is_read ? "opacity-75" : "border-l-4 border-l-[#126B45]"}">
                <div>
                  <div class="flex items-center gap-2">
                    <span class="text-sm font-bold text-[#172B22]">${CF.escapeHtml(n.title)}</span>
                    <span class="cf-badge bg-[#E8F5EC] text-[#126B45]">${CF.escapeHtml(n.notification_type.replace(/_/g, " "))}</span>
                  </div>
                  <p class="text-sm text-gray-600 mt-1">${CF.escapeHtml(n.message)}</p>
                  <span class="text-xs text-gray-400 mt-1.5 block">${CF.formatDateTime(n.created_at)}</span>
                </div>
                ${
                  n.is_read
                    ? '<span class="text-xs text-gray-400 font-medium">Read</span>'
                    : `<button type="button" onclick="CFNotifications.markRead('${CF.escapeHtml(n.id)}', true)" class="text-xs font-semibold text-[#126B45] hover:underline shrink-0">Mark read</button>`
                }
              </div>
            `
            )
            .join("");
        }
      }
    } catch (_err) {
      // Ignore if unauthenticated on auth pages
    }
  }

  function toggleDropdown() {
    const dd = document.getElementById("notif-dropdown");
    if (!dd) return;
    dd.classList.toggle("hidden");
  }

  async function markRead(id, reloadPage = false) {
    try {
      await CF.api.patch(`/notifications/${id}/read`);
      await loadNotifications(reloadPage || Boolean(document.getElementById("notifications-page-list")));
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  async function markAllRead() {
    try {
      await CF.api.post("/notifications/read-all");
      CF.showToast("All notifications marked as read.");
      await loadNotifications(Boolean(document.getElementById("notifications-page-list")));
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    if (document.getElementById("notif-bell-btn")) {
      loadNotifications(Boolean(document.getElementById("notifications-page-list")));
    }
    document.addEventListener("click", (e) => {
      const dd = document.getElementById("notif-dropdown");
      const btn = document.getElementById("notif-bell-btn");
      if (dd && btn && !dd.contains(e.target) && !btn.contains(e.target)) {
        dd.classList.add("hidden");
      }
    });
  });

  window.CFNotifications = {
    loadNotifications,
    toggleDropdown,
    markRead,
    markAllRead,
  };
})();

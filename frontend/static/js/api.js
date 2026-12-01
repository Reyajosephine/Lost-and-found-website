/* CampusFind Shared API Client, CSRF Handler, XSS Escaping & Toast UI */
(function () {
  function getCookie(name) {
    const value = `; ${document.cookie}`;
    const parts = value.split(`; ${name}=`);
    if (parts.length === 2) return parts.pop().split(";").shift();
    return "";
  }

  const api = axios.create({
    baseURL: "/api",
    withCredentials: true,
    timeout: 25000,
  });

  api.interceptors.request.use((config) => {
    const method = (config.method || "get").toUpperCase();
    if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
      const csrf = getCookie("cf_csrf_token");
      if (csrf) {
        config.headers["X-CSRF-Token"] = csrf;
      }
    }
    return config;
  });

  api.interceptors.response.use(
    (response) => response,
    (error) => {
      const status = error?.response?.status;
      const path = window.location.pathname;
      if (status === 401 && !path.includes("login") && !path.includes("register") && !path.includes("password")) {
        window.location.href = path.startsWith("/admin") ? "/admin/login" : "/login";
      }
      return Promise.reject(error);
    }
  );

  function escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(message, type = "success") {
    let container = document.getElementById("cf-toast-container");
    if (!container) {
      container = document.createElement("div");
      container.id = "cf-toast-container";
      container.className = "fixed top-4 right-4 z-50 flex flex-col gap-2 max-w-sm w-full px-4 sm:px-0";
      document.body.appendChild(container);
    }

    const styles = {
      success: "bg-white border-l-4 border-[#126B45] text-[#172B22] shadow-lg",
      error: "bg-white border-l-4 border-red-600 text-red-900 shadow-lg",
      info: "bg-white border-l-4 border-emerald-500 text-[#172B22] shadow-lg",
    };

    const toast = document.createElement("div");
    toast.className = `rounded-xl border border-[#D9E5DD] p-3.5 text-sm font-medium flex items-start justify-between gap-3 transition-all ${styles[type] || styles.info}`;

    const textSpan = document.createElement("span");
    textSpan.textContent = message;
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "text-gray-400 hover:text-gray-700 text-xs font-bold";
    closeBtn.textContent = "✕";
    closeBtn.onclick = () => toast.remove();

    toast.appendChild(textSpan);
    toast.appendChild(closeBtn);
    container.appendChild(toast);
    setTimeout(() => toast.remove(), 5000);
  }

  function extractError(error, fallback = "An unexpected error occurred.") {
    const detail = error?.response?.data?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail.length > 0) {
      return detail.map((d) => d.msg || d.detail || JSON.stringify(d)).join("; ");
    }
    return fallback;
  }

  function formatDate(isoString) {
    if (!isoString) return "";
    const d = new Date(isoString);
    if (Number.isNaN(d.getTime())) return isoString;
    return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
  }

  function formatDateTime(isoString) {
    if (!isoString) return "";
    const d = new Date(isoString);
    if (Number.isNaN(d.getTime())) return isoString;
    return d.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function statusBadge(status) {
    const map = {
      active: ["bg-[#E8F5EC] text-[#126B45]", "Active"],
      pending_review: ["bg-amber-50 text-amber-800 border border-amber-200", "Pending Review"],
      claimed: ["bg-sky-50 text-sky-800 border border-sky-200", "Claimed"],
      returned: ["bg-emerald-700 text-white", "Returned"],
      rejected: ["bg-red-50 text-red-700 border border-red-200", "Rejected"],
      archived: ["bg-gray-100 text-gray-700", "Archived"],
      duplicate: ["bg-gray-100 text-gray-600", "Duplicate"],
      awaiting_reporter: ["bg-amber-50 text-amber-800 border border-amber-200", "Awaiting Reporter"],
      chat_active: ["bg-[#E8F5EC] text-[#126B45] border border-[#B9D4C3]", "Chat Active"],
      admin_assistance_required: ["bg-purple-50 text-purple-800 border border-purple-200", "Admin Assistance"],
      under_verification: ["bg-sky-50 text-sky-800 border border-sky-200", "Under Verification"],
      approved: ["bg-emerald-600 text-white", "Approved"],
      cancelled: ["bg-gray-100 text-gray-600", "Cancelled"],
      escalated_to_admin: ["bg-purple-50 text-purple-800 border border-purple-200", "Escalated to Admin"],
      declined: ["bg-amber-50 text-amber-800 border border-amber-200", "Declined -> Admin"],
      closed: ["bg-gray-100 text-gray-700", "Closed"],
      suspended: ["bg-red-50 text-red-700 border border-red-200", "Suspended"],
      pending_verification: ["bg-amber-50 text-amber-800", "Unverified"],
      scheduled: ["bg-sky-50 text-sky-800", "Scheduled"],
      completed: ["bg-emerald-600 text-white", "Completed"],
    };
    const [cls, label] = map[status] || ["bg-gray-100 text-gray-700", escapeHtml(status)];
    return `<span class="cf-badge ${cls}">${escapeHtml(label)}</span>`;
  }

  function openConfirmModal({ title, message, confirmLabel = "Confirm", danger = false, onConfirm }) {
    const existing = document.getElementById("cf-confirm-modal");
    if (existing) existing.remove();

    const modal = document.createElement("div");
    modal.id = "cf-confirm-modal";
    modal.className = "fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-xs";
    modal.innerHTML = `
      <div class="bg-white rounded-2xl border border-[#D9E5DD] max-w-md w-full p-6 shadow-2xl">
        <h3 class="text-lg font-bold text-[#172B22]" id="cf-cm-title"></h3>
        <p class="text-sm text-gray-600 mt-2" id="cf-cm-msg"></p>
        <div class="mt-6 flex justify-end gap-3">
          <button type="button" id="cf-cm-cancel" class="px-4 py-2 text-sm font-semibold rounded-xl border border-[#D9E5DD] text-gray-700 hover:bg-gray-50">Cancel</button>
          <button type="button" id="cf-cm-ok" class="px-4 py-2 text-sm font-semibold rounded-xl text-white ${danger ? "bg-red-600 hover:bg-red-700" : "bg-[#126B45] hover:bg-[#1C8B5C]"}"></button>
        </div>
      </div>
    `;
    modal.querySelector("#cf-cm-title").textContent = title;
    modal.querySelector("#cf-cm-msg").textContent = message;
    modal.querySelector("#cf-cm-ok").textContent = confirmLabel;
    modal.querySelector("#cf-cm-cancel").onclick = () => modal.remove();
    modal.querySelector("#cf-cm-ok").onclick = async () => {
      modal.remove();
      await onConfirm();
    };
    document.body.appendChild(modal);
  }

  window.CF = {
    api,
    escapeHtml,
    showToast,
    extractError,
    formatDate,
    formatDateTime,
    statusBadge,
    openConfirmModal,
  };
})();

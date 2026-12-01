/* User Dashboard, My Activity, and Profile handlers */
(function () {
  function renderCompactItemCard(item) {
    const imgUrl = item.images && item.images.length > 0 ? item.images[0].url : "";
    const thumb = imgUrl
      ? `<img src="${CF.escapeHtml(imgUrl)}" alt="${CF.escapeHtml(item.item_name)}" class="w-16 h-16 rounded-xl object-cover border border-[#D9E5DD] shrink-0" />`
      : `<div class="w-16 h-16 rounded-xl bg-[#E8F5EC] text-[#126B45] flex items-center justify-center shrink-0 font-bold text-xs">${CF.escapeHtml(item.item_type.toUpperCase())}</div>`;

    return `
      <a href="/items/${CF.escapeHtml(item.id)}" class="flex items-center gap-3.5 p-3 rounded-xl border border-[#D9E5DD] bg-white hover:border-[#1C8B5C] hover:bg-[#F7FAF8] transition-colors">
        ${thumb}
        <div class="min-w-0 flex-1">
          <div class="flex items-center justify-between gap-2">
            <h4 class="text-sm font-bold text-[#172B22] truncate">${CF.escapeHtml(item.item_name)}</h4>
            ${CF.statusBadge(item.status)}
          </div>
          <p class="text-xs text-gray-500 mt-0.5 truncate">${CF.escapeHtml(item.category_name)} • ${CF.escapeHtml(item.public_location)}</p>
          <p class="text-[11px] text-gray-400 mt-0.5">${CF.formatDate(item.lost_or_found_date)}</p>
        </div>
      </a>
    `;
  }

  async function initDashboard() {
    const statsGrid = document.getElementById("dashboard-stats");
    if (!statsGrid) return;

    try {
      const res = await CF.api.get("/user/dashboard");
      const { stats, recent_found, recent_lost, my_recent_reports } = res.data;

      document.getElementById("stat-lost").textContent = stats.my_lost_reports;
      document.getElementById("stat-found").textContent = stats.my_found_reports;
      document.getElementById("stat-pending").textContent = stats.pending_recovery_requests;
      document.getElementById("stat-recovered").textContent = stats.successfully_recovered_items;

      const convHint = document.getElementById("stat-active-chats");
      if (convHint) convHint.textContent = `${stats.active_conversations} active recovery chat(s)`;

      const foundEl = document.getElementById("recent-found-list");
      foundEl.innerHTML =
        recent_found.length > 0
          ? recent_found.map(renderCompactItemCard).join("")
          : `<div class="p-6 text-center text-xs text-gray-500 border border-dashed border-[#D9E5DD] rounded-xl">No found items reported yet.</div>`;

      const lostEl = document.getElementById("recent-lost-list");
      lostEl.innerHTML =
        recent_lost.length > 0
          ? recent_lost.map(renderCompactItemCard).join("")
          : `<div class="p-6 text-center text-xs text-gray-500 border border-dashed border-[#D9E5DD] rounded-xl">No lost items reported yet.</div>`;

      const myEl = document.getElementById("my-reports-list");
      myEl.innerHTML =
        my_recent_reports.length > 0
          ? my_recent_reports.map(renderCompactItemCard).join("")
          : `<div class="p-6 text-center text-xs text-gray-500 border border-dashed border-[#D9E5DD] rounded-xl">You haven't submitted any reports yet.</div>`;
    } catch (err) {
      CF.showToast(CF.extractError(err, "Unable to load dashboard."), "error");
    }
  }

  async function initActivityPage(tab = "lost") {
    const container = document.getElementById("activity-list");
    if (!container) return;

    document.querySelectorAll(".activity-tab-btn").forEach((btn) => {
      const active = btn.dataset.tab === tab;
      btn.className = active
        ? "activity-tab-btn px-4 py-2 rounded-xl text-xs font-bold bg-[#126B45] text-white"
        : "activity-tab-btn px-4 py-2 rounded-xl text-xs font-semibold bg-white border border-[#D9E5DD] text-gray-600 hover:bg-[#E8F5EC]";
    });

    container.innerHTML = `<div class="cf-card p-8 text-center text-sm text-gray-500">Loading...</div>`;

    try {
      if (tab === "lost" || tab === "found") {
        const res = await CF.api.get(`/items?mine_only=true&item_type=${tab}&page_size=50`);
        const items = res.data.items || [];
        if (items.length === 0) {
          container.innerHTML = `<div class="cf-card p-10 text-center text-sm text-gray-500">No ${tab} reports found.</div>`;
          return;
        }
        container.innerHTML = items
          .map(
            (item) => `
            <div class="cf-card p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <div class="flex items-center gap-2 flex-wrap">
                  <a href="/items/${CF.escapeHtml(item.id)}" class="font-bold text-[#172B22] hover:text-[#126B45]">${CF.escapeHtml(item.item_name)}</a>
                  ${CF.statusBadge(item.status)}
                </div>
                <p class="text-xs text-gray-500 mt-1">${CF.escapeHtml(item.category_name)} • ${CF.escapeHtml(item.public_location)} • ${CF.formatDate(item.lost_or_found_date)}</p>
              </div>
              <div class="flex items-center gap-2">
                <a href="/items/${CF.escapeHtml(item.id)}" class="cf-btn-secondary px-3 py-1.5 text-xs">View Details</a>
                ${
                  ["pending_review", "active"].includes(item.status)
                    ? `<button type="button" onclick="CFUser.deleteMyReport('${CF.escapeHtml(item.id)}', '${tab}')" class="px-3 py-1.5 rounded-xl text-xs font-semibold border border-red-200 text-red-700 hover:bg-red-50">Delete</button>`
                    : ""
                }
              </div>
            </div>
          `
          )
          .join("");
      } else if (tab === "claims" || tab === "returned") {
        const res = await CF.api.get("/claims/my?scope=all");
        let claims = res.data || [];
        if (tab === "returned") {
          claims = claims.filter((c) => c.status === "returned");
        }
        if (claims.length === 0) {
          container.innerHTML = `<div class="cf-card p-10 text-center text-sm text-gray-500">No ${tab} records found.</div>`;
          return;
        }
        container.innerHTML = claims
          .map(
            (c) => `
            <div class="cf-card p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <div class="flex items-center gap-2 flex-wrap">
                  <span class="text-xs font-mono font-bold text-[#126B45]">${CF.escapeHtml(c.claim_reference)}</span>
                  <span class="font-bold text-[#172B22]">${CF.escapeHtml(c.item_name)}</span>
                  ${CF.statusBadge(c.status)}
                </div>
                <p class="text-xs text-gray-500 mt-1">${c.is_reporter ? "Received on your report" : "Submitted by you"} • ${CF.formatDateTime(c.created_at)}</p>
              </div>
              <div class="flex items-center gap-2">
                <a href="/claims" class="cf-btn-secondary px-3 py-1.5 text-xs">Manage in Claims</a>
                ${c.conversation_id && c.conversation_status === "active" ? `<a href="/messages?conversation=${CF.escapeHtml(c.conversation_id)}" class="cf-btn-primary px-3 py-1.5 text-xs">Open Chat</a>` : ""}
              </div>
            </div>
          `
          )
          .join("");
      }
    } catch (err) {
      container.innerHTML = `<div class="cf-card p-8 text-center text-sm text-red-600">${CF.escapeHtml(CF.extractError(err))}</div>`;
    }
  }

  function deleteMyReport(itemId, tab) {
    CF.openConfirmModal({
      title: "Delete Report",
      message: "Are you sure you want to permanently remove this report?",
      confirmLabel: "Delete Report",
      danger: true,
      onConfirm: async () => {
        try {
          await CF.api.delete(`/items/${itemId}`);
          CF.showToast("Report deleted.");
          initActivityPage(tab);
        } catch (err) {
          CF.showToast(CF.extractError(err), "error");
        }
      },
    });
  }

  async function initProfilePage() {
    const form = document.getElementById("profile-form");
    if (!form) return;

    try {
      const [meRes, actRes] = await Promise.all([
        CF.api.get("/auth/me"),
        CF.api.get("/auth/activity-summary"),
      ]);
      const u = meRes.data;
      form.full_name.value = u.full_name;
      form.department.value = u.department;
      form.year_of_study.value = u.year_of_study || "";
      document.getElementById("profile-email").textContent = u.email;
      document.getElementById("profile-role").textContent = `${u.user_type.toUpperCase()} (${u.role.replace("_", " ")})`;

      const act = actRes.data;
      document.getElementById("act-lost").textContent = act.lost_reports;
      document.getElementById("act-found").textContent = act.found_reports;
      document.getElementById("act-submitted").textContent = act.claims_submitted;
      document.getElementById("act-received").textContent = act.claims_received;
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }

    form.onsubmit = async (e) => {
      e.preventDefault();
      try {
        await CF.api.patch("/auth/profile", {
          full_name: form.full_name.value.trim(),
          department: form.department.value.trim(),
          year_of_study: form.year_of_study.value.trim(),
        });
        CF.showToast("Profile updated successfully.");
      } catch (err) {
        CF.showToast(CF.extractError(err), "error");
      }
    };

    const pwForm = document.getElementById("change-password-form");
    if (pwForm) {
      pwForm.onsubmit = async (e) => {
        e.preventDefault();
        try {
          const res = await CF.api.post("/auth/change-password", {
            current_password: pwForm.current_password.value,
            new_password: pwForm.new_password.value,
            confirm_password: pwForm.confirm_password.value,
          });
          pwForm.reset();
          CF.showToast(res.data.message);
        } catch (err) {
          CF.showToast(CF.extractError(err), "error");
        }
      };
    }
  }

  window.CFUser = {
    initDashboard,
    initActivityPage,
    deleteMyReport,
    initProfilePage,
  };
})();

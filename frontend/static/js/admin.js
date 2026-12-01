/* Admin Portal Controller: Dashboard, Moderation, Claims, Communications, Users, Returns, Analytics, Audit Logs, Settings */
(function () {
  let monthlyChartInst = null;
  let categoryChartInst = null;

  async function initDashboard(renderAnalyticsOnly = false) {
    try {
      const res = await CF.api.get("/admin/dashboard");
      const { stats, recent_reports, pending_claims, recovery_activity, charts } = res.data;

      if (!renderAnalyticsOnly) {
        const setTxt = (id, val) => {
          const el = document.getElementById(id);
          if (el) el.textContent = val;
        };
        setTxt("ad-total", stats.total_reports);
        setTxt("ad-lost", stats.lost_reports);
        setTxt("ad-found", stats.found_reports);
        setTxt("ad-pending-claims", stats.pending_claims);
        setTxt("ad-active-chats", stats.active_conversations);
        setTxt("ad-assisted", stats.admin_assisted_requests);
        setTxt("ad-returned", stats.returned_items);
        setTxt("ad-unclaimed", stats.unclaimed_items);

        const repTbl = document.getElementById("ad-recent-reports");
        if (repTbl) {
          repTbl.innerHTML = recent_reports.length
            ? recent_reports
                .map(
                  (r) => `
                <tr class="border-b border-[#D9E5DD] text-xs">
                  <td class="py-2.5 px-3 font-semibold text-[#172B22]">${CF.escapeHtml(r.item_name)}</td>
                  <td class="py-2.5 px-3 uppercase font-bold text-[#126B45]">${CF.escapeHtml(r.item_type)}</td>
                  <td class="py-2.5 px-3 text-gray-600">${CF.escapeHtml(r.reporter_name)}</td>
                  <td class="py-2.5 px-3">${CF.statusBadge(r.status)}</td>
                  <td class="py-2.5 px-3 text-gray-500">${CF.formatDate(r.created_at)}</td>
                </tr>`
                )
                .join("")
            : `<tr><td colspan="5" class="py-6 text-center text-xs text-gray-400">No reports yet.</td></tr>`;
        }

        const clmTbl = document.getElementById("ad-pending-claims-table");
        if (clmTbl) {
          clmTbl.innerHTML = pending_claims.length
            ? pending_claims
                .map(
                  (c) => `
                <tr class="border-b border-[#D9E5DD] text-xs">
                  <td class="py-2.5 px-3 font-mono font-bold text-[#126B45]">${CF.escapeHtml(c.claim_reference)}</td>
                  <td class="py-2.5 px-3 font-semibold">${CF.escapeHtml(c.item_name)}</td>
                  <td class="py-2.5 px-3 text-gray-600">${CF.escapeHtml(c.claimant_name)}</td>
                  <td class="py-2.5 px-3">${CF.statusBadge(c.status)}</td>
                </tr>`
                )
                .join("")
            : `<tr><td colspan="4" class="py-6 text-center text-xs text-gray-400">No pending claims.</td></tr>`;
        }

        const actEl = document.getElementById("ad-recovery-activity");
        if (actEl) {
          actEl.innerHTML = recovery_activity.length
            ? recovery_activity
                .map(
                  (a) => `
                <div class="flex items-center justify-between py-2 border-b border-[#D9E5DD] text-xs">
                  <div>
                    <span class="font-bold text-[#172B22]">${CF.escapeHtml(a.item_name)}</span>
                    <span class="text-gray-500 ml-2">${CF.escapeHtml(a.collection_location)}</span>
                  </div>
                  ${CF.statusBadge(a.verification_status)}
                </div>`
                )
                .join("")
            : `<p class="text-xs text-gray-400 py-4 text-center">No recovery handovers recorded yet.</p>`;
        }
      }

      // Render Frequent Locations
      const locEl = document.getElementById("ad-frequent-locations");
      if (locEl) {
        const locs = charts.frequent_locations || [];
        locEl.innerHTML = locs.length
          ? locs
              .map(
                (l) => `
              <div class="flex items-center justify-between py-2 border-b border-[#D9E5DD] text-xs">
                <span class="font-semibold text-[#172B22]">${CF.escapeHtml(l.location)}</span>
                <span class="cf-badge bg-[#E8F5EC] text-[#126B45]">${l.count}</span>
              </div>`
              )
              .join("")
          : `<p class="text-xs text-gray-400 py-4 text-center">No location data yet.</p>`;
      }

      // Render Chart.js graphs if canvas present
      const mCanvas = document.getElementById("chart-monthly");
      if (mCanvas && window.Chart) {
        if (monthlyChartInst) monthlyChartInst.destroy();
        monthlyChartInst = new Chart(mCanvas, {
          type: "bar",
          data: {
            labels: charts.monthly.labels,
            datasets: [
              { label: "Lost", data: charts.monthly.lost, backgroundColor: "#D97706", borderRadius: 6 },
              { label: "Found", data: charts.monthly.found, backgroundColor: "#126B45", borderRadius: 6 },
            ],
          },
          options: { responsive: true, plugins: { legend: { position: "bottom" } } },
        });
      }

      const cCanvas = document.getElementById("chart-categories");
      if (cCanvas && window.Chart) {
        if (categoryChartInst) categoryChartInst.destroy();
        categoryChartInst = new Chart(cCanvas, {
          type: "doughnut",
          data: {
            labels: charts.categories.labels,
            datasets: [
              {
                data: charts.categories.counts,
                backgroundColor: ["#126B45", "#1C8B5C", "#34D399", "#0B462D", "#6EE7B7", "#A7F3D0", "#059669", "#D1FAE5"],
              },
            ],
          },
          options: { responsive: true, plugins: { legend: { position: "bottom" } } },
        });
      }
    } catch (err) {
      CF.showToast(CF.extractError(err, "Failed to load admin dashboard."), "error");
    }
  }

  /* ---- Lost & Found Report Management ---- */
  function _renderReportRows(rows, emptyLabel) {
    if (!rows.length) {
      return `<tr><td colspan="6" class="py-8 text-center text-xs text-gray-400">${emptyLabel}</td></tr>`;
    }
    return rows
      .map(
        (r) => `
          <tr class="border-b border-[#D9E5DD] text-xs hover:bg-[#F7FAF8]">
            <td class="py-3 px-4">
              <div class="font-bold text-[#172B22]">${CF.escapeHtml(r.item_name)}</div>
              <div class="text-gray-500">${CF.escapeHtml(r.category_name)} • ${CF.escapeHtml(r.public_location)}</div>
            </td>
            <td class="py-3 px-4 uppercase font-bold ${r.item_type === "found" ? "text-[#126B45]" : "text-amber-700"}">${CF.escapeHtml(r.item_type)}</td>
            <td class="py-3 px-4">
              <div class="font-semibold">${CF.escapeHtml(r.reporter_name)}</div>
              <div class="text-gray-500">${CF.escapeHtml(r.reporter_email)}</div>
            </td>
            <td class="py-3 px-4">${CF.statusBadge(r.status)}</td>
            <td class="py-3 px-4 text-gray-500">${CF.formatDate(r.lost_or_found_date)}</td>
            <td class="py-3 px-4 text-right space-x-1.5 whitespace-nowrap">
              <button type="button" onclick="CFAdmin.inspectReport('${CF.escapeHtml(r.id)}')" class="cf-btn-secondary px-2.5 py-1 text-[11px]">Inspect</button>
              ${r.status !== "active" ? `<button type="button" onclick="CFAdmin.moderateReport('${CF.escapeHtml(r.id)}', 'approve')" class="cf-btn-primary px-2.5 py-1 text-[11px]">Approve</button>` : ""}
              ${r.status !== "rejected" ? `<button type="button" onclick="CFAdmin.moderateReport('${CF.escapeHtml(r.id)}', 'reject')" class="px-2.5 py-1 rounded-lg border border-amber-300 text-amber-800 text-[11px] font-semibold">Reject</button>` : ""}
              <button type="button" onclick="CFAdmin.deleteReport('${CF.escapeHtml(r.id)}')" class="px-2.5 py-1 rounded-lg border border-red-200 text-red-700 text-[11px] font-semibold">Remove</button>
            </td>
          </tr>
        `
      )
      .join("");
  }

  async function loadReports() {
    const lostTbody = document.getElementById("admin-lost-reports-tbody");
    const foundTbody = document.getElementById("admin-found-reports-tbody");
    if (!lostTbody || !foundTbody) return;
    const status = document.getElementById("rep-filter-status")?.value || "";
    const type = document.getElementById("rep-filter-type")?.value || "";
    const q = document.getElementById("rep-filter-q")?.value.trim() || "";

    const params = new URLSearchParams();
    if (status) params.set("status", status);
    if (type) params.set("item_type", type);
    if (q) params.set("q", q);

    try {
      const res = await CF.api.get(`/admin/reports?${params.toString()}`);
      const rows = res.data || [];
      const lostRows = rows.filter((r) => r.item_type === "lost");
      const foundRows = rows.filter((r) => r.item_type === "found");

      const lostCount = document.getElementById("lost-reports-count");
      const foundCount = document.getElementById("found-reports-count");
      if (lostCount) lostCount.textContent = String(lostRows.length);
      if (foundCount) foundCount.textContent = String(foundRows.length);

      document.getElementById("lost-reports-section")?.classList.toggle("hidden", type === "found");
      document.getElementById("found-reports-section")?.classList.toggle("hidden", type === "lost");

      lostTbody.innerHTML = _renderReportRows(lostRows, "No lost reports match filters.");
      foundTbody.innerHTML = _renderReportRows(foundRows, "No found reports match filters.");
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  async function inspectReport(itemId) {
    try {
      const res = await CF.api.get(`/admin/reports/${itemId}`);
      const r = res.data;
      const p = r.private_details || {};
      const box = document.getElementById("report-inspect-body");
      box.innerHTML = `
        <div class="space-y-3 text-xs">
          <div><span class="font-bold">Item:</span> ${CF.escapeHtml(r.item_name)} (${CF.escapeHtml(r.item_type.toUpperCase())})</div>
          <div><span class="font-bold">Reporter:</span> ${CF.escapeHtml(r.reporter_name)} (${CF.escapeHtml(r.reporter_email)})</div>
          <div><span class="font-bold">Description:</span> ${CF.escapeHtml(r.description)}</div>
          <div class="p-3 rounded-xl bg-amber-50 border border-amber-200 space-y-1">
            <div class="font-bold text-amber-900">Private Details (Audit-Logged Access)</div>
            <div>Phone: ${CF.escapeHtml(p.phone_number || "—")}</div>
            <div>Exact Location: ${CF.escapeHtml(p.exact_location || "—")}</div>
            <div>Storage Location: ${CF.escapeHtml(p.current_storage_location || "—")}</div>
            <div>Private Features: ${CF.escapeHtml(p.private_identifying_details || "—")}</div>
          </div>
          <div class="flex flex-wrap gap-2 pt-2">
            <button type="button" onclick="CFAdmin.moderateReport('${CF.escapeHtml(r.id)}', 'archive'); document.getElementById('report-inspect-modal').classList.add('hidden')" class="cf-btn-secondary px-3 py-1.5 text-xs">Archive</button>
            <button type="button" onclick="CFAdmin.moderateReport('${CF.escapeHtml(r.id)}', 'mark_duplicate'); document.getElementById('report-inspect-modal').classList.add('hidden')" class="cf-btn-secondary px-3 py-1.5 text-xs">Mark Duplicate</button>
          </div>
        </div>
      `;
      document.getElementById("report-inspect-modal").classList.remove("hidden");
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  async function moderateReport(itemId, action) {
    try {
      await CF.api.patch(`/admin/reports/${itemId}`, { action });
      CF.showToast(`Report action '${action}' completed.`);
      loadReports();
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  function deleteReport(itemId) {
    CF.openConfirmModal({
      title: "Remove Report Permanently",
      message: "This will permanently delete the report and associated private records. This action is audit-logged.",
      confirmLabel: "Delete Permanently",
      danger: true,
      onConfirm: async () => {
        try {
          await CF.api.delete(`/admin/reports/${itemId}`);
          CF.showToast("Report removed.");
          loadReports();
        } catch (err) {
          CF.showToast(CF.extractError(err), "error");
        }
      },
    });
  }

  /* ---- Claims Management ---- */
  let currentClaimTab = "";
  async function loadClaims(status = "") {
    currentClaimTab = status;
    const listEl = document.getElementById("admin-claims-list");
    if (!listEl) return;

    document.querySelectorAll(".ad-claim-tab").forEach((b) => {
      const active = b.dataset.status === status;
      b.className = active
        ? "ad-claim-tab px-3.5 py-2 rounded-xl text-xs font-bold bg-[#0B462D] text-white"
        : "ad-claim-tab px-3.5 py-2 rounded-xl text-xs font-semibold bg-white border border-[#D9E5DD] text-gray-600";
    });

    try {
      const url = status ? `/admin/claims?status=${encodeURIComponent(status)}` : "/admin/claims";
      const res = await CF.api.get(url);
      const claims = res.data || [];
      if (!claims.length) {
        listEl.innerHTML = `<div class="cf-card p-10 text-center text-xs text-gray-500">No recovery requests in this category.</div>`;
        return;
      }
      listEl.innerHTML = claims
        .map((c) => {
          const evLinks = (c.evidence || [])
            .map(
              (ev) =>
                `<a href="${CF.escapeHtml(ev.download_url)}" target="_blank" class="underline text-[#126B45] font-semibold">${CF.escapeHtml(ev.file_name)}</a>`
            )
            .join(", ");
          return `
            <div class="cf-card p-5 space-y-3">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div class="flex items-center gap-2 flex-wrap">
                  <span class="font-mono text-xs font-bold bg-[#E8F5EC] text-[#126B45] px-2.5 py-1 rounded-lg">${CF.escapeHtml(c.claim_reference)}</span>
                  <span class="text-base font-bold text-[#172B22]">${CF.escapeHtml(c.item_name)}</span>
                  ${c.assigned_admin_name ? `<span class="cf-badge bg-gray-100 text-gray-700">Assigned: ${CF.escapeHtml(c.assigned_admin_name)}</span>` : ""}
                </div>
                ${CF.statusBadge(c.status)}
              </div>

              <div class="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs bg-[#F7FAF8] p-3.5 rounded-xl border border-[#D9E5DD]">
                <div><span class="font-bold">Claimant:</span> ${CF.escapeHtml(c.claimant_name)} (${CF.escapeHtml(c.claimant_email)})</div>
                <div><span class="font-bold">Reporter:</span> ${CF.escapeHtml(c.reporter_name)} (${CF.escapeHtml(c.reporter_email)})</div>
                <div class="md:col-span-2"><span class="font-bold">Ownership Explanation:</span> ${CF.escapeHtml(c.ownership_explanation)}</div>
                ${c.identifying_features ? `<div class="md:col-span-2"><span class="font-bold">Identifying Features:</span> ${CF.escapeHtml(c.identifying_features)}</div>` : ""}
                ${evLinks ? `<div class="md:col-span-2"><span class="font-bold">Private Evidence (Audit-Logged):</span> ${evLinks}</div>` : ""}
              </div>

              <div class="flex flex-wrap gap-2">
                <button type="button" onclick="CFAdmin.approveClaim('${CF.escapeHtml(c.id)}')" class="cf-btn-primary px-3.5 py-1.5 text-xs">Approve Claim</button>
                <button type="button" onclick="CFAdmin.rejectClaim('${CF.escapeHtml(c.id)}')" class="px-3.5 py-1.5 rounded-xl border border-red-200 text-red-700 text-xs font-semibold hover:bg-red-50">Reject</button>
                <button type="button" onclick="CFAdmin.requestEvidence('${CF.escapeHtml(c.id)}')" class="cf-btn-secondary px-3.5 py-1.5 text-xs">Request More Evidence</button>
                ${
                  c.status === "approved"
                    ? `<a href="/admin/returns?claim_id=${CF.escapeHtml(c.id)}" class="px-3.5 py-1.5 rounded-xl bg-[#0B462D] text-white text-xs font-semibold">Schedule Handover</a>`
                    : ""
                }
              </div>
            </div>
          `;
        })
        .join("");
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  async function approveClaim(claimId) {
    try {
      await CF.api.post(`/admin/claims/${claimId}/approve`, { notes: "Approved by administrator" });
      CF.showToast("Claim approved.");
      loadClaims(currentClaimTab);
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  async function rejectClaim(claimId) {
    const reason = window.prompt("Enter rejection reason for the claimant:");
    if (!reason || reason.trim().length < 5) return;
    try {
      await CF.api.post(`/admin/claims/${claimId}/reject`, {
        reason: reason.trim(),
        allow_resubmit: false,
      });
      CF.showToast("Claim rejected.");
      loadClaims(currentClaimTab);
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  async function requestEvidence(claimId) {
    const msg = window.prompt("What additional ownership evidence is required?");
    if (!msg || msg.trim().length < 5) return;
    try {
      await CF.api.post(`/admin/claims/${claimId}/request-evidence`, { message: msg.trim() });
      CF.showToast("Evidence request sent to claimant.");
      loadClaims(currentClaimTab);
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  /* ---- Communication Management ---- */
  let selectedAdminConvId = null;
  async function loadCommunications() {
    const listEl = document.getElementById("admin-comm-list");
    if (!listEl) return;
    try {
      const res = await CF.api.get("/admin/communications");
      const { threads, abuse_reports } = res.data;

      listEl.innerHTML = threads.length
        ? threads
            .map(
              (t) => `
            <button type="button" onclick="CFAdmin.openAdminThread('${CF.escapeHtml(t.id)}')" class="w-full text-left p-3.5 border-b border-[#D9E5DD] hover:bg-[#E8F5EC]/60">
              <div class="flex items-center justify-between gap-2">
                <span class="font-mono text-xs font-bold text-[#126B45]">${CF.escapeHtml(t.claim_reference)}</span>
                ${CF.statusBadge(t.status)}
              </div>
              <div class="text-sm font-bold text-[#172B22] mt-1">${CF.escapeHtml(t.item_name)}</div>
              <div class="text-[11px] text-gray-500 mt-0.5">${CF.escapeHtml(t.reporter_name)} ↔ ${CF.escapeHtml(t.claimant_name)}</div>
              ${t.is_reported ? `<span class="cf-badge bg-red-100 text-red-700 mt-1">Reported</span>` : ""}
            </button>`
            )
            .join("")
        : `<div class="p-6 text-center text-xs text-gray-500">No escalated, declined, or reported conversations.</div>`;

      const repEl = document.getElementById("admin-abuse-reports");
      if (repEl) {
        repEl.innerHTML = abuse_reports.length
          ? abuse_reports
              .map(
                (r) => `
              <div class="p-3 rounded-xl border border-red-200 bg-red-50/50 text-xs">
                <div class="font-bold text-red-900">${CF.escapeHtml(r.reporter_name)} reported ${CF.escapeHtml(r.reported_name)}</div>
                <p class="text-gray-700 mt-1">${CF.escapeHtml(r.reason)}</p>
                <span class="text-[10px] text-gray-500">${CF.formatDateTime(r.created_at)}</span>
              </div>`
              )
              .join("")
          : `<p class="text-xs text-gray-400">No abuse reports.</p>`;
      }
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  async function openAdminThread(convId) {
    selectedAdminConvId = convId;
    const box = document.getElementById("admin-thread-messages");
    document.getElementById("admin-thread-form")?.classList.remove("hidden");
    try {
      const res = await CF.api.get(`/admin/communications/${convId}/messages`);
      const msgs = res.data || [];
      box.innerHTML = msgs.length
        ? msgs
            .map(
              (m) => `
            <div class="p-3 rounded-xl border border-[#D9E5DD] ${m.sender_role === "admin" ? "bg-[#E8F5EC]" : "bg-white"} text-xs">
              <div class="flex justify-between font-bold text-[#126B45]">
                <span>${CF.escapeHtml(m.sender_role.toUpperCase())}</span>
                <span class="text-gray-400 font-normal">${CF.formatDateTime(m.created_at)}</span>
              </div>
              <p class="text-sm text-[#172B22] mt-1">${CF.escapeHtml(m.content)}</p>
            </div>`
            )
            .join("")
        : `<p class="text-xs text-gray-400 text-center py-6">No messages in this thread yet.</p>`;
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  async function sendAdminThreadMessage(event) {
    event.preventDefault();
    if (!selectedAdminConvId) return;
    const input = document.getElementById("admin-thread-input");
    const content = input.value.trim();
    if (!content) return;
    try {
      await CF.api.post(`/admin/communications/${selectedAdminConvId}/messages`, { content });
      input.value = "";
      CF.showToast("Admin intervention message posted.");
      openAdminThread(selectedAdminConvId);
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  /* ---- User Management ---- */
  async function loadUsers() {
    const tbody = document.getElementById("admin-users-tbody");
    if (!tbody) return;
    const q = document.getElementById("user-search-q")?.value.trim() || "";
    try {
      const res = await CF.api.get(`/admin/users${q ? `?q=${encodeURIComponent(q)}` : ""}`);
      const users = res.data || [];
      tbody.innerHTML = users
        .map(
          (u) => `
          <tr class="border-b border-[#D9E5DD] text-xs">
            <td class="py-3 px-4 font-bold">${CF.escapeHtml(u.full_name)}</td>
            <td class="py-3 px-4 text-gray-600">${CF.escapeHtml(u.email)}</td>
            <td class="py-3 px-4">${CF.escapeHtml(u.department)}</td>
            <td class="py-3 px-4 uppercase font-bold text-[#126B45]">${CF.escapeHtml(u.role)}</td>
            <td class="py-3 px-4">${CF.statusBadge(u.account_status)}</td>
            <td class="py-3 px-4 text-right space-x-1.5 whitespace-nowrap">
              ${
                u.role !== "admin" && u.role !== "super_admin"
                  ? u.account_status === "suspended"
                    ? `<button type="button" onclick="CFAdmin.setUserStatus('${CF.escapeHtml(u.id)}', 'active')" class="cf-btn-primary px-2.5 py-1 text-[11px]">Reactivate</button>`
                    : `<button type="button" onclick="CFAdmin.setUserStatus('${CF.escapeHtml(u.id)}', 'suspended')" class="px-2.5 py-1 rounded-lg border border-red-200 text-red-700 text-[11px] font-semibold">Suspend</button>`
                  : ""
              }
              <button type="button" onclick="CFAdmin.promoteRole('${CF.escapeHtml(u.id)}', '${u.role === "admin" ? "student" : "admin"}')" class="cf-btn-secondary px-2.5 py-1 text-[11px]">${u.role === "admin" ? "Revoke Admin" : "Make Admin"}</button>
            </td>
          </tr>`
        )
        .join("");
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  function setUserStatus(userId, account_status) {
    CF.openConfirmModal({
      title: account_status === "suspended" ? "Suspend User Account" : "Reactivate User Account",
      message: `Change this user's status to '${account_status}'? This action is audit-logged.`,
      confirmLabel: "Confirm",
      danger: account_status === "suspended",
      onConfirm: async () => {
        try {
          await CF.api.patch(`/admin/users/${userId}/status`, { account_status });
          CF.showToast("User account status updated.");
          loadUsers();
        } catch (err) {
          CF.showToast(CF.extractError(err), "error");
        }
      },
    });
  }

  function promoteRole(userId, role) {
    CF.openConfirmModal({
      title: "Change User Role (Super-Admin Only)",
      message: `Assign role '${role}' to this user? Requires super-admin authorization.`,
      confirmLabel: "Update Role",
      onConfirm: async () => {
        try {
          await CF.api.patch(`/admin/users/${userId}/role`, { role });
          CF.showToast("Role updated.");
          loadUsers();
        } catch (err) {
          CF.showToast(CF.extractError(err), "error");
        }
      },
    });
  }

  /* ---- Return Management ---- */
  async function loadReturns() {
    const tbody = document.getElementById("admin-returns-tbody");
    if (!tbody) return;
    const params = new URLSearchParams(window.location.search);
    const claimField = document.getElementById("ret-claim-id");
    if (params.get("claim_id") && claimField) claimField.value = params.get("claim_id");

    try {
      const res = await CF.api.get("/admin/returns");
      const rows = res.data || [];
      tbody.innerHTML = rows.length
        ? rows
            .map(
              (r) => `
            <tr class="border-b border-[#D9E5DD] text-xs">
              <td class="py-3 px-4 font-mono font-bold text-[#126B45]">${CF.escapeHtml(r.claim_reference)}</td>
              <td class="py-3 px-4 font-bold">${CF.escapeHtml(r.item_name)}</td>
              <td class="py-3 px-4">
                <div class="font-semibold text-[#172B22]">${CF.escapeHtml(r.giver_name || r.reporter_name)} → ${CF.escapeHtml(r.requester_name || r.claimant_name)}</div>
                <div class="text-[11px] text-gray-500">${CF.escapeHtml(r.giver_email || "")} → ${CF.escapeHtml(r.requester_email || "")}</div>
              </td>
              <td class="py-3 px-4">
                <div class="font-semibold">${CF.escapeHtml(r.collection_location)}</div>
                <div class="text-[11px] text-gray-500">${CF.formatDateTime(r.returned_at || r.created_at)}</div>
              </td>
              <td class="py-3 px-4">
                ${
                  r.proof_image_url
                    ? `<a href="${CF.escapeHtml(r.proof_image_url)}" target="_blank" class="text-[#126B45] font-semibold underline">View Proof</a>`
                    : `<span class="text-gray-400">—</span>`
                }
              </td>
              <td class="py-3 px-4">${CF.statusBadge(r.verification_status)}</td>
              <td class="py-3 px-4 text-right">
                ${
                  r.verification_status !== "completed" && r.verification_status !== "verified"
                    ? `<button type="button" onclick="CFAdmin.verifyReturn('${CF.escapeHtml(r.id)}')" class="cf-btn-primary px-3 py-1 text-[11px]">Verify Code & Complete</button>`
                    : `<span class="text-gray-500">${CF.formatDateTime(r.returned_at)}</span>`
                }
              </td>
            </tr>`
            )
            .join("")
        : `<tr><td colspan="7" class="py-8 text-center text-xs text-gray-400">No returns scheduled yet.</td></tr>`;
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  async function scheduleReturn(event) {
    event.preventDefault();
    const form = event.target;
    try {
      const res = await CF.api.post("/admin/returns", {
        claim_id: form.claim_id.value.trim(),
        collection_location: form.collection_location.value.trim(),
      });
      const box = document.getElementById("generated-code-banner");
      if (box) {
        box.textContent = `Return scheduled! One-time claimant verification code: ${res.data.verification_code}`;
        box.classList.remove("hidden");
      }
      form.reset();
      CF.showToast("Handover scheduled & code sent to claimant.");
      loadReturns();
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  async function verifyReturn(returnId) {
    const code = window.prompt("Enter the claimant's 8-character one-time collection verification code:");
    if (!code) return;
    try {
      await CF.api.post(`/admin/returns/${returnId}/verify`, { verification_code: code.trim() });
      CF.showToast("Item return verified and marked completed!");
      loadReturns();
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  /* ---- Audit Logs & Settings ---- */
  async function loadAuditLogs() {
    const tbody = document.getElementById("admin-audit-tbody");
    if (!tbody) return;
    try {
      const res = await CF.api.get("/admin/audit-logs");
      const logs = res.data || [];
      tbody.innerHTML = logs.length
        ? logs
            .map(
              (l) => `
            <tr class="border-b border-[#D9E5DD] text-xs">
              <td class="py-2.5 px-4 text-gray-500 whitespace-nowrap">${CF.formatDateTime(l.created_at)}</td>
              <td class="py-2.5 px-4 font-semibold">${CF.escapeHtml(l.admin_name)}</td>
              <td class="py-2.5 px-4 font-mono font-bold text-[#126B45]">${CF.escapeHtml(l.action)}</td>
              <td class="py-2.5 px-4">${CF.escapeHtml(l.resource_type)} (${CF.escapeHtml(l.resource_id.slice(0, 8))})</td>
              <td class="py-2.5 px-4 text-gray-600 max-w-xs truncate">${CF.escapeHtml(JSON.stringify(l.details_json))}</td>
              <td class="py-2.5 px-4 text-gray-500">${CF.escapeHtml(l.ip_address)}</td>
            </tr>`
            )
            .join("")
        : `<tr><td colspan="6" class="py-8 text-center text-xs text-gray-400">No audit entries yet.</td></tr>`;
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  async function initSettings() {
    const form = document.getElementById("admin-settings-form");
    if (!form) return;
    try {
      const res = await CF.api.get("/admin/settings");
      form.claim_response_timeout_hours.value = res.data.claim_response_timeout_hours;
      form.allowed_email_domains.value = res.data.allowed_email_domains;
      form.require_admin_approval_for_items.checked = Boolean(res.data.require_admin_approval_for_items);
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }

    form.onsubmit = async (e) => {
      e.preventDefault();
      try {
        await CF.api.patch("/admin/settings", {
          claim_response_timeout_hours: Number(form.claim_response_timeout_hours.value),
          allowed_email_domains: form.allowed_email_domains.value.trim(),
          require_admin_approval_for_items: form.require_admin_approval_for_items.checked,
        });
        CF.showToast("System settings updated and audit-logged.");
      } catch (err) {
        CF.showToast(CF.extractError(err), "error");
      }
    };
  }

  window.CFAdmin = {
    initDashboard,
    loadReports,
    inspectReport,
    moderateReport,
    deleteReport,
    loadClaims,
    approveClaim,
    rejectClaim,
    requestEvidence,
    loadCommunications,
    openAdminThread,
    sendAdminThreadMessage,
    loadUsers,
    setUserStatus,
    promoteRole,
    loadReturns,
    scheduleReturn,
    verifyReturn,
    loadAuditLogs,
    initSettings,
  };
})();

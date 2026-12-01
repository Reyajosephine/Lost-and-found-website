/* Ownership Claims & Consent Decisions (Accept Chat / Decline to Admin / Escalate / Cancel) */
(function () {
  let currentScope = "all";

  async function loadClaims(scope = "all") {
    currentScope = scope;
    const lostContainer = document.getElementById("lost-claims-list");
    const foundContainer = document.getElementById("found-claims-list");
    if (!lostContainer || !foundContainer) return;

    document.querySelectorAll(".claims-tab-btn").forEach((btn) => {
      const active = btn.dataset.scope === scope;
      btn.className = active
        ? "claims-tab-btn px-4 py-2 rounded-xl text-xs font-bold bg-[#126B45] text-white"
        : "claims-tab-btn px-4 py-2 rounded-xl text-xs font-semibold bg-white border border-[#D9E5DD] text-gray-600 hover:bg-[#E8F5EC]";
    });

    lostContainer.innerHTML = `<div class="cf-card p-6 text-center text-xs text-gray-500">Loading...</div>`;
    foundContainer.innerHTML = `<div class="cf-card p-6 text-center text-xs text-gray-500">Loading...</div>`;

    try {
      const res = await CF.api.get(`/claims/my?scope=${scope}`);
      const claims = res.data || [];
      const lostClaims = claims.filter((c) => c.is_requester);
      const foundClaims = claims.filter((c) => c.is_giver);

      const lostCount = document.getElementById("lost-claims-count");
      const foundCount = document.getElementById("found-claims-count");
      if (lostCount) lostCount.textContent = String(lostClaims.length);
      if (foundCount) foundCount.textContent = String(foundClaims.length);

      const renderList = (list, emptyText) => {
        if (!list.length) {
          return `<div class="cf-card p-6 text-center text-xs text-gray-500">${emptyText}</div>`;
        }
        return list
          .map((c) => {
            const roleBadge = c.is_requester
              ? `<span class="cf-badge bg-amber-50 text-amber-800 border border-amber-200">Claim (Lost Item)</span>`
              : `<span class="cf-badge bg-[#E8F5EC] text-[#126B45]">Return (Found Item)</span>`;

          let actionsHtml = "";
          if (c.is_reporter && c.status === "awaiting_reporter") {
            actionsHtml = `
              <div class="mt-4 p-4 rounded-xl bg-[#E8F5EC] border border-[#126B45]/20">
                <p class="text-xs font-bold text-[#172B22]">Consent Required Before Chat Opens</p>
                <p class="text-xs text-gray-600 mt-1">Accept to open a private CampusFind chat (without sharing phone/email), or decline to forward directly to a college administrator. Auto-escalates after ${CF.formatDateTime(c.response_deadline_at)}.</p>
                <div class="mt-3 flex flex-wrap gap-2.5">
                  <button type="button" onclick="CFClaims.decide('${CF.escapeHtml(c.id)}', 'accept')" class="cf-btn-primary px-4 py-2 text-xs">ACCEPT AND START CHAT</button>
                  <button type="button" onclick="CFClaims.decide('${CF.escapeHtml(c.id)}', 'decline')" class="px-4 py-2 rounded-xl text-xs font-semibold bg-white border border-amber-300 text-amber-800 hover:bg-amber-50">DECLINE AND FORWARD TO ADMIN</button>
                </div>
              </div>
            `;
          } else if (c.conversation_id && ["chat_active", "admin_assistance_required", "under_verification"].includes(c.status) && c.reporter_consent === "accepted") {
            actionsHtml = `
              <div class="mt-4 flex flex-wrap gap-2">
                <a href="/messages?conversation=${CF.escapeHtml(c.conversation_id)}" class="cf-btn-primary px-4 py-2 text-xs">Open Private Chat</a>
                ${
                  c.status === "chat_active"
                    ? `<button type="button" onclick="CFClaims.escalate('${CF.escapeHtml(c.id)}')" class="cf-btn-secondary px-4 py-2 text-xs">Request Admin Assistance</button>`
                    : ""
                }
              </div>
            `;
          }

          if (c.is_claimant && ["pending", "awaiting_reporter", "chat_active"].includes(c.status)) {
            actionsHtml += `
              <div class="mt-2">
                <button type="button" onclick="CFClaims.cancel('${CF.escapeHtml(c.id)}')" class="text-xs font-semibold text-red-600 hover:underline">Cancel Request</button>
              </div>
            `;
          }

          if (["chat_active", "approved", "under_verification", "admin_assistance_required"].includes(c.status)) {
            if (c.is_requester && c.handover_status !== "verified") {
              actionsHtml += `
                <div class="mt-3 p-3 rounded-xl bg-amber-50 border border-amber-200 flex flex-wrap items-center justify-between gap-2">
                  <span class="text-xs font-semibold text-amber-900">Generate a Received OTP to share with the giver when you receive the item:</span>
                  <button type="button" onclick="CFClaims.generateOtp('${CF.escapeHtml(c.id)}')" class="cf-btn-primary px-4 py-2 text-xs">Generate Received OTP</button>
                </div>
              `;
            }
            if (c.is_giver && c.handover_status !== "verified") {
              actionsHtml += `
                <div class="mt-3 flex flex-wrap gap-2">
                  <button type="button" onclick="CFClaims.openHandoverModal('${CF.escapeHtml(c.id)}')" class="cf-btn-primary px-4 py-2 text-xs">Report Handover (Given)</button>
                </div>
              `;
            }
          }

          const evidenceLinks = (c.evidence || [])
            .map(
              (ev) =>
                `<a href="${CF.escapeHtml(ev.download_url)}" target="_blank" class="text-xs font-semibold text-[#126B45] underline">${CF.escapeHtml(ev.file_name)}</a>`
            )
            .join(", ");

          return `
            <div class="cf-card p-5">
              <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div class="flex items-center gap-2 flex-wrap">
                  <span class="font-mono text-xs font-bold text-[#126B45] bg-[#E8F5EC] px-2.5 py-1 rounded-lg">${CF.escapeHtml(c.claim_reference)}</span>
                  <a href="/items/${CF.escapeHtml(c.item_id)}" class="text-base font-bold text-[#172B22] hover:text-[#126B45]">${CF.escapeHtml(c.item_name)}</a>
                  ${roleBadge}
                </div>
                <div>${CF.statusBadge(c.status)}</div>
              </div>

              <div class="mt-3 text-xs text-gray-700 space-y-1.5">
                <p><span class="font-semibold">Ownership Explanation:</span> ${CF.escapeHtml(c.ownership_explanation)}</p>
                ${c.identifying_features ? `<p><span class="font-semibold">Identifying Features:</span> ${CF.escapeHtml(c.identifying_features)}</p>` : ""}
                ${c.lost_location ? `<p><span class="font-semibold">Lost Location:</span> ${CF.escapeHtml(c.lost_location)}</p>` : ""}
                ${evidenceLinks ? `<p><span class="font-semibold">Your Uploaded Evidence:</span> ${evidenceLinks}</p>` : ""}
                ${c.escalation_reason ? `<p class="text-purple-800"><span class="font-semibold">Escalation Note:</span> ${CF.escapeHtml(c.escalation_reason)}</p>` : ""}
                ${c.rejection_reason ? `<p class="text-red-700"><span class="font-semibold">Rejection Reason:</span> ${CF.escapeHtml(c.rejection_reason)}</p>` : ""}
              </div>

              ${actionsHtml}
            </div>
          `;
          })
          .join("");
      };

      lostContainer.innerHTML = renderList(lostClaims, "No claims for items you lost.");
      foundContainer.innerHTML = renderList(foundClaims, "No returns for items you found.");
    } catch (err) {
      container.innerHTML = `<div class="cf-card p-8 text-center text-sm text-red-600">${CF.escapeHtml(CF.extractError(err))}</div>`;
    }
  }

  async function decide(claimId, decision) {
    try {
      await CF.api.post(`/claims/${claimId}/decision`, { decision });
      CF.showToast(
        decision === "accept"
          ? "Consent accepted. Private recovery chat is now active!"
          : "Request declined and forwarded to a college administrator."
      );
      loadClaims(currentScope);
    } catch (err) {
      CF.showToast(CF.extractError(err), "error");
    }
  }

  function escalate(claimId) {
    CF.openConfirmModal({
      title: "Request Administrator Assistance",
      message: "Escalate this recovery claim to college administrators for assisted verification?",
      confirmLabel: "Escalate to Admin",
      onConfirm: async () => {
        try {
          await CF.api.post(`/claims/${claimId}/escalate`, {
            reason: "Participant requested administrator assistance for recovery verification.",
          });
          CF.showToast("Claim escalated to college administrators.");
          loadClaims(currentScope);
        } catch (err) {
          CF.showToast(CF.extractError(err), "error");
        }
      },
    });
  }

  function cancel(claimId) {
    CF.openConfirmModal({
      title: "Cancel Recovery Request",
      message: "Are you sure you want to cancel this recovery request?",
      confirmLabel: "Cancel Request",
      danger: true,
      onConfirm: async () => {
        try {
          await CF.api.post(`/claims/${claimId}/cancel`);
          CF.showToast("Recovery request cancelled.");
          loadClaims(currentScope);
        } catch (err) {
          CF.showToast(CF.extractError(err), "error");
        }
      },
    });
  }

  async function generateOtp(claimId) {
    try {
      const res = await CF.api.post(`/claims/${claimId}/generate-otp`);
      CF.showToast(`Your Handover OTP: ${res.data.collection_code}`);
      window.alert(`Your Handover OTP is: ${res.data.collection_code}\n\nShare this OTP with the giver only when you receive the item.`);
      loadClaims(currentScope);
    } catch (err) {
      CF.showToast(CF.extractError(err, "Unable to generate OTP."), "error");
    }
  }

  function openHandoverModal(claimId) {
    const idInput = document.getElementById("handover-claim-id");
    if (idInput) idInput.value = claimId;
    document.getElementById("handover-modal")?.classList.remove("hidden");
  }

  async function submitHandover(event) {
    event.preventDefault();
    const form = event.target;
    const claimId = form.claim_id.value;
    const fd = new FormData(form);
    try {
      await CF.api.post(`/claims/${claimId}/handover`, fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      document.getElementById("handover-modal")?.classList.add("hidden");
      form.reset();
      CF.showToast("Handover verified and marked as returned!");
      loadClaims(currentScope);
    } catch (err) {
      CF.showToast(CF.extractError(err, "Unable to report handover."), "error");
    }
  }

  window.CFClaims = {
    loadClaims,
    decide,
    escalate,
    cancel,
    generateOtp,
    openHandoverModal,
    submitHandover,
  };
})();

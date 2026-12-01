/* Consent-Based Private Recovery Chat UI with WebSocket + Polling Fallback */
(function () {
  let activeConv = null;
  let conversations = [];
  let ws = null;
  let pollTimer = null;

  async function loadConversations() {
    const listEl = document.getElementById("chat-conversation-list");
    if (!listEl) return;

    try {
      const res = await CF.api.get("/conversations");
      conversations = res.data || [];

      if (conversations.length === 0) {
        listEl.innerHTML = `
          <div class="p-6 text-center text-xs text-gray-500">
            No recovery conversations yet. Conversations open when an item reporter accepts a claim.
          </div>
        `;
        return;
      }

      listEl.innerHTML = conversations
        .map((c) => {
          const isSelected = activeConv && activeConv.id === c.id;
          return `
            <button type="button" onclick="CFChat.selectConversation('${CF.escapeHtml(c.id)}')" class="w-full text-left p-3.5 border-b border-[#D9E5DD] hover:bg-[#E8F5EC]/50 transition-colors ${isSelected ? "bg-[#E8F5EC]" : "bg-white"}">
              <div class="flex items-center justify-between gap-2">
                <span class="text-xs font-mono font-bold text-[#126B45]">${CF.escapeHtml(c.claim_reference)}</span>
                ${c.unread_count > 0 ? `<span class="px-1.5 py-0.5 rounded-full bg-[#126B45] text-white text-[10px] font-bold">${c.unread_count}</span>` : ""}
              </div>
              <div class="text-sm font-bold text-[#172B22] mt-1 truncate">${CF.escapeHtml(c.item_name)}</div>
              <div class="flex items-center justify-between gap-2 mt-1">
                <span class="text-[11px] text-gray-500">${CF.escapeHtml(c.other_party_role)} • ${CF.escapeHtml(c.other_party_department)}</span>
                ${CF.statusBadge(c.status)}
              </div>
            </button>
          `;
        })
        .join("");

      const urlParams = new URLSearchParams(window.location.search);
      const targetId = urlParams.get("conversation");
      if (!activeConv) {
        const match = conversations.find((c) => c.id === targetId) || conversations[0];
        if (match) selectConversation(match.id);
      }
    } catch (err) {
      CF.showToast(CF.extractError(err, "Unable to load conversations."), "error");
    }
  }

  async function selectConversation(convId) {
    activeConv = conversations.find((c) => c.id === convId) || null;
    if (!activeConv) return;

    // Re-render list highlight
    document.querySelectorAll("#chat-conversation-list button").forEach((b) => {
      b.classList.remove("bg-[#E8F5EC]");
    });

    document.getElementById("chat-empty-state").classList.add("hidden");
    document.getElementById("chat-active-pane").classList.remove("hidden");

    document.getElementById("chat-item-title").textContent = activeConv.item_name;
    document.getElementById("chat-claim-ref").textContent = `${activeConv.claim_reference} • ${activeConv.other_party_role} (${activeConv.other_party_department})`;
    document.getElementById("chat-status-badge").innerHTML = CF.statusBadge(activeConv.status);

    const canSend =
      activeConv.status === "active" ||
      (activeConv.status === "escalated_to_admin" && activeConv.reporter_consent === "accepted");

    const inputRow = document.getElementById("chat-input-area");
    const lockedBanner = document.getElementById("chat-locked-banner");
    if (canSend) {
      inputRow.classList.remove("hidden");
      lockedBanner.classList.add("hidden");
    } else {
      inputRow.classList.add("hidden");
      lockedBanner.classList.remove("hidden");
      lockedBanner.textContent =
        activeConv.status === "awaiting_reporter"
          ? "Awaiting reporter consent before chat can begin."
          : activeConv.status === "declined"
          ? "Reporter declined direct chat. This recovery case is being handled by college administrators."
          : "This conversation is closed.";
    }

    await loadMessages(convId);
    connectWebSocket(convId);
  }

  async function loadMessages(convId) {
    const msgBox = document.getElementById("chat-messages");
    if (!msgBox) return;
    try {
      const res = await CF.api.get(`/conversations/${convId}/messages`);
      const messages = res.data || [];

      if (messages.length === 0) {
        msgBox.innerHTML = `<div class="text-center text-xs text-gray-400 py-8">No messages yet. Start coordinating a safe campus handover.</div>`;
        return;
      }

      msgBox.innerHTML = messages
        .map((m) => {
          if (m.is_system_message) {
            return `
              <div class="flex justify-center my-2">
                <span class="px-3 py-1 rounded-full bg-[#E8F5EC] text-[#126B45] text-[11px] font-medium text-center max-w-md">${CF.escapeHtml(m.content)}</span>
              </div>
            `;
          }
          const align = m.is_mine ? "justify-end" : "justify-start";
          const bubbleCls = m.is_mine
            ? "bg-[#126B45] text-white rounded-2xl rounded-br-xs"
            : m.sender_role === "admin"
            ? "bg-[#0B462D] text-white border border-emerald-400 rounded-2xl rounded-bl-xs"
            : "bg-white border border-[#D9E5DD] text-[#172B22] rounded-2xl rounded-bl-xs";

          const roleLabel =
            m.sender_role === "admin"
              ? "CampusFind Admin"
              : m.is_mine
              ? "You"
              : CF.escapeHtml(m.sender_role.toUpperCase());

          const attachHtml = m.attachment_url
            ? `<img src="${CF.escapeHtml(m.attachment_url)}" alt="Attachment" class="mt-2 rounded-xl max-h-48 object-cover border border-black/10" />`
            : "";

          const reportBtn = !m.is_mine
            ? `<button type="button" onclick="CFChat.reportMessage('${CF.escapeHtml(m.id)}')" class="ml-2 text-[10px] underline opacity-75 hover:opacity-100">Report</button>`
            : "";

          return `
            <div class="flex ${align}">
              <div class="max-w-[78%] px-4 py-2.5 shadow-xs ${bubbleCls}">
                <div class="text-[10px] font-bold opacity-80 mb-0.5">${roleLabel}</div>
                <p class="text-sm whitespace-pre-wrap break-words">${CF.escapeHtml(m.content)}</p>
                ${attachHtml}
                <div class="text-[10px] opacity-70 mt-1 flex items-center justify-end gap-1.5">
                  <span>${CF.formatDateTime(m.created_at)}</span>
                  ${m.is_mine && m.read_at ? "<span>• Read</span>" : ""}
                  ${reportBtn}
                </div>
              </div>
            </div>
          `;
        })
        .join("");

      msgBox.scrollTop = msgBox.scrollHeight;
    } catch (err) {
      CF.showToast(CF.extractError(err, "Unable to load messages."), "error");
    }
  }

  function connectWebSocket(convId) {
    if (ws) {
      ws.close();
      ws = null;
    }
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }

    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    try {
      ws = new WebSocket(`${proto}://${window.location.host}/ws/conversations/${convId}`);
      ws.onmessage = () => {
        if (activeConv && activeConv.id === convId) {
          loadMessages(convId);
        }
      };
    } catch (_err) {
      // fallback polling handles updates
    }

    pollTimer = setInterval(() => {
      if (activeConv && activeConv.id === convId) {
        loadMessages(convId);
      }
    }, 8000);
  }

  async function sendMessage(event) {
    event.preventDefault();
    if (!activeConv) return;
    const input = document.getElementById("chat-message-input");
    const content = input.value.trim();
    if (!content) return;

    try {
      await CF.api.post(`/conversations/${activeConv.id}/messages`, { content });
      input.value = "";
      await loadMessages(activeConv.id);
    } catch (err) {
      CF.showToast(CF.extractError(err, "Unable to send message."), "error");
    }
  }

  async function uploadAttachment(inputEl) {
    if (!activeConv || !inputEl.files || inputEl.files.length === 0) return;
    const fd = new FormData();
    fd.append("file", inputEl.files[0]);
    try {
      await CF.api.post(`/conversations/${activeConv.id}/attachments`, fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      inputEl.value = "";
      CF.showToast("Image attachment sent.");
      await loadMessages(activeConv.id);
    } catch (err) {
      CF.showToast(CF.extractError(err, "Attachment rejected."), "error");
      inputEl.value = "";
    }
  }

  function requestAdminAssistance() {
    if (!activeConv) return;
    CF.openConfirmModal({
      title: "Request Admin Assistance",
      message: "Forward this conversation to a college administrator for assisted verification or handover?",
      confirmLabel: "Request Admin Help",
      onConfirm: async () => {
        try {
          await CF.api.post(`/claims/${activeConv.claim_id}/escalate`, {
            reason: "Participant requested admin assistance from recovery chat.",
          });
          CF.showToast("Administrator assistance requested.");
          await loadConversations();
          await selectConversation(activeConv.id);
        } catch (err) {
          CF.showToast(CF.extractError(err), "error");
        }
      },
    });
  }

  function closeActiveConversation() {
    if (!activeConv) return;
    CF.openConfirmModal({
      title: "Close Conversation",
      message: "Closing this conversation stops further direct messages. Continue?",
      confirmLabel: "Close Chat",
      danger: true,
      onConfirm: async () => {
        try {
          await CF.api.post(`/conversations/${activeConv.id}/close`);
          CF.showToast("Conversation closed.");
          await loadConversations();
          await selectConversation(activeConv.id);
        } catch (err) {
          CF.showToast(CF.extractError(err), "error");
        }
      },
    });
  }

  function reportMessage(messageId) {
    if (!activeConv) return;
    const reason = window.prompt("Describe why you are reporting this message to administrators:");
    if (!reason || reason.trim().length < 5) return;
    CF.api
      .post(`/conversations/${activeConv.id}/report`, {
        message_id: messageId,
        reason: reason.trim(),
      })
      .then(() => CF.showToast("Message reported to administrators."))
      .catch((err) => CF.showToast(CF.extractError(err), "error"));
  }

  window.CFChat = {
    loadConversations,
    selectConversation,
    sendMessage,
    uploadAttachment,
    requestAdminAssistance,
    closeActiveConversation,
    reportMessage,
  };
})();

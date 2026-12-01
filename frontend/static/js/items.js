/* Browse Items, Report Lost/Found Forms, and Item Details + Ownership Claim Submission */
(function () {
  let browseState = {
    item_type: "",
    page: 1,
  };

  async function populateCategories(selectEl, includeAll = false) {
    if (!selectEl) return;
    try {
      const res = await CF.api.get("/categories");
      const cats = res.data || [];
      selectEl.innerHTML = includeAll ? `<option value="">All Categories</option>` : `<option value="">Select Category</option>`;
      cats.forEach((c) => {
        const opt = document.createElement("option");
        opt.value = c.id;
        opt.textContent = c.name;
        selectEl.appendChild(opt);
      });
    } catch (err) {
      CF.showToast(CF.extractError(err, "Failed to load categories."), "error");
    }
  }

  async function loadBrowseItems(page = 1) {
    const grid = document.getElementById("browse-grid");
    if (!grid) return;
    browseState.page = page;

    const params = new URLSearchParams();
    params.set("page", String(page));
    params.set("page_size", "9");
    if (browseState.item_type) params.set("item_type", browseState.item_type);

    const q = document.getElementById("filter-q")?.value.trim();
    const cat = document.getElementById("filter-category")?.value;
    const loc = document.getElementById("filter-location")?.value.trim();
    const dept = document.getElementById("filter-department")?.value.trim();
    const dateFrom = document.getElementById("filter-date")?.value;
    const status = document.getElementById("filter-status")?.value;
    const sort = document.getElementById("filter-sort")?.value || "newest";

    if (q) params.set("q", q);
    if (cat) params.set("category_id", cat);
    if (loc) params.set("location", loc);
    if (dept) params.set("department", dept);
    if (dateFrom) params.set("date_from", dateFrom);
    if (status) params.set("status", status);
    params.set("sort", sort);

    grid.innerHTML = `<div class="col-span-full cf-card p-10 text-center text-sm text-gray-500">Loading campus reports...</div>`;

    try {
      const res = await CF.api.get(`/items?${params.toString()}`);
      const { items, total, total_pages } = res.data;

      document.getElementById("browse-count").textContent = `${total} item(s) found`;

      if (!items || items.length === 0) {
        grid.innerHTML = `
          <div class="col-span-full cf-card p-12 text-center">
            <p class="text-base font-bold text-[#172B22]">No matching items found</p>
            <p class="text-xs text-gray-500 mt-1">Try adjusting your filters or search query.</p>
          </div>
        `;
      } else {
        grid.innerHTML = items
          .map((item) => {
            const imgUrl = item.images && item.images.length > 0 ? item.images[0].url : "";
            const imgBlock = imgUrl
              ? `<img src="${CF.escapeHtml(imgUrl)}" alt="${CF.escapeHtml(item.item_name)}" class="w-full h-44 object-cover bg-[#E8F5EC]" />`
              : `<div class="w-full h-44 bg-[#E8F5EC] flex flex-col items-center justify-center text-[#126B45]">
                   <span class="text-xs font-bold uppercase tracking-wider">${CF.escapeHtml(item.item_type)}</span>
                   <span class="text-[11px] text-[#1C8B5C] mt-1">No photograph provided</span>
                 </div>`;
            return `
              <div class="cf-card cf-card-hover overflow-hidden flex flex-col">
                <div class="relative">
                  ${imgBlock}
                  <span class="absolute top-3 left-3 cf-badge ${item.item_type === "found" ? "bg-[#126B45] text-white" : "bg-amber-600 text-white"}">
                    ${CF.escapeHtml(item.item_type.toUpperCase())}
                  </span>
                  <div class="absolute top-3 right-3">${CF.statusBadge(item.status)}</div>
                </div>
                <div class="p-4 flex-1 flex flex-col justify-between">
                  <div>
                    <div class="text-[11px] font-semibold text-[#1C8B5C]">${CF.escapeHtml(item.category_name)}</div>
                    <h3 class="text-base font-bold text-[#172B22] mt-0.5 line-clamp-1">${CF.escapeHtml(item.item_name)}</h3>
                    <p class="text-xs text-gray-600 mt-1.5 line-clamp-2">${CF.escapeHtml(item.description)}</p>
                  </div>
                  <div class="mt-4 pt-3 border-t border-[#D9E5DD] flex items-center justify-between gap-2 text-xs text-gray-500">
                    <span class="truncate">${CF.escapeHtml(item.public_location)}</span>
                    <span class="shrink-0">${CF.formatDate(item.lost_or_found_date)}</span>
                  </div>
                  <a href="/items/${CF.escapeHtml(item.id)}" class="cf-btn-secondary mt-3 w-full py-2 text-center text-xs block">
                    View Details
                  </a>
                </div>
              </div>
            `;
          })
          .join("");
      }

      const pag = document.getElementById("browse-pagination");
      if (pag) {
        pag.innerHTML = `
          <button type="button" ${page <= 1 ? "disabled" : ""} onclick="CFItems.loadBrowseItems(${page - 1})" class="px-3.5 py-1.5 rounded-xl border border-[#D9E5DD] bg-white text-xs font-semibold disabled:opacity-40">Previous</button>
          <span class="text-xs font-semibold text-gray-600">Page ${page} of ${total_pages}</span>
          <button type="button" ${page >= total_pages ? "disabled" : ""} onclick="CFItems.loadBrowseItems(${page + 1})" class="px-3.5 py-1.5 rounded-xl border border-[#D9E5DD] bg-white text-xs font-semibold disabled:opacity-40">Next</button>
        `;
      }
    } catch (err) {
      grid.innerHTML = `<div class="col-span-full cf-card p-8 text-center text-sm text-red-600">${CF.escapeHtml(CF.extractError(err))}</div>`;
    }
  }

  function setBrowseTab(type) {
    browseState.item_type = type;
    document.querySelectorAll(".browse-tab-btn").forEach((btn) => {
      const active = btn.dataset.type === type;
      btn.className = active
        ? "browse-tab-btn px-4 py-2 rounded-xl text-xs font-bold bg-[#126B45] text-white"
        : "browse-tab-btn px-4 py-2 rounded-xl text-xs font-semibold bg-white border border-[#D9E5DD] text-gray-600 hover:bg-[#E8F5EC]";
    });
    loadBrowseItems(1);
  }

  async function initBrowsePage() {
    const catSelect = document.getElementById("filter-category");
    await populateCategories(catSelect, true);
    const params = new URLSearchParams(window.location.search);
    if (params.get("q") && document.getElementById("filter-q")) {
      document.getElementById("filter-q").value = params.get("q");
    }
    loadBrowseItems(1);
  }

  async function initReportForm(type) {
    const form = document.getElementById(type === "lost" ? "report-lost-form" : "report-found-form");
    if (!form) return;
    await populateCategories(form.category_id, false);

    form.onsubmit = async (e) => {
      e.preventDefault();
      const btn = form.querySelector("button[type='submit']");
      const fd = new FormData(form);
      try {
        if (btn) btn.disabled = true;
        const endpoint = type === "lost" ? "/items/lost" : "/items/found";
        const res = await CF.api.post(endpoint, fd, {
          headers: { "Content-Type": "multipart/form-data" },
        });
        CF.showToast("Report submitted successfully!");
        window.location.href = `/items/${res.data.id}`;
      } catch (err) {
        CF.showToast(CF.extractError(err, "Failed to submit item report."), "error");
      } finally {
        if (btn) btn.disabled = false;
      }
    };
  }

  async function initItemDetails(itemId) {
    const container = document.getElementById("item-details-container");
    if (!container) return;

    try {
      const res = await CF.api.get(`/items/${itemId}`);
      const item = res.data;

      const imgUrl = item.images && item.images.length > 0 ? item.images[0].url : "";
      const photoHtml = imgUrl
        ? `<img src="${CF.escapeHtml(imgUrl)}" alt="${CF.escapeHtml(item.item_name)}" class="w-full max-h-96 object-contain bg-[#F7FAF8] rounded-2xl border border-[#D9E5DD]" />`
        : `<div class="w-full h-72 rounded-2xl bg-[#E8F5EC] border border-[#D9E5DD] flex flex-col items-center justify-center text-[#126B45]">
             <span class="font-bold text-sm">No Photograph Uploaded</span>
             <span class="text-xs text-[#1C8B5C] mt-1">Privacy-safe item listing</span>
           </div>`;

      let actionArea = "";
      if (item.is_owner) {
        actionArea = `<div class="p-3.5 rounded-xl bg-[#E8F5EC] text-[#126B45] text-xs font-semibold">You reported this item. Manage incoming recovery requests in <a href="/claims" class="underline font-bold">Recovery Requests</a>.</div>`;
      } else if (item.has_active_claim_by_user) {
        actionArea = `<div class="p-3.5 rounded-xl bg-sky-50 border border-sky-200 text-sky-800 text-xs font-semibold">You already have an active recovery request for this item. Track it in <a href="/claims" class="underline font-bold">Recovery Requests</a>.</div>`;
      } else if (["active", "claimed"].includes(item.status)) {
        const btnLabel = item.item_type === "lost" ? "SHARE FOUND INFO" : "REQUEST RECOVERY";
        actionArea = `<button type="button" onclick="document.getElementById('claim-modal').classList.remove('hidden')" class="cf-btn-primary w-full py-3.5 text-sm shadow-sm">${btnLabel}</button>`;
        if (item.item_type === "lost") {
          const setText = (id, text) => {
            const el = document.getElementById(id);
            if (el) el.textContent = text;
          };
          setText("claim-modal-title", "Share Found Item Information");
          setText("claim-modal-subtitle", "Let the owner know where and when you found their item. Your contact details stay private.");
          setText("claim-explanation-label", "Where & How You Found It *");
          setText("claim-location-label", "Where You Found It");
          setText("claim-date-label", "Date Found");
          setText("claim-features-label", "Observed Details / Condition");
          setText("claim-notes-label", "Handover / Pickup Availability");
          setText("claim-proof-label", "Optional Photo of Found Item (JPG, PNG, WEBP, PDF up to 5MB)");
          setText("claim-submit-btn", "Share Found Info");
          const expEl = document.querySelector("#claim-submit-form textarea[name='ownership_explanation']");
          if (expEl) expEl.placeholder = "Describe where you found this item and its current condition...";
        }
      } else {
        actionArea = `<div class="p-3.5 rounded-xl bg-gray-100 text-gray-600 text-xs font-semibold">This item is currently ${CF.escapeHtml(item.status)} and not accepting new requests.</div>`;
      }

      const ownerPrivateBlock =
        item.is_owner && item.private_details
          ? `
          <div class="mt-6 p-4 rounded-xl bg-amber-50/70 border border-amber-200">
            <h3 class="text-xs font-bold uppercase tracking-wider text-amber-900">Your Private Details (Hidden from Public)</h3>
            <dl class="mt-2 grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs text-amber-950">
              <div><span class="font-semibold">Exact Location:</span> ${CF.escapeHtml(item.private_details.exact_location || "—")}</div>
              <div><span class="font-semibold">Current Storage:</span> ${CF.escapeHtml(item.private_details.current_storage_location || "—")}</div>
              <div><span class="font-semibold">Contact Phone:</span> ${CF.escapeHtml(item.private_details.phone_number || "—")}</div>
              <div><span class="font-semibold">Private Features:</span> ${CF.escapeHtml(item.private_details.private_identifying_details || "—")}</div>
            </dl>
          </div>`
          : "";

      container.innerHTML = `
        <div class="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div class="lg:col-span-6">
            ${photoHtml}
          </div>
          <div class="lg:col-span-6 cf-card p-6 flex flex-col justify-between">
            <div>
              <div class="flex items-center justify-between gap-2 flex-wrap">
                <span class="cf-badge ${item.item_type === "found" ? "bg-[#126B45] text-white" : "bg-amber-600 text-white"}">${CF.escapeHtml(item.item_type.toUpperCase())}</span>
                ${CF.statusBadge(item.status)}
              </div>
              <h2 class="text-2xl font-extrabold text-[#172B22] mt-3">${CF.escapeHtml(item.item_name)}</h2>
              <p class="text-xs font-semibold text-[#1C8B5C] mt-1">${CF.escapeHtml(item.category_name)} ${item.brand ? "• " + CF.escapeHtml(item.brand) : ""}</p>
              <p class="text-sm text-gray-700 mt-4 leading-relaxed whitespace-pre-line">${CF.escapeHtml(item.description)}</p>

              <dl class="mt-6 grid grid-cols-2 gap-4 p-4 rounded-xl bg-[#F7FAF8] border border-[#D9E5DD] text-xs">
                <div>
                  <dt class="text-gray-500">Approximate Location</dt>
                  <dd class="font-bold text-[#172B22] mt-0.5">${CF.escapeHtml(item.public_location)}</dd>
                </div>
                <div>
                  <dt class="text-gray-500">Date ${item.item_type === "found" ? "Found" : "Lost"}</dt>
                  <dd class="font-bold text-[#172B22] mt-0.5">${CF.formatDate(item.lost_or_found_date)}</dd>
                </div>
                <div>
                  <dt class="text-gray-500">Approximate Time</dt>
                  <dd class="font-bold text-[#172B22] mt-0.5">${CF.escapeHtml(item.approximate_time || "Not specified")}</dd>
                </div>
                <div>
                  <dt class="text-gray-500">Department Area</dt>
                  <dd class="font-bold text-[#172B22] mt-0.5">${CF.escapeHtml(item.department || "Campus-wide")}</dd>
                </div>
              </dl>

              ${ownerPrivateBlock}
            </div>

            <div class="mt-6 pt-4 border-t border-[#D9E5DD]">
              ${actionArea}
              <p class="text-[11px] text-gray-400 mt-2 text-center">Reporter personal details are protected by CampusFind privacy policy.</p>
            </div>
          </div>
        </div>
      `;

      const claimForm = document.getElementById("claim-submit-form");
      if (claimForm) {
        claimForm.item_id.value = item.id;
        claimForm.onsubmit = async (e) => {
          e.preventDefault();
          const btn = claimForm.querySelector("button[type='submit']");
          const fd = new FormData(claimForm);
          if (!fd.get("approximate_loss_date")) {
            fd.delete("approximate_loss_date");
          }
          try {
            if (btn) btn.disabled = true;
            const claimRes = await CF.api.post("/claims", fd, {
              headers: { "Content-Type": "multipart/form-data" },
            });
            document.getElementById("claim-modal").classList.add("hidden");
            const successMsg =
              item.item_type === "lost"
                ? `Found info ${claimRes.data.claim_reference} shared with the owner!`
                : `Recovery request ${claimRes.data.claim_reference} submitted!`;
            CF.showToast(successMsg);
            setTimeout(() => {
              window.location.href = "/claims";
            }, 900);
          } catch (err) {
            CF.showToast(CF.extractError(err, "Unable to submit recovery request."), "error");
          } finally {
            if (btn) btn.disabled = false;
          }
        };
      }
    } catch (err) {
      container.innerHTML = `<div class="cf-card p-10 text-center text-sm text-red-600">${CF.escapeHtml(CF.extractError(err, "Item not found."))}</div>`;
    }
  }

  window.CFItems = {
    initBrowsePage,
    loadBrowseItems,
    setBrowseTab,
    initReportForm,
    initItemDetails,
  };
})();

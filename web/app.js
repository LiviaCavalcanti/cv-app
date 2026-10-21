const $ = (selector, root = document) => root.querySelector(selector);
const statusNames = {
  discovered: "Discovered",
  preparing: "Preparing CV",
  saved: "CV ready",
  applied: "Applied",
  interviewing: "Interviewing",
  rejected: "Rejected",
  offer: "Offer",
  withdrawn: "Withdrawn",
};
const platformNames = {
  linkedin: "LinkedIn",
  welcome_to_the_jungle: "Welcome to the Jungle",
  indeed: "Indeed",
  other: "Other",
};
const state = { jobs: [], selectedJob: null, toastTimer: null };

function escapeHtml(value = "") {
  return String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

function formatDate(value, options = { month: "short", day: "numeric" }) {
  if (!value) return "Not set";
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? "Not set" : new Intl.DateTimeFormat(undefined, options).format(date);
}

function localDateTime(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return "";
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
  return date.toISOString().slice(0, 16);
}

function showToast(message, isError = false) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.toggle("toast-error", isError);
  toast.classList.add("toast-visible");
  window.clearTimeout(state.toastTimer);
  state.toastTimer = window.setTimeout(() => toast.classList.remove("toast-visible"), 3200);
}

async function api(path, options = {}) {
  let response;
  try {
    response = await fetch(path, {
      ...options,
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    });
  } catch {
    throw new Error("Application API is unreachable. Start the application services and open the dashboard at http://localhost:8001.");
  }
  const contentType = response.headers.get("content-type") || "";
  if (!contentType.includes("application/json")) {
    throw new Error("This page is being served without the application API. Start the application services and open http://localhost:8001.");
  }
  let body;
  try {
    body = await response.json();
  } catch {
    throw new Error("The application API returned an invalid response. Check that the application service is running.");
  }
  if (!response.ok) throw new Error(body.error || "Something went wrong");
  return body;
}

async function loadDashboard() {
  const data = await api("/api/dashboard");
  const active = ["preparing", "saved", "applied", "interviewing"].reduce((sum, key) => sum + (data.counts[key] || 0), 0);
  $("#metric-active").textContent = active;
  $("#metric-interviews").textContent = data.interviews;
  $("#metric-followups").textContent = data.due_followups;
  $("#metric-total").textContent = data.total;
}

async function loadSearches() {
  const { searches } = await api("/api/searches");
  const list = $("#search-list");
  if (!searches.length) {
    list.innerHTML = '<div class="search-empty">No saved targets yet. Add a title and location to create a focused search.</div>';
    return;
  }
  list.innerHTML = searches.map((search) => `
    <article class="search-target">
      <div class="target-platform"><span class="platform-mark platform-${escapeHtml(search.platform)}">${escapeHtml((platformNames[search.platform] || "?").slice(0, 1))}</span></div>
      <div class="target-copy"><strong>${escapeHtml(search.keywords)}</strong><span>${escapeHtml(search.location || "Any location")} <i>·</i> ${escapeHtml(platformNames[search.platform] || search.platform)}</span></div>
      <a class="target-open" href="${escapeHtml(search.search_url)}" target="_blank" rel="noreferrer" aria-label="Open search for ${escapeHtml(search.keywords)}" title="Open search">↗</a>
      <button class="target-delete" type="button" data-delete-search="${search.id}" aria-label="Remove search" title="Remove search">×</button>
    </article>`).join("");
}

function renderJobs(jobs) {
  state.jobs = jobs;
  const body = $("#jobs-body");
  $("#empty-state").hidden = jobs.length > 0;
  body.innerHTML = jobs.map((job) => {
    const due = job.next_follow_up_at && new Date(job.next_follow_up_at) <= new Date();
    const followUp = job.next_follow_up_at
      ? `<span class="follow-date ${due ? "is-due" : ""}">${due ? "Due · " : ""}${escapeHtml(formatDate(job.next_follow_up_at))}</span>`
      : '<span class="muted-dash">—</span>';
    const cvAction = job.adapted_cv_path
      ? `<a class="row-file" href="/files/cv/${encodeURIComponent(job.adapted_cv_path.split("/").pop())}" target="_blank" title="Open tailored CV" aria-label="Open tailored CV">↗</a>`
      : "";
    return `<tr>
      <td><button class="role-cell" data-open-job="${job.id}" type="button"><span class="company-monogram">${escapeHtml((job.company || job.title || "?").slice(0, 1).toUpperCase())}</span><span class="role-copy"><strong>${escapeHtml(job.title)}</strong><span>${escapeHtml(job.company || "Company not set")}</span></span></button></td>
      <td class="location-cell">${escapeHtml(job.location || "—")}</td>
      <td><span class="status-chip status-${escapeHtml(job.status)}"><i></i>${escapeHtml(statusNames[job.status] || job.status)}</span></td>
      <td><span class="interview-count"><span aria-hidden="true">◎</span>${job.interview_count}</span></td>
      <td>${followUp}</td>
      <td class="row-actions">${cvAction}<button class="row-open" data-open-job="${job.id}" type="button" aria-label="Open ${escapeHtml(job.title)} details">→</button></td>
    </tr>`;
  }).join("");
  $("#job-count").textContent = `${jobs.length} ${jobs.length === 1 ? "opportunity" : "opportunities"}`;
}

async function loadJobs() {
  const params = new URLSearchParams();
  if ($("#status-filter").value) params.set("status", $("#status-filter").value);
  if ($("#job-search").value.trim()) params.set("q", $("#job-search").value.trim());
  const { jobs } = await api(`/api/jobs?${params}`);
  renderJobs(jobs);
}

async function refresh() {
  try {
    await Promise.all([loadDashboard(), loadSearches(), loadJobs()]);
  } catch (error) {
    showToast(error.message, true);
  }
}

function openJob(job) {
  state.selectedJob = job;
  const detail = $("#detail-content");
  const cvLink = job.adapted_cv_path
    ? `<a class="button button-outline button-small" href="/files/cv/${encodeURIComponent(job.adapted_cv_path.split("/").pop())}" target="_blank" rel="noreferrer"><span aria-hidden="true">↗</span> Open tailored CV</a>`
    : "";
  const descriptionLink = job.description_file_path
    ? `<a class="text-link" href="/files/descriptions/${job.id}" target="_blank" rel="noreferrer">Open archived description ↗</a>`
    : "";
  const interviews = job.interviews.map((interview) => `
    <article class="interview-entry"><div class="interview-entry-top"><strong>${escapeHtml(interview.round_name)}</strong><time>${escapeHtml(formatDate(interview.scheduled_at || interview.created_at, { month: "short", day: "numeric", year: "numeric" }))}</time></div>
      ${interview.outcome ? `<span class="interview-outcome">${escapeHtml(interview.outcome)}</span>` : ""}
      ${interview.annotation ? `<p>${escapeHtml(interview.annotation)}</p>` : ""}</article>`).join("");

  detail.innerHTML = `
    <div class="detail-header"><div><div class="section-kicker">${escapeHtml(platformNames[job.source_platform] || "APPLICATION")} <span>· #${job.id}</span></div><h2>${escapeHtml(job.title)}</h2><p class="detail-company">${escapeHtml(job.company || "Company not set")} <i>·</i> ${escapeHtml(job.location || "Location not set")}</p></div>
      <button class="icon-button" data-close="detail-dialog" type="button" aria-label="Close details">×</button></div>
    <div class="detail-scroll">
      <div class="detail-links">${job.job_url ? `<a class="text-link" href="${escapeHtml(job.job_url)}" target="_blank" rel="noreferrer">View original listing ↗</a>` : ""}${descriptionLink}${cvLink}</div>
      ${job.processing_error ? `<div class="inline-error">CV generation failed: ${escapeHtml(job.processing_error)}</div>` : ""}
      <section class="detail-section"><div class="detail-section-title"><span>01</span><h3>Application status</h3></div>
        <div class="field-grid"><label class="field"><span>STAGE</span><select id="detail-status">${Object.entries(statusNames).map(([key, label]) => `<option value="${key}" ${job.status === key ? "selected" : ""}>${label}</option>`).join("")}</select></label>
          <label class="field"><span>NEXT FOLLOW-UP</span><input id="detail-followup" type="datetime-local" value="${escapeHtml(localDateTime(job.next_follow_up_at))}"></label></div>
        <label class="field"><span>PRIVATE NOTES</span><textarea id="detail-notes" rows="3" placeholder="Recruiter, context, next step">${escapeHtml(job.notes || "")}</textarea></label>
        <button id="save-job-details" class="button button-dark button-small" type="button">Save tracking details <span aria-hidden="true">↗</span></button>
      </section>
      <section class="detail-section"><div class="detail-section-title"><span>02</span><h3>Tailor the CV</h3></div>
        <p class="section-description">Add role-specific emphasis. The pipeline keeps all claims grounded in your existing experience.</p>
        <label class="field"><span>CHANGES FOR THIS APPLICATION</span><textarea id="adaptation-notes" rows="4" maxlength="3000" placeholder="e.g. Emphasize platform strategy, stakeholder alignment, and product analytics">${escapeHtml(job.adaptation_notes || "")}</textarea></label>
        <button id="regenerate-cv" class="button button-primary button-small" type="button">${job.adapted_cv_path ? "Regenerate tailored CV" : "Generate tailored CV"}<span aria-hidden="true">↗</span></button>
      </section>
      <section class="detail-section"><div class="detail-section-title"><span>03</span><h3>Interview log <span class="section-count">${job.interview_count}</span></h3></div>
        ${interviews ? `<div class="interview-list">${interviews}</div>` : '<p class="section-description">No interview rounds recorded for this role.</p>'}
        <form id="interview-form" class="interview-form">
          <label class="field"><span>ROUND</span><input name="round_name" required maxlength="120" placeholder="Recruiter screen, Hiring manager…"></label>
          <div class="field-grid"><label class="field"><span>DATE</span><input name="scheduled_at" type="datetime-local"></label><label class="field"><span>OUTCOME</span><select name="outcome"><option value="">Not decided</option><option>Pending</option><option>Passed</option><option>Rejected</option></select></label></div>
          <label class="field"><span>ANNOTATIONS</span><textarea name="annotation" rows="3" placeholder="Topics, feedback, questions, next steps"></textarea></label>
          <button class="button button-outline button-small" type="submit">Save interview notes <span aria-hidden="true">＋</span></button>
        </form>
      </section>
      <section class="detail-section description-section"><div class="detail-section-title"><span>04</span><h3>Job description</h3></div><p class="job-description-text">${escapeHtml(job.description || "No description stored.")}</p></section>
    </div>`;
  $("#detail-dialog").showModal();
}

async function openJobById(id) {
  try {
    const { job } = await api(`/api/jobs/${id}`);
    openJob(job);
  } catch (error) {
    showToast(error.message, true);
  }
}

function setBusy(button, busy, text = "Working…") {
  if (busy) {
    button.dataset.label = button.innerHTML;
    button.disabled = true;
    button.innerHTML = `<span class="button-spinner"></span>${text}`;
  } else {
    button.disabled = false;
    button.innerHTML = button.dataset.label || button.innerHTML;
    delete button.dataset.label;
  }
}

$("#today-label").textContent = new Intl.DateTimeFormat(undefined, { weekday: "short", month: "short", day: "numeric" }).format(new Date());

$("#search-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  try {
    await api("/api/searches", { method: "POST", body: JSON.stringify(Object.fromEntries(form)) });
    event.currentTarget.reset();
    await loadSearches();
    showToast("Search target saved");
  } catch (error) {
    showToast(error.message, true);
  }
});

$("#search-list").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-delete-search]");
  if (!button) return;
  try {
    await api(`/api/searches/${button.dataset.deleteSearch}`, { method: "DELETE" });
    await loadSearches();
    showToast("Search target removed");
  } catch (error) {
    showToast(error.message, true);
  }
});

$("#jobs-body").addEventListener("click", (event) => {
  const button = event.target.closest("[data-open-job]");
  if (button) openJobById(button.dataset.openJob);
});

$("#status-filter").addEventListener("change", () => loadJobs().catch((error) => showToast(error.message, true)));
let searchTimer;
$("#job-search").addEventListener("input", () => {
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(() => loadJobs().catch((error) => showToast(error.message, true)), 220);
});

$("#add-job-open").addEventListener("click", () => $("#job-dialog").showModal());
$("#empty-add-job").addEventListener("click", () => $("#job-dialog").showModal());
document.addEventListener("click", (event) => {
  const closeButton = event.target.closest("[data-close]");
  if (closeButton) $(`#${closeButton.dataset.close}`).close();
  if (event.target.matches("dialog")) event.target.close();
});

$("#job-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = $("button[type=submit]", event.currentTarget);
  setBusy(button, true, "Saving and tailoring…");
  try {
    const response = await api("/jobs/process", { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(event.currentTarget))) });
    event.currentTarget.closest("dialog").close();
    event.currentTarget.reset();
    await refresh();
    showToast("Job archived and tailored CV saved");
    if (response.application_id) await openJobById(response.application_id);
  } catch (error) {
    showToast(error.message, true);
  } finally {
    setBusy(button, false);
  }
});

$("#detail-content").addEventListener("click", async (event) => {
  if (event.target.closest("#save-job-details")) {
    const button = event.target.closest("#save-job-details");
    setBusy(button, true, "Saving…");
    try {
      await api(`/api/jobs/${state.selectedJob.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          status: $("#detail-status").value,
          next_follow_up_at: $("#detail-followup").value ? new Date($("#detail-followup").value).toISOString() : null,
          notes: $("#detail-notes").value,
        }),
      });
      await refresh();
      showToast("Application details saved");
      await openJobById(state.selectedJob.id);
    } catch (error) {
      showToast(error.message, true);
    } finally {
      setBusy(button, false);
    }
  }
  if (event.target.closest("#regenerate-cv")) {
    const button = event.target.closest("#regenerate-cv");
    setBusy(button, true, "Adapting CV…");
    try {
      const response = await api(`/api/jobs/${state.selectedJob.id}/adapt`, {
        method: "POST",
        body: JSON.stringify({ adaptation_notes: $("#adaptation-notes").value }),
      });
      await refresh();
      showToast("Tailored CV updated");
      await openJobById(response.application_id);
    } catch (error) {
      showToast(error.message, true);
    } finally {
      setBusy(button, false);
    }
  }
});

$("#detail-content").addEventListener("submit", async (event) => {
  if (event.target.id !== "interview-form") return;
  event.preventDefault();
  const button = $("button[type=submit]", event.target);
  setBusy(button, true, "Saving notes…");
  const values = Object.fromEntries(new FormData(event.target));
  if (values.scheduled_at) values.scheduled_at = new Date(values.scheduled_at).toISOString();
  else delete values.scheduled_at;
  try {
    await api(`/api/jobs/${state.selectedJob.id}/interviews`, { method: "POST", body: JSON.stringify(values) });
    await refresh();
    showToast("Interview notes saved");
    await openJobById(state.selectedJob.id);
  } catch (error) {
    showToast(error.message, true);
  } finally {
    setBusy(button, false);
  }
});

$("#copy-bookmarklet").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  try {
    const response = await fetch("/capture-linkedin-job.js");
    if (!response.ok) throw new Error("Bookmarklet file is unavailable");
    const code = (await response.text()).trim();
    await navigator.clipboard.writeText(code);
    showToast("Bookmarklet copied. Add it as a browser bookmark URL.");
  } catch (error) {
    showToast(error.message, true);
  }
});

refresh();
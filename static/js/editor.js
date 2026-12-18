/* InkPulse Frontend Logic — Personal Workspace Token, Instant Inline Project CRUD, Weekly Schedule Alarms, Spellcheck v2 */

let WORKSPACE_TOKEN = document.body.dataset.workspaceToken || "";
const CURRENT_USERNAME = document.body.dataset.username || "";
const DAY_LABELS = ["월", "화", "수", "목", "금", "토", "일"];

const state = {
  projects: [],
  presets: [],
  schedules: { weekly: [], once: [] },
  activeProjectId: null,
  activeEpisodeId: null,
  activePresetId: null,
  collapsedProjects: new Set(),
  editingProjectId: null,
  issues: [],
  isDirty: false,
  autoSaveTimer: null,
  firedAlarms: new Set(),
};

const els = {
  projectList: document.getElementById("projectList"),
  newProjectBtn: document.getElementById("newProjectBtn"),
  emptyState: document.getElementById("emptyState"),
  editorContainer: document.getElementById("editorContainer"),
  episodeTitleInput: document.getElementById("episodeTitleInput"),
  episodeContent: document.getElementById("episodeContent"),
  weekdayChips: document.getElementById("weekdayChips"),
  scheduleTimeInput: document.getElementById("scheduleTimeInput"),
  clearScheduleBtn: document.getElementById("clearScheduleBtn"),
  saveNowBtn: document.getElementById("saveNowBtn"),
  saveStatus: document.getElementById("saveStatus"),
  statWithSpaces: document.getElementById("statWithSpaces"),
  statWithoutSpaces: document.getElementById("statWithoutSpaces"),
  statLines: document.getElementById("statLines"),
  platformSelect: document.getElementById("platformSelect"),
  lengthProgressBar: document.getElementById("lengthProgressBar"),
  lengthStatusText: document.getElementById("lengthStatusText"),
  platformBadge: document.getElementById("platformBadge"),
  openPresetModalBtn: document.getElementById("openPresetModalBtn"),
  closePresetModalBtn: document.getElementById("closePresetModalBtn"),
  presetModal: document.getElementById("presetModal"),
  presetListContainer: document.getElementById("presetListContainer"),
  addPresetForm: document.getElementById("addPresetForm"),
  newPresetName: document.getElementById("newPresetName"),
  newPresetMin: document.getElementById("newPresetMin"),
  newPresetRec: document.getElementById("newPresetRec"),
  runSpellcheckBtn: document.getElementById("runSpellcheckBtn"),
  applyAllFixesBtn: document.getElementById("applyAllFixesBtn"),
  spellProviderBadge: document.getElementById("spellProviderBadge"),
  spellSummary: document.getElementById("spellSummary"),
  spellIssueList: document.getElementById("spellIssueList"),
  countdownText: document.getElementById("countdownText"),
  notifyPermBtn: document.getElementById("notifyPermBtn"),
  openFeedbackModalBtn: document.getElementById("openFeedbackModalBtn"),
  closeFeedbackModalBtn: document.getElementById("closeFeedbackModalBtn"),
  feedbackModal: document.getElementById("feedbackModal"),
  feedbackForm: document.getElementById("feedbackForm"),
  feedbackAuthor: document.getElementById("feedbackAuthor"),
  feedbackCategory: document.getElementById("feedbackCategory"),
  feedbackContent: document.getElementById("feedbackContent"),
  feedbackCountBadge: document.getElementById("feedbackCountBadge"),
  feedbackListContainer: document.getElementById("feedbackListContainer"),
  themeToggleBtn: document.getElementById("themeToggleBtn"),
  logoutBtn: document.getElementById("logoutBtn"),
  toastContainer: document.getElementById("toastContainer"),
  sidebarPane: document.getElementById("sidebarPane"),
  inspectorPane: document.getElementById("inspectorPane"),
  drawerBackdrop: document.getElementById("drawerBackdrop"),
  toggleSidebarBtn: document.getElementById("toggleSidebarBtn"),
  closeSidebarBtn: document.getElementById("closeSidebarBtn"),
  toggleInspectorBtn: document.getElementById("toggleInspectorBtn"),
  closeInspectorBtn: document.getElementById("closeInspectorBtn"),
  toggleMobileMenuBtn: document.getElementById("toggleMobileMenuBtn"),
  topbarCollapsible: document.getElementById("topbarCollapsible"),
  scheduleBar: document.getElementById("scheduleBar"),
  toggleScheduleBarBtn: document.getElementById("toggleScheduleBarBtn"),
  scheduleSummaryText: document.getElementById("scheduleSummaryText"),
};

// --- Utilities ---

async function apiFetch(url, options = {}) {
  const res = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      "X-Workspace-Token": WORKSPACE_TOKEN,
      ...(options.headers || {}),
    },
    ...options,
  });
  if (res.status === 401) {
    window.location.href = "/";
    throw new Error("로그인이 필요합니다.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `요청 실패 (${res.status})`);
  }
  return data;
}

function showToast(message) {
  const toast = document.createElement("div");
  toast.className = "toast";
  toast.textContent = message;
  els.toastContainer.appendChild(toast);
  setTimeout(() => toast.remove(), 3000);
}

function escapeHtml(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

// --- Mobile Drawers & Responsive Controls ---

function isMobileDrawerViewport() {
  return window.matchMedia("(max-width: 1024px)").matches;
}

function closeAllDrawers() {
  if (els.sidebarPane) els.sidebarPane.classList.remove("drawer-open");
  if (els.inspectorPane) els.inspectorPane.classList.remove("drawer-open");
  if (els.topbarCollapsible) els.topbarCollapsible.classList.remove("menu-open");
  if (els.toggleMobileMenuBtn) els.toggleMobileMenuBtn.setAttribute("aria-expanded", "false");
  if (els.drawerBackdrop) els.drawerBackdrop.classList.add("hidden");
}

function toggleSidebarDrawer() {
  if (!els.sidebarPane) return;
  const willOpen = !els.sidebarPane.classList.contains("drawer-open");
  closeAllDrawers();
  if (willOpen) {
    els.sidebarPane.classList.add("drawer-open");
    if (els.drawerBackdrop) els.drawerBackdrop.classList.remove("hidden");
  }
}

function toggleInspectorDrawer() {
  if (!els.inspectorPane) return;
  const willOpen = !els.inspectorPane.classList.contains("drawer-open");
  closeAllDrawers();
  if (willOpen) {
    els.inspectorPane.classList.add("drawer-open");
    if (els.drawerBackdrop) els.drawerBackdrop.classList.remove("hidden");
  }
}

function toggleMobileMenu() {
  if (!els.topbarCollapsible) return;
  const willOpen = !els.topbarCollapsible.classList.contains("menu-open");
  closeAllDrawers();
  if (willOpen) {
    els.topbarCollapsible.classList.add("menu-open");
    if (els.toggleMobileMenuBtn) els.toggleMobileMenuBtn.setAttribute("aria-expanded", "true");
    if (els.drawerBackdrop) els.drawerBackdrop.classList.remove("hidden");
  }
}

// --- Dark Mode ---

function initTheme() {
  const saved = localStorage.getItem("inkpulse-theme") || "light";
  applyTheme(saved);
}

function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem("inkpulse-theme", theme);
  els.themeToggleBtn.textContent = theme === "dark" ? "☀️ 라이트" : "🌙 다크";
}

// --- Web Audio API Chime & Web Notification ---

function playChime() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const notes = [587.33, 880.0];
    notes.forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = freq;
      const startTime = ctx.currentTime + idx * 0.18;
      gain.gain.setValueAtTime(0.001, startTime);
      gain.gain.exponentialRampToValueAtTime(0.18, startTime + 0.03);
      gain.gain.exponentialRampToValueAtTime(0.001, startTime + 0.45);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(startTime);
      osc.stop(startTime + 0.5);
    });
  } catch (err) {
    console.warn("Web Audio chime unavailable:", err);
  }
}

function updateNotifyButton() {
  if (!("Notification" in window)) {
    els.notifyPermBtn.textContent = "🔔 미지원";
    return;
  }
  if (Notification.permission === "granted") {
    els.notifyPermBtn.textContent = "🔔 알림 켜짐";
  } else if (Notification.permission === "denied") {
    els.notifyPermBtn.textContent = "🔕 차단됨";
  } else {
    els.notifyPermBtn.textContent = "🔔 알림";
  }
}

async function requestNotificationPermission() {
  if (!("Notification" in window)) {
    showToast("이 브라우저는 Web Notification을 지원하지 않습니다.");
    return;
  }
  const perm = await Notification.requestPermission();
  updateNotifyButton();
  if (perm === "granted") {
    playChime();
    new Notification("InkPulse 알림 활성화", {
      body: "연재 업로드 10분 전과 정각에 알림을 보내드립니다.",
    });
    showToast("브라우저 알림이 활성화되었습니다.");
  } else {
    showToast("알림 권한이 허용되지 않았습니다.");
  }
}

function triggerAlarm(title, body) {
  playChime();
  showToast(`${title} — ${body}`);
  if ("Notification" in window && Notification.permission === "granted") {
    new Notification(title, { body });
  }
}

// --- Weekly & One-time Schedule Countdown + Alarm Loop ---

async function refreshSchedules() {
  try {
    state.schedules = await apiFetch("/api/schedules");
    updateCountdownUI();
  } catch (err) {
    console.error("Failed to fetch schedules:", err);
  }
}

function computeNextWeeklyOccurrence(days, timeStr, nowDate) {
  if (!days || days.length === 0 || !timeStr || !timeStr.includes(":")) return null;
  const [hh, mm] = timeStr.split(":").map(Number);
  if (Number.isNaN(hh) || Number.isNaN(mm)) return null;

  // Convert JS getDay() (0=Sun..6=Sat) -> Python weekday (0=Mon..6=Sun)
  const nowPyDay = (nowDate.getDay() + 6) % 7;
  let bestDate = null;
  let bestDay = 0;

  for (const targetDay of days) {
    let deltaDays = (targetDay - nowPyDay + 7) % 7;
    const candidate = new Date(
      nowDate.getFullYear(),
      nowDate.getMonth(),
      nowDate.getDate() + deltaDays,
      hh,
      mm,
      0,
      0
    );
    // Keep within 60s past so exact-time alarm still triggers; otherwise roll to next week
    if (candidate.getTime() < nowDate.getTime() - 55 * 1000) {
      candidate.setDate(candidate.getDate() + 7);
    }
    if (!bestDate || candidate.getTime() < bestDate.getTime()) {
      bestDate = candidate;
      bestDay = targetDay;
    }
  }
  return bestDate ? { date: bestDate, dayLabel: DAY_LABELS[bestDay], timeStr } : null;
}

function formatCountdown(ms) {
  const totalSec = Math.max(0, Math.floor(ms / 1000));
  const days = Math.floor(totalSec / 86400);
  const hours = String(Math.floor((totalSec % 86400) / 3600)).padStart(2, "0");
  const mins = String(Math.floor((totalSec % 3600) / 60)).padStart(2, "0");
  const secs = String(totalSec % 60).padStart(2, "0");
  return days > 0 ? `D-${days} ${hours}:${mins}:${secs}` : `${hours}:${mins}:${secs}`;
}

function updateCountdownUI() {
  const now = new Date();
  const nowMs = now.getTime();
  let nearest = null;
  let nearestDiff = Infinity;

  // 1) Weekly project schedules (Feedback #3)
  for (const item of state.schedules.weekly || []) {
    const nextOcc = computeNextWeeklyOccurrence(item.schedule_days, item.schedule_time, now);
    if (!nextOcc) continue;
    const targetMs = nextOcc.date.getTime();
    const diff = targetMs - nowMs;
    const occKey = `${item.project_id}:${targetMs}`;

    if (diff > 0 && diff <= 10 * 60 * 1000 && !state.firedAlarms.has(`${occKey}:10m`)) {
      state.firedAlarms.add(`${occKey}:10m`);
      triggerAlarm(
        "업로드 10분 전 알림",
        `[${item.project_title}] ${nextOcc.dayLabel}요일 ${nextOcc.timeStr} 업로드까지 10분 남았습니다.`
      );
    }
    if (diff <= 0 && diff > -55 * 1000 && !state.firedAlarms.has(`${occKey}:0m`)) {
      state.firedAlarms.add(`${occKey}:0m`);
      triggerAlarm(
        "연재 업로드 시간!",
        `[${item.project_title}] ${nextOcc.dayLabel}요일 ${nextOcc.timeStr} 업로드 시각입니다.`
      );
    }

    if (diff > 0 && diff < nearestDiff) {
      nearestDiff = diff;
      nearest = {
        label: `${item.project_title} (${nextOcc.dayLabel} ${nextOcc.timeStr})`,
        diff,
      };
    }
  }

  // 2) Legacy one-time schedules if any
  for (const item of state.schedules.once || []) {
    const targetMs = new Date(item.scheduled_at).getTime();
    if (Number.isNaN(targetMs)) continue;
    const diff = targetMs - nowMs;
    if (diff > 0 && diff < nearestDiff) {
      nearestDiff = diff;
      nearest = { label: item.episode_title, diff };
    }
  }

  if (!nearest) {
    els.countdownText.textContent = "예약된 업로드 없음";
  } else {
    els.countdownText.textContent = `${nearest.label} · ${formatCountdown(nearest.diff)}`;
  }
}

function renderActiveProjectScheduleBar() {
  const proj = state.projects.find((p) => p.id === state.activeProjectId);
  const selectedDays = new Set(proj ? proj.schedule_days || [] : []);
  const timeVal = proj && proj.schedule_time ? proj.schedule_time : "21:00";

  els.weekdayChips.querySelectorAll(".day-chip").forEach((btn) => {
    const d = Number(btn.dataset.day);
    btn.classList.toggle("selected", selectedDays.has(d));
  });
  els.scheduleTimeInput.value = timeVal;

  if (els.scheduleSummaryText) {
    if (selectedDays.size > 0) {
      const label = [...selectedDays]
        .sort((a, b) => a - b)
        .map((d) => DAY_LABELS[d])
        .join("·");
      els.scheduleSummaryText.textContent = `⏰ 연재 예약 · 매주 ${label} ${timeVal}`;
    } else {
      els.scheduleSummaryText.textContent = "⏰ 연재 예약 (미설정)";
    }
  }
}

async function saveActiveProjectSchedule(daysArray, timeStr) {
  if (!state.activeProjectId) return;
  try {
    const updated = await apiFetch(`/api/projects/${state.activeProjectId}`, {
      method: "PUT",
      body: JSON.stringify({
        schedule_days: daysArray,
        schedule_time: daysArray.length > 0 ? timeStr : "",
      }),
    });
    const proj = state.projects.find((p) => p.id === updated.id);
    if (proj) {
      proj.schedule_days = updated.schedule_days;
      proj.schedule_time = updated.schedule_time;
    }
    renderActiveProjectScheduleBar();
    renderSidebar();
    await refreshSchedules();
    if (daysArray.length > 0) {
      const label = daysArray.map((d) => DAY_LABELS[d]).join("·");
      showToast(`연재 예약 저장: 매주 ${label} ${timeStr}`);
    } else {
      showToast("연재 예약이 해제되었습니다.");
    }
  } catch (err) {
    showToast(err.message);
  }
}

// --- Platform Presets & Progress Bar ---

async function loadPresets() {
  state.presets = await apiFetch("/api/presets");
  renderPlatformSelect();
  renderPresetModalList();
}

function renderPlatformSelect() {
  els.platformSelect.innerHTML = "";
  for (const p of state.presets) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = `${p.name} (${p.min_chars.toLocaleString()}~${p.recommended_chars.toLocaleString()}자)`;
    els.platformSelect.appendChild(opt);
  }

  if (state.activePresetId && state.presets.some((p) => p.id === state.activePresetId)) {
    els.platformSelect.value = String(state.activePresetId);
  } else if (state.presets.length > 0) {
    state.activePresetId = state.presets[0].id;
    els.platformSelect.value = String(state.activePresetId);
  }
  updateLiveStats();
}

function getActivePreset() {
  return state.presets.find((p) => p.id === state.activePresetId) || state.presets[0] || null;
}

function updateLiveStats() {
  const text = els.episodeContent.value || "";
  const withSpaces = text.length;
  const withoutSpaces = text.replace(/\s/g, "").length;
  const lines = text.length === 0 ? 0 : text.split(/\r?\n/).length;

  els.statWithSpaces.textContent = withSpaces.toLocaleString();
  els.statWithoutSpaces.textContent = withoutSpaces.toLocaleString();
  els.statLines.textContent = lines.toLocaleString();

  const preset = getActivePreset();
  if (!preset) return;

  const pct = Math.min(100, Math.round((withSpaces / preset.recommended_chars) * 100));
  els.lengthProgressBar.style.width = `${pct}%`;
  els.lengthStatusText.textContent = `${withSpaces.toLocaleString()} / ${preset.recommended_chars.toLocaleString()}자`;

  els.lengthProgressBar.classList.remove("status-under", "status-optimal", "status-exceeded");
  els.platformBadge.classList.remove("badge-under", "badge-optimal", "badge-exceeded");

  if (withSpaces < preset.min_chars) {
    els.lengthProgressBar.classList.add("status-under");
    els.platformBadge.classList.add("badge-under");
    els.platformBadge.textContent = `최소 기준 미달 (${(preset.min_chars - withSpaces).toLocaleString()}자 부족)`;
  } else if (withSpaces < preset.recommended_chars) {
    els.lengthProgressBar.classList.add("status-optimal");
    els.platformBadge.classList.add("badge-optimal");
    els.platformBadge.textContent = "적정 분량";
  } else {
    els.lengthProgressBar.classList.add("status-exceeded");
    els.platformBadge.classList.add("badge-exceeded");
    els.platformBadge.textContent = "권장 분량 달성";
  }
}

function renderPresetModalList() {
  els.presetListContainer.innerHTML = "";
  for (const p of state.presets) {
    const row = document.createElement("div");
    row.className = "preset-row";
    row.innerHTML = `
      <input type="text" class="preset-name-in" value="${escapeHtml(p.name)}" />
      <input type="number" class="preset-min-in" value="${p.min_chars}" min="100" />
      <input type="number" class="preset-rec-in" value="${p.recommended_chars}" min="100" />
      <button class="btn btn-primary btn-sm save-preset-btn">저장</button>
      <button class="btn btn-danger-ghost btn-sm del-preset-btn" title="삭제">🗑</button>
    `;

    row.querySelector(".save-preset-btn").addEventListener("click", async () => {
      try {
        await apiFetch(`/api/presets/${p.id}`, {
          method: "PUT",
          body: JSON.stringify({
            name: row.querySelector(".preset-name-in").value.trim(),
            min_chars: Number(row.querySelector(".preset-min-in").value),
            recommended_chars: Number(row.querySelector(".preset-rec-in").value),
          }),
        });
        await loadPresets();
        showToast("플랫폼 프리셋이 수정되었습니다.");
      } catch (err) {
        showToast(err.message);
      }
    });

    row.querySelector(".del-preset-btn").addEventListener("click", async () => {
      if (!confirm(`'${p.name}' 프리셋을 삭제할까요?`)) return;
      try {
        await apiFetch(`/api/presets/${p.id}`, { method: "DELETE" });
        await loadPresets();
        showToast("프리셋이 삭제되었습니다.");
      } catch (err) {
        showToast(err.message);
      }
    });

    els.presetListContainer.appendChild(row);
  }
}

// --- Projects & Episodes CRUD (Feedback #2: Instant Create + Inline Rename + Accordion) ---

async function loadProjects(selectEpisodeId = null, editProjectId = null) {
  state.projects = await apiFetch("/api/projects");
  if (editProjectId !== null) {
    state.editingProjectId = editProjectId;
  }
  renderSidebar();

  if (selectEpisodeId) {
    await selectEpisode(selectEpisodeId);
    return;
  }

  if (state.activeEpisodeId) {
    const exists = state.projects.some((p) =>
      p.episodes.some((ep) => ep.id === state.activeEpisodeId)
    );
    if (exists) {
      renderActiveProjectScheduleBar();
      return;
    }
  }

  const firstProj = state.projects.find((p) => p.episodes.length > 0);
  if (firstProj) {
    await selectEpisode(firstProj.episodes[0].id);
  } else {
    state.activeEpisodeId = null;
    state.activeProjectId = null;
    els.editorContainer.classList.add("hidden");
    els.emptyState.classList.remove("hidden");
  }
}

async function commitProjectRename(proj, newTitle) {
  state.editingProjectId = null;
  const trimmed = newTitle.trim();
  if (!trimmed || trimmed === proj.title) {
    renderSidebar();
    return;
  }
  try {
    await apiFetch(`/api/projects/${proj.id}`, {
      method: "PUT",
      body: JSON.stringify({ title: trimmed }),
    });
    proj.title = trimmed;
    renderSidebar();
    await refreshSchedules();
    showToast("작품 제목이 수정되었습니다.");
  } catch (err) {
    showToast(err.message);
    renderSidebar();
  }
}

function renderSidebar() {
  els.projectList.innerHTML = "";
  for (const proj of state.projects) {
    const isCollapsed = state.collapsedProjects.has(proj.id);
    const isEditing = state.editingProjectId === proj.id;

    const card = document.createElement("div");
    card.className = "project-card";

    const header = document.createElement("div");
    header.className = "project-card-header";

    const toggleBtn = document.createElement("button");
    toggleBtn.className = "icon-btn";
    toggleBtn.textContent = isCollapsed ? "▸" : "▾";
    toggleBtn.title = isCollapsed ? "펼치기" : "접기";
    toggleBtn.addEventListener("click", () => {
      if (state.collapsedProjects.has(proj.id)) {
        state.collapsedProjects.delete(proj.id);
      } else {
        state.collapsedProjects.add(proj.id);
      }
      renderSidebar();
    });
    header.appendChild(toggleBtn);

    if (isEditing) {
      const titleInput = document.createElement("input");
      titleInput.type = "text";
      titleInput.className = "project-title-input";
      titleInput.value = proj.title;
      titleInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          commitProjectRename(proj, titleInput.value);
        } else if (e.key === "Escape") {
          state.editingProjectId = null;
          renderSidebar();
        }
      });
      titleInput.addEventListener("blur", () => {
        if (state.editingProjectId === proj.id) {
          commitProjectRename(proj, titleInput.value);
        }
      });
      header.appendChild(titleInput);
      setTimeout(() => {
        titleInput.focus();
        titleInput.select();
      }, 0);
    } else {
      const titleSpan = document.createElement("span");
      titleSpan.className = "project-title";
      const schedTag =
        proj.schedule_days && proj.schedule_days.length > 0 && proj.schedule_time ? "⏰ " : "";
      titleSpan.textContent = `${schedTag}${proj.title}`;
      titleSpan.title = "클릭해서 작품명 바로 수정";
      titleSpan.addEventListener("click", () => {
        state.editingProjectId = proj.id;
        renderSidebar();
      });
      header.appendChild(titleSpan);
    }

    const actions = document.createElement("div");
    actions.className = "project-actions";
    actions.innerHTML = `
      <button class="icon-btn add-ep-btn" title="새 회차 추가">＋</button>
      <button class="icon-btn rename-proj-btn" title="작품명 수정">✎</button>
      <button class="icon-btn del-proj-btn" title="작품 삭제">🗑</button>
    `;

    actions.querySelector(".add-ep-btn").addEventListener("click", async () => {
      try {
        state.collapsedProjects.delete(proj.id);
        const ep = await apiFetch(`/api/projects/${proj.id}/episodes`, {
          method: "POST",
          body: JSON.stringify({}),
        });
        await loadProjects(ep.id);
        if (isMobileDrawerViewport()) closeAllDrawers();
        showToast("새 회차가 추가되었습니다.");
      } catch (err) {
        showToast(err.message);
      }
    });

    actions.querySelector(".rename-proj-btn").addEventListener("click", () => {
      state.editingProjectId = proj.id;
      renderSidebar();
    });

    actions.querySelector(".del-proj-btn").addEventListener("click", async () => {
      if (!confirm(`'${proj.title}' 작품과 모든 회차를 삭제할까요?`)) return;
      try {
        await apiFetch(`/api/projects/${proj.id}`, { method: "DELETE" });
        if (state.activeProjectId === proj.id) {
          state.activeProjectId = null;
          state.activeEpisodeId = null;
        }
        await loadProjects();
        await refreshSchedules();
        showToast("작품이 삭제되었습니다.");
      } catch (err) {
        showToast(err.message);
      }
    });

    header.appendChild(actions);
    card.appendChild(header);

    if (!isCollapsed) {
      const epList = document.createElement("div");
      epList.className = "episode-list";

      for (const ep of proj.episodes) {
        const item = document.createElement("div");
        item.className = `episode-item ${ep.id === state.activeEpisodeId ? "active" : ""}`;
        item.innerHTML = `
          <span class="episode-item-title">${escapeHtml(ep.title)}</span>
          <span class="episode-meta">${ep.char_count.toLocaleString()}자</span>
          <button class="icon-btn del-ep-btn" title="회차 삭제">✕</button>
        `;

        item.addEventListener("click", async (e) => {
          if (e.target.closest(".del-ep-btn")) return;
          if (state.isDirty && state.activeEpisodeId) {
            await saveCurrentEpisode(true);
          }
          await selectEpisode(ep.id);
          if (isMobileDrawerViewport()) closeAllDrawers();
        });

        item.querySelector(".del-ep-btn").addEventListener("click", async (e) => {
          e.stopPropagation();
          if (!confirm(`'${ep.title}' 회차를 삭제할까요?`)) return;
          try {
            await apiFetch(`/api/episodes/${ep.id}`, { method: "DELETE" });
            if (state.activeEpisodeId === ep.id) state.activeEpisodeId = null;
            await loadProjects();
            showToast("회차가 삭제되었습니다.");
          } catch (err) {
            showToast(err.message);
          }
        });

        epList.appendChild(item);
      }

      card.appendChild(epList);
    }

    els.projectList.appendChild(card);
  }
}

async function selectEpisode(episodeId) {
  const ep = await apiFetch(`/api/episodes/${episodeId}`);
  state.activeEpisodeId = ep.id;
  state.activeProjectId = ep.project_id;
  state.isDirty = false;

  const parentProj = state.projects.find((p) => p.id === ep.project_id);
  if (parentProj && parentProj.default_platform_id) {
    state.activePresetId = parentProj.default_platform_id;
    els.platformSelect.value = String(state.activePresetId);
  }

  els.emptyState.classList.add("hidden");
  els.editorContainer.classList.remove("hidden");
  els.episodeTitleInput.value = ep.title || "";
  els.episodeContent.value = ep.content || "";
  els.saveStatus.textContent = "저장됨";

  state.issues = [];
  renderSpellcheckIssues();
  updateLiveStats();
  renderActiveProjectScheduleBar();
  renderSidebar();
}

function scheduleAutoSave() {
  state.isDirty = true;
  els.saveStatus.textContent = "3초 후 자동 저장...";
  if (state.autoSaveTimer) clearTimeout(state.autoSaveTimer);
  state.autoSaveTimer = setTimeout(() => {
    saveCurrentEpisode(true);
  }, 3000);
}

async function saveCurrentEpisode(isAuto = false) {
  if (!state.activeEpisodeId) return;
  if (state.autoSaveTimer) {
    clearTimeout(state.autoSaveTimer);
    state.autoSaveTimer = null;
  }

  els.saveStatus.textContent = "저장 중...";
  try {
    const updated = await apiFetch(`/api/episodes/${state.activeEpisodeId}`, {
      method: "PUT",
      body: JSON.stringify({
        title: els.episodeTitleInput.value.trim() || "제목 없음",
        content: els.episodeContent.value,
      }),
    });
    state.isDirty = false;
    const nowStr = new Date().toLocaleTimeString("ko-KR", { hour12: false });
    els.saveStatus.textContent = isAuto ? `자동 저장됨 (${nowStr})` : `저장됨 (${nowStr})`;

    for (const proj of state.projects) {
      const ep = proj.episodes.find((e) => e.id === updated.id);
      if (ep) {
        ep.title = updated.title;
        ep.char_count = updated.char_count;
      }
    }
    renderSidebar();
    if (!isAuto) showToast("저장되었습니다.");
  } catch (err) {
    els.saveStatus.textContent = "저장 실패";
    showToast(err.message);
  }
}

// --- Spellcheck & Style Check ---

async function runSpellcheck() {
  const text = els.episodeContent.value || "";
  if (!text.trim()) {
    state.issues = [];
    els.spellSummary.textContent = "검사할 본문이 비어 있습니다.";
    renderSpellcheckIssues();
    showToast("검사할 내용을 먼저 입력해 주세요.");
    return;
  }

  els.runSpellcheckBtn.disabled = true;
  els.runSpellcheckBtn.textContent = "검사 중...";
  els.spellSummary.textContent = "맞춤법 및 문체를 검사하는 중...";

  try {
    const result = await apiFetch("/api/spellcheck", {
      method: "POST",
      body: JSON.stringify({ text }),
    });
    state.issues = result.issues || [];
    els.spellProviderBadge.textContent = result.provider || "rule-based-ko-v2";
    const timeStr = new Date().toLocaleTimeString("ko-KR", { hour12: false });
    els.spellSummary.textContent =
      state.issues.length === 0
        ? `[${timeStr}] 발견된 맞춤법·문체 오류가 없습니다! 🎉`
        : `[${timeStr}] 총 ${state.issues.length}건의 수정 제안이 발견되었습니다.`;
    renderSpellcheckIssues();
    showToast(
      state.issues.length === 0
        ? "맞춤법 검사 완료: 오류 없음"
        : `맞춤법 검사 완료: ${state.issues.length}건 발견`
    );
  } catch (err) {
    els.spellSummary.textContent = `검사 중 오류: ${err.message}`;
    showToast(err.message);
  } finally {
    els.runSpellcheckBtn.disabled = false;
    els.runSpellcheckBtn.textContent = "검사 실행";
  }
}

function renderSpellcheckIssues() {
  els.spellIssueList.innerHTML = "";
  els.applyAllFixesBtn.classList.toggle("hidden", state.issues.length === 0);

  state.issues.forEach((issue) => {
    const card = document.createElement("div");
    card.className = "issue-card";
    card.innerHTML = `
      <div class="issue-top">
        <span class="issue-category">${escapeHtml(issue.category)}</span>
        <span class="issue-loc">${issue.line}줄 ${issue.column}열</span>
      </div>
      <div class="issue-diff">
        <span class="diff-orig">${escapeHtml(issue.original)}</span>
        <span>→</span>
        <span class="diff-sugg">${escapeHtml(issue.suggestion)}</span>
      </div>
      <div class="issue-msg">${escapeHtml(issue.message)}</div>
      <div class="issue-context">${escapeHtml(issue.context)}</div>
      <div class="issue-buttons">
        <button class="btn btn-ghost btn-sm locate-btn">위치 보기</button>
        <button class="btn btn-primary btn-sm apply-fix-btn">수정 적용</button>
      </div>
    `;

    card.querySelector(".locate-btn").addEventListener("click", () => {
      if (isMobileDrawerViewport()) closeAllDrawers();
      els.episodeContent.focus();
      els.episodeContent.setSelectionRange(issue.start, issue.end);
    });

    card.querySelector(".apply-fix-btn").addEventListener("click", async () => {
      const cur = els.episodeContent.value;
      if (cur.slice(issue.start, issue.end) !== issue.original) {
        showToast("본문이 변경되어 다시 검사합니다.");
        await runSpellcheck();
        return;
      }
      els.episodeContent.value =
        cur.slice(0, issue.start) + issue.suggestion + cur.slice(issue.end);
      updateLiveStats();
      scheduleAutoSave();
      await runSpellcheck();
      showToast(`'${issue.original}' → '${issue.suggestion}' 수정 완료`);
    });

    els.spellIssueList.appendChild(card);
  });
}

async function applyAllFixes() {
  if (state.issues.length === 0) return;
  let text = els.episodeContent.value;
  const sortedDesc = [...state.issues].sort((a, b) => b.start - a.start);
  let lastAppliedStart = Infinity;
  let count = 0;

  for (const issue of sortedDesc) {
    if (issue.end > lastAppliedStart) continue;
    if (text.slice(issue.start, issue.end) === issue.original) {
      text = text.slice(0, issue.start) + issue.suggestion + text.slice(issue.end);
      lastAppliedStart = issue.start;
      count += 1;
    }
  }

  els.episodeContent.value = text;
  updateLiveStats();
  scheduleAutoSave();
  await runSpellcheck();
  showToast(`총 ${count}건의 수정 제안을 일괄 적용했습니다.`);
}

// --- User Feedback Collection ---

async function loadFeedbacks() {
  try {
    const items = await apiFetch("/api/feedbacks");
    els.feedbackCountBadge.textContent = `${items.length}건`;
    els.feedbackListContainer.innerHTML = "";
    if (items.length === 0) {
      els.feedbackListContainer.innerHTML =
        '<div class="spell-summary">아직 등록된 피드백이 없습니다.</div>';
      return;
    }

    for (const fb of items) {
      const isDone = fb.status === "done";
      const card = document.createElement("div");
      card.className = `feedback-item ${isDone ? "is-done" : ""}`;
      const statusBadge = isDone
        ? '<span class="badge badge-exceeded">반영 완료</span>'
        : '<span class="badge badge-under">검토 중</span>';
      const dateStr = fb.created_at
        ? new Date(fb.created_at).toLocaleString("ko-KR", { hour12: false })
        : "";

      card.innerHTML = `
        <div class="feedback-item-top">
          <div>
            <span class="issue-category">${escapeHtml(fb.category)}</span>
            <strong>${escapeHtml(fb.author)}</strong>
            ${statusBadge}
          </div>
          <span class="issue-loc">${escapeHtml(dateStr)}</span>
        </div>
        <div class="feedback-item-content">${escapeHtml(fb.content)}</div>
        <div class="feedback-item-actions">
          <button class="btn btn-ghost btn-sm toggle-fb-btn">${isDone ? "다시 열기" : "반영 완료"}</button>
          <button class="btn btn-danger-ghost btn-sm del-fb-btn">삭제</button>
        </div>
      `;

      card.querySelector(".toggle-fb-btn").addEventListener("click", async () => {
        try {
          await apiFetch(`/api/feedbacks/${fb.id}`, {
            method: "PUT",
            body: JSON.stringify({ status: isDone ? "open" : "done" }),
          });
          await loadFeedbacks();
        } catch (err) {
          showToast(err.message);
        }
      });

      card.querySelector(".del-fb-btn").addEventListener("click", async () => {
        if (!confirm("이 피드백을 삭제할까요?")) return;
        try {
          await apiFetch(`/api/feedbacks/${fb.id}`, { method: "DELETE" });
          await loadFeedbacks();
        } catch (err) {
          showToast(err.message);
        }
      });

      els.feedbackListContainer.appendChild(card);
    }
  } catch (err) {
    showToast(err.message);
  }
}

async function submitFeedback(e) {
  e.preventDefault();
  const content = els.feedbackContent.value.trim();
  if (!content) return;
  try {
    await apiFetch("/api/feedbacks", {
      method: "POST",
      body: JSON.stringify({
        author: els.feedbackAuthor.value.trim() || CURRENT_USERNAME || "익명",
        category: els.feedbackCategory.value,
        content,
        episode_context: els.episodeTitleInput.value.trim() || "",
      }),
    });
    els.feedbackContent.value = "";
    await loadFeedbacks();
    showToast("피드백이 저장되었습니다. 소중한 의견 감사합니다!");
  } catch (err) {
    showToast(err.message);
  }
}

// --- Event Listeners ---

function bindEvents() {
  els.episodeContent.addEventListener("input", () => {
    updateLiveStats();
    scheduleAutoSave();
  });

  els.episodeTitleInput.addEventListener("input", scheduleAutoSave);
  els.saveNowBtn.addEventListener("click", () => saveCurrentEpisode(false));

  // Weekly schedule weekday toggle & time picker (Feedback #3)
  els.weekdayChips.querySelectorAll(".day-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      const proj = state.projects.find((p) => p.id === state.activeProjectId);
      if (!proj) return;
      const d = Number(btn.dataset.day);
      const nextDays = new Set(proj.schedule_days || []);
      if (nextDays.has(d)) {
        nextDays.delete(d);
      } else {
        nextDays.add(d);
      }
      const sorted = [...nextDays].sort((a, b) => a - b);
      const timeVal = els.scheduleTimeInput.value || "21:00";
      saveActiveProjectSchedule(sorted, timeVal);
    });
  });

  els.scheduleTimeInput.addEventListener("change", () => {
    const proj = state.projects.find((p) => p.id === state.activeProjectId);
    if (!proj) return;
    const days = proj.schedule_days && proj.schedule_days.length > 0 ? proj.schedule_days : [0];
    saveActiveProjectSchedule(days, els.scheduleTimeInput.value || "21:00");
  });

  els.clearScheduleBtn.addEventListener("click", () => {
    saveActiveProjectSchedule([], "");
  });

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      saveCurrentEpisode(false);
    } else if (e.key === "Escape") {
      closeAllDrawers();
    }
  });

  if (els.toggleSidebarBtn) {
    els.toggleSidebarBtn.addEventListener("click", toggleSidebarDrawer);
  }
  if (els.closeSidebarBtn) {
    els.closeSidebarBtn.addEventListener("click", closeAllDrawers);
  }
  if (els.toggleInspectorBtn) {
    els.toggleInspectorBtn.addEventListener("click", toggleInspectorDrawer);
  }
  if (els.closeInspectorBtn) {
    els.closeInspectorBtn.addEventListener("click", closeAllDrawers);
  }
  if (els.toggleMobileMenuBtn) {
    els.toggleMobileMenuBtn.addEventListener("click", toggleMobileMenu);
  }
  if (els.drawerBackdrop) {
    els.drawerBackdrop.addEventListener("click", closeAllDrawers);
  }
  if (els.toggleScheduleBarBtn && els.scheduleBar) {
    els.toggleScheduleBarBtn.addEventListener("click", () => {
      const expanded = els.scheduleBar.classList.toggle("expanded");
      els.toggleScheduleBarBtn.setAttribute("aria-expanded", String(expanded));
    });
  }
  window.addEventListener("resize", () => {
    if (!isMobileDrawerViewport()) closeAllDrawers();
  });

  // Feedback #2: Instant project creation (no window.prompt popup!) + inline rename focus
  els.newProjectBtn.addEventListener("click", async () => {
    try {
      const proj = await apiFetch("/api/projects", {
        method: "POST",
        body: JSON.stringify({
          default_platform_id: state.activePresetId,
        }),
      });
      await loadProjects(proj.episodes[0]?.id || null, proj.id);
      showToast("새 작품이 생성되었습니다. 이름을 바로 입력해 보세요!");
    } catch (err) {
      showToast(err.message);
    }
  });

  els.platformSelect.addEventListener("change", async () => {
    state.activePresetId = Number(els.platformSelect.value);
    updateLiveStats();
    if (state.activeProjectId) {
      await apiFetch(`/api/projects/${state.activeProjectId}`, {
        method: "PUT",
        body: JSON.stringify({ default_platform_id: state.activePresetId }),
      }).catch(() => {});
    }
  });

  els.openPresetModalBtn.addEventListener("click", () => {
    closeAllDrawers();
    renderPresetModalList();
    els.presetModal.classList.remove("hidden");
  });
  els.closePresetModalBtn.addEventListener("click", () => {
    els.presetModal.classList.add("hidden");
  });
  els.presetModal.addEventListener("click", (e) => {
    if (e.target === els.presetModal) els.presetModal.classList.add("hidden");
  });

  els.addPresetForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/presets", {
        method: "POST",
        body: JSON.stringify({
          name: els.newPresetName.value.trim(),
          min_chars: Number(els.newPresetMin.value),
          recommended_chars: Number(els.newPresetRec.value),
        }),
      });
      els.newPresetName.value = "";
      await loadPresets();
      showToast("새 플랫폼 프리셋이 추가되었습니다.");
    } catch (err) {
      showToast(err.message);
    }
  });

  els.runSpellcheckBtn.addEventListener("click", runSpellcheck);
  els.applyAllFixesBtn.addEventListener("click", applyAllFixes);
  els.notifyPermBtn.addEventListener("click", requestNotificationPermission);

  els.openFeedbackModalBtn.addEventListener("click", async () => {
    closeAllDrawers();
    els.feedbackModal.classList.remove("hidden");
    await loadFeedbacks();
  });
  els.closeFeedbackModalBtn.addEventListener("click", () => {
    els.feedbackModal.classList.add("hidden");
  });
  els.feedbackModal.addEventListener("click", (e) => {
    if (e.target === els.feedbackModal) els.feedbackModal.classList.add("hidden");
  });
  els.feedbackForm.addEventListener("submit", submitFeedback);

  els.themeToggleBtn.addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme") || "light";
    applyTheme(cur === "dark" ? "light" : "dark");
  });

  // Password Change Modal
  const openPwdBtn = document.getElementById("openPasswordModalBtn");
  const closePwdBtn = document.getElementById("closePasswordModalBtn");
  const pwdModal = document.getElementById("passwordModal");
  const pwdForm = document.getElementById("passwordForm");
  const pwdError = document.getElementById("passwordError");
  const curPwdIn = document.getElementById("currentPasswordInput");
  const newPwdIn = document.getElementById("newPasswordInput");
  const cfmPwdIn = document.getElementById("confirmPasswordInput");

  const closePwdModal = () => {
    if (!pwdModal) return;
    pwdModal.classList.add("hidden");
    if (pwdForm) pwdForm.reset();
    if (pwdError) pwdError.classList.add("hidden");
  };

  if (openPwdBtn && pwdModal) {
    openPwdBtn.addEventListener("click", () => {
      closeAllDrawers();
      pwdModal.classList.remove("hidden");
      if (curPwdIn) curPwdIn.focus();
    });
  }
  if (closePwdBtn) closePwdBtn.addEventListener("click", closePwdModal);
  if (pwdModal) {
    pwdModal.addEventListener("click", (e) => {
      if (e.target === pwdModal) closePwdModal();
    });
  }
  if (pwdForm) {
    pwdForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (pwdError) pwdError.classList.add("hidden");
      const current_password = curPwdIn.value;
      const new_password = newPwdIn.value;
      const confirm_password = cfmPwdIn.value;
      if (new_password !== confirm_password) {
        if (pwdError) {
          pwdError.textContent = "새 비밀번호와 확인 비밀번호가 일치하지 않습니다.";
          pwdError.classList.remove("hidden");
        }
        return;
      }
      try {
        const res = await apiFetch("/api/auth/change-password", {
          method: "POST",
          body: JSON.stringify({ current_password, new_password }),
        });
        if (res.workspace_token) {
          WORKSPACE_TOKEN = res.workspace_token;
          document.body.dataset.workspaceToken = res.workspace_token;
        }
        if (res.workspace_url && window.history && window.history.replaceState) {
          window.history.replaceState(null, "", res.workspace_url);
        }
        closePwdModal();
        showToast("비밀번호가 안전하게 변경되었고 보안 토큰이 갱신되었습니다.");
      } catch (err) {
        if (pwdError) {
          pwdError.textContent = err.message || "비밀번호 변경에 실패했습니다.";
          pwdError.classList.remove("hidden");
        }
      }
    });
  }

  els.logoutBtn.addEventListener("click", async () => {
    if (state.isDirty && state.activeEpisodeId) {
      await saveCurrentEpisode(true);
    }
    await apiFetch("/api/auth/logout", { method: "POST" }).catch(() => {});
    window.location.href = "/";
  });
}

// --- Bootstrap ---

async function init() {
  initTheme();
  updateNotifyButton();
  bindEvents();
  await loadPresets();
  await loadProjects();
  await refreshSchedules();
  setInterval(updateCountdownUI, 1000);
}

init();

/**
 * UI interactions for Cradle AI.
 * Handles the upload -> processing -> dashboard flow and paints API results.
 */

let currentVideoId = null;
let pollInterval = null;

const state = {
  uploadStage: null,
  processingStage: null,
  dashboardStage: null,
  reportsStage: null,
  fileInput: null,
  statusDot: null,
  statusText: null,
  processingSub: null,
  processingFill: null,
  dashboardNavLink: null,
  reportsNavLink: null,
};

document.addEventListener('DOMContentLoaded', () => {
  cacheElements();
  setupUploadControls();
  setupNavControls();
  if (!resumeLastAnalysis()) {
    showUploadStage();
  }
});

function cacheElements() {
  state.uploadStage = document.getElementById('uploadStage');
  state.processingStage = document.getElementById('processingStage');
  state.dashboardStage = document.getElementById('dashboardStage');
  state.reportsStage = document.getElementById('reportsStage');
  state.fileInput = document.getElementById('fileInput');
  state.statusDot = document.getElementById('statusDot');
  state.statusText = document.getElementById('statusText');
  state.processingSub = document.getElementById('processingSub');
  state.processingFill = document.getElementById('processingFill');
  state.dashboardNavLink = document.getElementById('dashboardNavLink');
  state.reportsNavLink = document.getElementById('reportsNavLink');
}

function setupNavControls() {
  state.dashboardNavLink?.addEventListener('click', (event) => {
    event.preventDefault();
    if (currentVideoId) {
      showDashboardStage();
    } else {
      showUploadStage();
    }
  });

  state.reportsNavLink?.addEventListener('click', (event) => {
    event.preventDefault();
    showReportsStage();
  });

  document.getElementById('viewAllReportsLink')?.addEventListener('click', (event) => {
    event.preventDefault();
    showReportsStage();
  });
}

function setupUploadControls() {
  const uploadDropzone = document.getElementById('dropzone');
  const dashboardDropzone = document.getElementById('dropzoneAgain');
  const chooseFileBtn = document.getElementById('chooseFileBtn');
  const chooseFileBtnAgain = document.getElementById('chooseFileBtnAgain');

  chooseFileBtn?.addEventListener('click', () => state.fileInput?.click());
  chooseFileBtnAgain?.addEventListener('click', () => {
    showUploadStage();
    state.fileInput?.click();
  });

  state.fileInput?.addEventListener('change', async () => {
    const [file] = state.fileInput.files;
    if (file) {
      await handleVideoUpload(file);
      state.fileInput.value = '';
    }
  });

  setupDropzone(uploadDropzone);
  setupDropzone(dashboardDropzone);
}

function setupDropzone(dropzone) {
  if (!dropzone) return;

  dropzone.addEventListener('click', (event) => {
    if (!event.target.closest('button')) {
      state.fileInput?.click();
    }
  });

  dropzone.addEventListener('dragover', (event) => {
    event.preventDefault();
    dropzone.style.borderColor = 'var(--baby-300)';
    dropzone.style.background = 'rgba(27, 42, 92, 0.6)';
  });

  dropzone.addEventListener('dragleave', () => resetDropzone(dropzone));

  dropzone.addEventListener('drop', async (event) => {
    event.preventDefault();
    resetDropzone(dropzone);

    const [file] = event.dataTransfer.files;
    if (file) {
      await handleVideoUpload(file);
    }
  });
}

const ACCEPTED_EXTENSIONS = ['.mp4', '.mov'];

async function handleVideoUpload(file) {
  const hasAcceptedExtension = ACCEPTED_EXTENSIONS.some((extension) =>
    file.name.toLowerCase().endsWith(extension)
  );
  if (!file.type.includes('video') && !hasAcceptedExtension) {
    showError('Please upload an MP4 or MOV video file.');
    return;
  }

  try {
    showProcessingStage('Uploading nursery video...', 5);
    markProcessingStep(0);

    const response = await api.uploadVideo(file);
    currentVideoId = response.video_id || response.analysis_id;
    localStorage.setItem('cradle:lastVideoId', currentVideoId);

    setStatus('Processing video...', 'move');
    startPollingStatus();
  } catch (error) {
    console.error('Upload failed:', error);
    showError(`Upload failed: ${error.message}`);
    showUploadStage();
  }
}

function startPollingStatus() {
  clearExistingPoll();

  let pollCount = 0;
  const maxPolls = 300;

  pollInterval = setInterval(async () => {
    pollCount += 1;

    try {
      const status = await api.getUploadStatus(currentVideoId);
      updateProcessingProgress(status);

      if (status.status === 'completed') {
        clearExistingPoll();
        await showAnalysisResults();
      } else if (status.status === 'error') {
        clearExistingPoll();
        showError(status.current_step || 'Processing failed. Please try again.');
        showUploadStage();
      } else if (pollCount > maxPolls) {
        clearExistingPoll();
        showError('Processing took too long. Please try again.');
        showUploadStage();
      }
    } catch (error) {
      console.error('Polling error:', error);
    }
  }, 2000);
}

function updateProcessingProgress(status) {
  const percent = status.progress_percent ?? 0;
  const stepText = status.current_step || 'Analyzing nursery video...';

  showProcessingStage(stepText, percent);

  if (percent >= 75) {
    markProcessingStep(3);
  } else if (percent >= 50) {
    markProcessingStep(2);
  } else if (percent >= 20) {
    markProcessingStep(1);
  } else {
    markProcessingStep(0);
  }
}

async function showAnalysisResults() {
  try {
    showProcessingStage('Loading analysis results...', 95);
    const analysis = await api.getAnalysis(currentVideoId);

    updateStatsCards(analysis.stats);
    updateTimeline(analysis.timeline);
    updateSummary(analysis.summary, analysis.key_insights, analysis.generated_at);
    updateSleepScore(analysis.sleep_quality_score);
    updateSourceFile(analysis.filename, analysis.upload_date);
    updateTimelineDuration(analysis.duration_seconds);
    loadRecentNights();

    showDashboardStage();
  } catch (error) {
    console.error('Failed to load analysis:', error);
    showError('Failed to load analysis results.');
    showUploadStage();
  }
}

function setActiveNav(link) {
  state.dashboardNavLink?.classList.toggle('active', link === state.dashboardNavLink);
  state.reportsNavLink?.classList.toggle('active', link === state.reportsNavLink);
}

function setDisplay(el, value) {
  if (el) el.style.display = value;
}

function showUploadStage() {
  clearExistingPoll();
  currentVideoId = null;
  localStorage.removeItem('cradle:lastVideoId');
  setDisplay(state.uploadStage, 'block');
  setDisplay(state.processingStage, 'none');
  setDisplay(state.dashboardStage, 'none');
  setDisplay(state.reportsStage, 'none');
  setActiveNav(state.dashboardNavLink);
  setStatus('No video uploaded yet', 'idle');
  resetProcessingSteps();
}

function showProcessingStage(message, percent) {
  setDisplay(state.uploadStage, 'none');
  setDisplay(state.processingStage, 'block');
  setDisplay(state.dashboardStage, 'none');
  setDisplay(state.reportsStage, 'none');
  setActiveNav(state.dashboardNavLink);

  if (state.processingSub) state.processingSub.textContent = message;
  if (state.processingFill) {
    state.processingFill.style.width = `${Math.max(0, Math.min(100, percent))}%`;
  }
}

function showDashboardStage() {
  setDisplay(state.uploadStage, 'none');
  setDisplay(state.processingStage, 'none');
  setDisplay(state.dashboardStage, 'block');
  setDisplay(state.reportsStage, 'none');
  setActiveNav(state.dashboardNavLink);
  setStatus('Last night processed', 'adult');
  markProcessingStep(4);
}

async function showReportsStage() {
  clearExistingPoll();
  setDisplay(state.uploadStage, 'none');
  setDisplay(state.processingStage, 'none');
  setDisplay(state.dashboardStage, 'none');
  setDisplay(state.reportsStage, 'block');
  setActiveNav(state.reportsNavLink);

  const listEl = document.getElementById('reportsList');
  const countEl = document.getElementById('reportsCount');
  if (listEl) listEl.innerHTML = '<div class="reports-empty">Loading...</div>';

  try {
    const response = await api.listVideos();
    const videos = response.videos || [];
    if (countEl) countEl.textContent = `${videos.length} upload${videos.length === 1 ? '' : 's'}`;
    renderReportsList(videos);
  } catch (error) {
    console.error('Failed to load past uploads:', error);
    if (listEl) listEl.innerHTML = '<div class="reports-empty">Couldn\'t load past uploads.</div>';
  }
}

function renderReportsList(videos) {
  const listEl = document.getElementById('reportsList');
  if (!listEl) return;

  if (!videos.length) {
    listEl.innerHTML = '<div class="reports-empty">No videos uploaded yet.</div>';
    return;
  }

  listEl.innerHTML = videos
    .map((video) => {
      const date = video.upload_date ? new Date(video.upload_date).toLocaleString() : 'Unknown date';
      const isCompleted = video.status === 'completed';
      return `
        <div class="report-row${isCompleted ? '' : ' disabled'}" data-video-id="${escapeHtml(video.video_id)}">
          <div>
            <div class="report-name">${escapeHtml(video.filename)}</div>
            <div class="report-date">${escapeHtml(date)}</div>
          </div>
          <span class="report-status ${escapeHtml(video.status)}">${escapeHtml(video.status)}</span>
        </div>
      `;
    })
    .join('');

  listEl.querySelectorAll('.report-row').forEach((row) => {
    row.addEventListener('click', () => openReportRow(row.dataset.videoId));
  });
}

async function openReportRow(videoId) {
  try {
    const status = await api.getUploadStatus(videoId);
    if (status.status === 'completed') {
      currentVideoId = videoId;
      localStorage.setItem('cradle:lastVideoId', videoId);
      await showAnalysisResults();
    } else if (status.status === 'error') {
      showToast(`This video failed to process: ${status.current_step || 'unknown error'}`, { type: 'error' });
    } else {
      showToast('Still processing - check back shortly.', { type: 'info' });
    }
  } catch (error) {
    console.error('Failed to open past upload:', error);
    showError('Could not load that video.');
  }
}

function updateSourceFile(filename, uploadDate) {
  const el = document.getElementById('sourceFile');
  if (!el) return;

  if (!filename) {
    el.textContent = '';
    return;
  }

  const dateText = uploadDate ? ` · uploaded ${new Date(uploadDate).toLocaleString()}` : '';
  el.textContent = `Analyzed: ${filename}${dateText}`;
}

function markProcessingStep(activeIndex) {
  const steps = document.querySelectorAll('#processingSteps .p-step');
  steps.forEach((step, index) => {
    step.classList.toggle('done', index < activeIndex);
    step.classList.toggle('active', index === activeIndex);
  });
}

function resetProcessingSteps() {
  document.querySelectorAll('#processingSteps .p-step').forEach((step) => {
    step.classList.remove('active', 'done');
  });
  if (state.processingFill) {
    state.processingFill.style.width = '0%';
  }
}

function updateStatsCards(stats) {
  if (!stats) return;

  const sleepCard = document.querySelector('.stat-card:nth-child(1) .stat-value');
  if (sleepCard) {
    const hours = Math.floor((stats.total_sleep_minutes || 0) / 60);
    const mins = Math.floor((stats.total_sleep_minutes || 0) % 60);
    sleepCard.textContent = `${hours}h ${mins}m`;
  }

  const cryCard = document.querySelector('.stat-card:nth-child(2) .stat-value');
  if (cryCard) {
    cryCard.textContent = `${stats.crying_episodes || 0} episodes`;
  }

  const cryLabel = document.querySelector('.stat-card:nth-child(2) .stat-label');
  if (cryLabel) {
    cryLabel.textContent = `Crying · ${Math.round(stats.crying_total_minutes || 0)}m total`;
  }

  const moveCard = document.querySelector('.stat-card:nth-child(3) .stat-value');
  if (moveCard) {
    moveCard.textContent = `${stats.wake_ups || 0} wake-ups`;
  }

  const adultCard = document.querySelector('.stat-card:nth-child(4) .stat-value');
  if (adultCard) {
    adultCard.textContent = `${stats.caregiver_visits || 0} visits`;
  }
}

function updateTimeline(timelineItems) {
  const timeline = document.querySelector('.timeline');
  if (!timeline || !timelineItems) return;

  timeline.innerHTML = timelineItems
    .map((item) => {
      const visualType = getTimelineVisualType(item.event_type);
      const badgeLabel = item.badge_type ? item.badge_type.replace('bg-', '') : visualType;
      return `
        <div class="t-item">
          <div class="t-dot c-${visualType}" style="background: var(--glow-${visualType});"></div>
          <div class="t-time">${escapeHtml(item.time)}</div>
          <div class="t-label">${escapeHtml(item.label)}</div>
          <div class="t-detail">${escapeHtml(item.detail)}</div>
          <span class="t-badge ${escapeHtml(item.badge_type || `bg-${visualType}`)}">${escapeHtml(badgeLabel)}</span>
        </div>
      `;
    })
    .join('');
}

function getTimelineVisualType(eventType) {
  const visualTypeByEvent = {
    adult: 'adult',
    adult_detected: 'adult',
    adult_presence: 'adult',
    caregiver_visit: 'adult',
    cry: 'cry',
    crying_detected: 'cry',
    crying_likelihood: 'cry',
    movement: 'move',
    movement_detected: 'move',
    wake_up: 'move',
    wake_up_likelihood: 'move',
    restless: 'move',
    sleep: 'sleep',
  };

  return visualTypeByEvent[eventType] || 'sleep';
}

function updateSummary(summary, keyInsights, generatedAt) {
  const summaryEl = document.querySelector('.summary-text');
  if (summaryEl) {
    summaryEl.textContent = summary || 'No summary available for this analysis.';
    if (summary && Array.isArray(keyInsights) && keyInsights.length) {
      summaryEl.textContent += ` Key insights: ${keyInsights.join('; ')}.`;
    }
  }

  const generatedEl = document.getElementById('summaryGeneratedAt');
  if (generatedEl) {
    generatedEl.textContent = generatedAt
      ? `Generated ${new Date(generatedAt).toLocaleString()}`
      : '';
  }
}

function updateTimelineDuration(durationSeconds) {
  const el = document.getElementById('timelineDuration');
  if (!el) return;

  if (!durationSeconds || durationSeconds <= 0) {
    el.textContent = '';
    return;
  }

  const totalMinutes = Math.round(durationSeconds / 60);
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  el.textContent = hours > 0 ? `${hours}h ${minutes}m recording` : `${minutes}m recording`;
}

async function loadRecentNights() {
  const listEl = document.getElementById('recentNightsList');
  if (!listEl) return;

  try {
    const response = await api.listVideos();
    const videos = (response.videos || []).slice(0, 3);
    if (!videos.length) {
      listEl.innerHTML = '<div class="reports-empty">No previous uploads yet.</div>';
      return;
    }
    listEl.innerHTML = videos
      .map((video) => {
        const date = video.upload_date ? new Date(video.upload_date).toLocaleDateString() : 'Unknown date';
        const isCompleted = video.status === 'completed';
        return `
          <div class="report-row${isCompleted ? '' : ' disabled'}" data-video-id="${escapeHtml(video.video_id)}">
            <div>
              <div class="report-name">${escapeHtml(video.filename)}</div>
              <div class="report-date">${escapeHtml(date)}</div>
            </div>
            <span class="report-status ${escapeHtml(video.status)}">${escapeHtml(video.status)}</span>
          </div>
        `;
      })
      .join('');

    listEl.querySelectorAll('.report-row').forEach((row) => {
      row.addEventListener('click', () => openReportRow(row.dataset.videoId));
    });
  } catch (error) {
    console.error('Failed to load recent nights:', error);
    listEl.innerHTML = '<div class="reports-empty">Couldn\'t load recent nights.</div>';
  }
}

function updateSleepScore(score) {
  const captionEl = document.getElementById('scoreCaption');

  if (score === undefined || score === null) {
    if (captionEl) captionEl.textContent = '';
    return;
  }

  const scoreEl = document.querySelector('.sleep-score');
  if (scoreEl) {
    scoreEl.innerHTML = `${score}<span>/100</span>`;
  }

  if (captionEl) {
    let caption;
    if (score >= 85) caption = 'A calm, well-rested night.';
    else if (score >= 65) caption = 'A fairly settled night.';
    else caption = 'A rougher night than usual.';
    captionEl.textContent = caption;
  }

  const scoreBar = document.querySelector('#dashboardStage .score-fill');
  if (scoreBar) {
    scoreBar.style.width = `${score}%`;
  }
}

function setStatus(text, type) {
  if (state.statusText) state.statusText.textContent = text;
  if (!state.statusDot) return;

  const colors = {
    idle: ['rgba(228, 243, 252, 0.3)', 'none'],
    move: ['var(--glow-move)', '0 0 8px var(--glow-move)'],
    adult: ['var(--glow-adult)', '0 0 8px var(--glow-adult)'],
    cry: ['var(--glow-cry)', '0 0 8px var(--glow-cry)'],
  };
  const [background, shadow] = colors[type] || colors.idle;
  state.statusDot.style.background = background;
  state.statusDot.style.boxShadow = shadow;
}

function resetDropzone(dropzone) {
  dropzone.style.borderColor = 'rgba(169, 216, 245, 0.35)';
  dropzone.style.background = 'linear-gradient(180deg, rgba(27, 42, 92, 0.4), rgba(11, 19, 48, 0.4))';
}

function clearExistingPoll() {
  if (pollInterval) {
    clearInterval(pollInterval);
    pollInterval = null;
  }
}

function showError(message) {
  console.error(message);
  showToast(message, { type: 'error' });
}

function showToast(message, { type = 'info', duration = 5000 } = {}) {
  const container = document.getElementById('toastContainer');
  if (!container) return;

  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;
  toast.textContent = message;
  container.appendChild(toast);

  const remove = () => {
    toast.classList.add('toast-leaving');
    toast.addEventListener('animationend', () => toast.remove(), { once: true });
  };

  setTimeout(remove, duration);
  toast.addEventListener('click', remove);
}

function resumeLastAnalysis() {
  const savedVideoId = localStorage.getItem('cradle:lastVideoId');
  if (!savedVideoId) return false;

  currentVideoId = savedVideoId;
  api
    .getUploadStatus(savedVideoId)
    .then((status) => {
      if (status.status === 'completed') {
        return showAnalysisResults();
      }
      if (status.status === 'processing' || status.status === 'queued') {
        setStatus('Processing video...', 'move');
        showProcessingStage(status.current_step || 'Analyzing nursery video...', status.progress_percent ?? 0);
        startPollingStatus();
      } else {
        localStorage.removeItem('cradle:lastVideoId');
        showUploadStage();
      }
      return null;
    })
    .catch(() => {
      localStorage.removeItem('cradle:lastVideoId');
      showUploadStage();
    });

  return true;
}

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

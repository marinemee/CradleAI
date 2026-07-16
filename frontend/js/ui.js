/**
 * UI Interactions for Cradle AI Dashboard
 * Handles user interactions and DOM updates
 */

// Current video state
let currentVideoId = null;
let pollInterval = null;

// Initialize UI on page load
document.addEventListener('DOMContentLoaded', () => {
  initializeUI();
  setupEventListeners();
  optionallyLoadLastAnalysis();
});

function initializeUI() {
  // Setup dropzone
  const dropzone = document.querySelector('.dropzone');
  if (!dropzone) return;

  dropzone.addEventListener('dragover', (e) => {
    e.preventDefault();
    dropzone.style.borderColor = 'var(--baby-300)';
    dropzone.style.background = 'rgba(27, 42, 92, 0.6)';
  });

  dropzone.addEventListener('dragleave', () => {
    dropzone.style.borderColor = 'rgba(169, 216, 245, 0.35)';
    dropzone.style.background = 'linear-gradient(180deg, rgba(27, 42, 92, 0.4), rgba(11, 19, 48, 0.4))';
  });

  dropzone.addEventListener('drop', async (e) => {
    e.preventDefault();
    dropzone.style.borderColor = 'rgba(169, 216, 245, 0.35)';
    dropzone.style.background = 'linear-gradient(180deg, rgba(27, 42, 92, 0.4), rgba(11, 19, 48, 0.4))';

    const files = e.dataTransfer.files;
    if (files.length > 0) {
      await handleVideoUpload(files[0]);
    }
  });

  // Setup button click
  const btn = document.querySelector('.dz-btn');
  if (btn) {
    btn.addEventListener('click', () => {
      const input = document.createElement('input');
      input.type = 'file';
      input.accept = 'video/*';
      input.addEventListener('change', async (e) => {
        if (e.target.files.length > 0) {
          await handleVideoUpload(e.target.files[0]);
        }
      });
      input.click();
    });
  }
}

function setupEventListeners() {
  // Alert threshold sliders
  document.querySelectorAll('.threshold input[type=range]').forEach((range) => {
    const label = range.parentElement.querySelector('.threshold-val');
    range.addEventListener('input', () => {
      label.textContent = range.value + 's';
    });
  });

  // Alert rule switches
  document.querySelectorAll('.switch input[type=checkbox]').forEach((checkbox) => {
    checkbox.addEventListener('change', (e) => {
      console.log('Alert rule toggled:', e.target.checked);
      // TODO: Save to backend
    });
  });
}

async function handleVideoUpload(file) {
  try {
    if (!file || !file.type.startsWith('video/')) {
      throw new Error('Please choose a video file.');
    }

    stopPolling();

    console.log('Uploading video:', file.name);

    // Show loading state
    showProcessingScreen();

    // Upload
    const response = await api.uploadVideo(file);
    currentVideoId = response.video_id;
    localStorage.setItem('cradle:lastVideoId', currentVideoId);

    console.log('Video uploaded, ID:', currentVideoId);

    // Poll for completion
    startPollingStatus();
  } catch (error) {
    console.error('Upload failed:', error);
    showError(`Upload failed: ${error.message}`);
  }
}

function startPollingStatus() {
  stopPolling();
  let pollCount = 0;
  const maxPolls = 300; // 10 minutes max

  const poll = async () => {
    pollCount++;

    try {
      const status = await api.getUploadStatus(currentVideoId);
      console.log('Status:', status);

      updateProcessingProgress(status);

      if (status.status === 'completed') {
        stopPolling();
        showAnalysisResults();
      } else if (status.status === 'error') {
        stopPolling();
        showError(status.current_step || 'Processing failed. Please try again.');
      } else if (pollCount > maxPolls) {
        stopPolling();
        showError('Processing took too long. Please try again.');
      } else {
        pollInterval = setTimeout(poll, 2000);
      }
    } catch (error) {
      console.error('Polling error:', error);
      if (pollCount <= maxPolls) {
        pollInterval = setTimeout(poll, 2000);
      }
    }
  };

  poll();
}

function stopPolling() {
  if (pollInterval) {
    clearTimeout(pollInterval);
    pollInterval = null;
  }
}

function showProcessingScreen() {
  const title = document.querySelector('.dz-text-title');
  const subtitle = document.querySelector('.dz-text-sub');
  if (title) title.textContent = 'Reading your night';
  if (subtitle) subtitle.textContent = 'Uploading footage and preparing the AI timeline…';
}

function updateProcessingProgress(status) {
  console.log('Progress:', status.progress_percent, status.current_step);
  const title = document.querySelector('.dz-text-title');
  const subtitle = document.querySelector('.dz-text-sub');
  if (title) title.textContent = `${status.progress_percent}% analyzed`;
  if (subtitle) subtitle.textContent = status.current_step || 'Processing video…';
}

async function showAnalysisResults() {
  try {
    const analysis = await api.getAnalysis(currentVideoId);
    console.log('Analysis:', analysis);

    // Update UI with results
    updateStatsCards(analysis.stats);
    updateTimeline(analysis.timeline);
    updateSummary(analysis.summary);
    updateSleepScore(analysis.sleep_quality_score);

    // Show results screen
    scrollToResults();
  } catch (error) {
    console.error('Failed to load analysis:', error);
    showError('Failed to load analysis results');
  }
}

function updateStatsCards(stats) {
  if (!stats) return;

  // Update sleep time
  const sleepCard = document.querySelector('.stat-card:nth-child(1) .stat-value');
  if (sleepCard) {
    const hours = Math.floor(stats.total_sleep_minutes / 60);
    const mins = Math.floor(stats.total_sleep_minutes % 60);
    sleepCard.textContent = `${hours}h ${mins}m`;
  }

  // Update crying
  const cryCard = document.querySelector('.stat-card:nth-child(2) .stat-value');
  if (cryCard) {
    cryCard.textContent = `${stats.crying_episodes} eps`;
  }

  // Update movement
  const moveCard = document.querySelector('.stat-card:nth-child(3) .stat-value');
  if (moveCard) {
    moveCard.textContent = `${stats.wake_ups} wake-ups`;
  }

  // Update caregiver visits
  const adultCard = document.querySelector('.stat-card:nth-child(4) .stat-value');
  if (adultCard) {
    adultCard.textContent = `${stats.caregiver_visits} visits`;
  }
}

function updateTimeline(timelineItems) {
  const timeline = document.querySelector('.timeline');
  if (!timeline || !timelineItems) return;

  timeline.innerHTML = timelineItems
    .map(
      (item) => `
    <div class="t-item">
      <div class="t-dot c-${item.event_type}" style="background: var(--glow-${item.event_type});"></div>
      <div class="t-time">${escapeHtml(item.time)}</div>
      <div class="t-label">${escapeHtml(item.label)}</div>
      <div class="t-detail">${escapeHtml(item.detail)}</div>
      <span class="t-badge ${escapeHtml(item.badge_type)}">${escapeHtml(item.badge_type.replace('bg-', '').toUpperCase())}</span>
    </div>
  `
    )
    .join('');
}

function updateSummary(summary) {
  const summaryEl = document.querySelector('.summary-text');
  if (summaryEl && summary) {
    summaryEl.textContent = summary;
  }
}

function updateSleepScore(score) {
  const scoreEl = document.querySelector('.sleep-score');
  if (scoreEl && score !== undefined) {
    scoreEl.innerHTML = `${score}<span>/100</span>`;
  }

  const scoreBar = document.querySelector('.score-fill');
  if (scoreBar && score !== undefined) {
    scoreBar.style.width = `${score}%`;
  }
}

function scrollToResults() {
  const mainGrid = document.querySelector('.main-grid');
  if (mainGrid) {
    mainGrid.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
}

function showError(message) {
  // TODO: Show toast or modal with error
  console.error(message);
  alert(message);
}

function optionallyLoadLastAnalysis() {
  const savedVideoId = localStorage.getItem('cradle:lastVideoId');
  if (!savedVideoId) return;

  currentVideoId = savedVideoId;
  api.getUploadStatus(savedVideoId)
    .then((status) => {
      if (status.status === 'completed') {
        return showAnalysisResults();
      }
      if (status.status === 'processing' || status.status === 'queued') {
        showProcessingScreen();
        startPollingStatus();
      }
      return null;
    })
    .catch(() => localStorage.removeItem('cradle:lastVideoId'));
}

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

/**
 * API Client for Cradle AI Backend
 * Handles all communication with FastAPI server
 */

const API_BASE = process.env.REACT_APP_API_URL || 'http://localhost:8000';

class CradleAPI {
  constructor(baseURL = API_BASE) {
    this.baseURL = baseURL;
  }

  async request(endpoint, options = {}) {
    const url = `${this.baseURL}${endpoint}`;
    const headers = {
      ...options.headers,
    };

    try {
      const response = await fetch(url, {
        ...options,
        headers,
      });

      if (!response.ok) {
        const error = await response.json();
        throw new Error(error.detail || `HTTP ${response.status}`);
      }

      return await response.json();
    } catch (error) {
      console.error(`API Error [${endpoint}]:`, error);
      throw error;
    }
  }

  /**
   * Upload a video file for analysis
   */
  async uploadVideo(file) {
    const formData = new FormData();
    formData.append('file', file);

    return this.request('/api/upload', {
      method: 'POST',
      body: formData,
      headers: {}, // Let browser set multipart/form-data
    });
  }

  /**
   * Get upload/processing status
   */
  async getUploadStatus(videoId) {
    return this.request(`/api/upload/${videoId}/status`);
  }

  /**
   * Get completed analysis
   */
  async getAnalysis(videoId) {
    return this.request(`/api/analysis/${videoId}`);
  }

  /**
   * Get list of videos
   */
  async listVideos() {
    return this.request('/api/videos');
  }

  /**
   * Get alert rules
   */
  async getAlertRules() {
    return this.request('/api/alert-rules');
  }

  /**
   * Update alert rules
   */
  async updateAlertRules(rules) {
    return this.request('/api/alert-rules', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ rules }),
    });
  }

  /**
   * Health check
   */
  async healthCheck() {
    return this.request('/health');
  }
}

// Export singleton
const api = new CradleAPI();

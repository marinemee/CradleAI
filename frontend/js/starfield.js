/**
 * Starfield Animation - Shooting Stars
 * Generates random shooting stars across the night sky
 */

class StarfieldAnimator {
  constructor(skyElementId = 'sky') {
    this.sky = document.getElementById(skyElementId);
    this.reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    this.stars = [];
  }

  start() {
    if (this.reduceMotion) {
      console.log('Animations disabled (prefers-reduced-motion)');
      return;
    }

    this.scheduleNextShootingStar();
  }

  scheduleNextShootingStar() {
    const delay = 3500 + Math.random() * 6000; // 3.5s - 9.5s between stars
    setTimeout(() => {
      this.launchShootingStar();
      this.scheduleNextShootingStar();
    }, delay);
  }

  launchShootingStar() {
    if (!this.sky) return;

    const star = document.createElement('div');
    star.className = 'shooting-star';

    // Random position
    const top = Math.random() * 55 + 5; // 5% - 60% from top
    const left = Math.random() * 60 + 30; // 30% - 90% from left
    const duration = 1.1 + Math.random() * 0.8; // 1.1s - 1.9s

    star.style.top = top + '%';
    star.style.left = left + '%';
    star.style.animation = `shoot ${duration}s ease-out forwards`;

    this.sky.appendChild(star);

    // Clean up after animation
    setTimeout(() => {
      star.remove();
    }, duration * 1000 + 200);

    this.stars.push({ el: star, startTime: Date.now(), duration });
  }

  stop() {
    this.stars.forEach((s) => s.el.remove());
    this.stars = [];
  }
}

// Initialize on load
const starfield = new StarfieldAnimator('sky');
document.addEventListener('DOMContentLoaded', () => {
  starfield.start();
});

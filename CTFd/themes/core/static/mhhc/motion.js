// Keep motion preferences in sync across the briefing, play and admin screens.
const button = document.querySelector("[data-motion-toggle]");
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
const root = document.documentElement;
function applyMotion() {
  const paused = reduced.matches || localStorage.getItem("m0dul0-motion") === "paused";
  root.classList.toggle("motion-paused", paused);
  button.hidden = reduced.matches;
  button.textContent = paused ? "Play motion" : "Pause motion";
}
button.addEventListener("click", () => {
  localStorage.setItem("m0dul0-motion", root.classList.contains("motion-paused") ? "play" : "paused");
  applyMotion();
});
reduced.addEventListener("change", applyMotion);
applyMotion();

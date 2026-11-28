/**
 * Who gets the animation by default (design §9.11.1 rule 5): not a user who
 * asked the system for reduced motion, and not one who has only used the
 * keyboard so far. Both get the static chart and the event table, with the
 * animation one click away.
 */

let keyboard = false;
let pointer = false;

if (typeof document !== "undefined") {
  document.addEventListener("keydown", (e) => {
    if (e.key === "Tab") keyboard = true;
  }, true);
  for (const type of ["pointerdown", "mousedown", "touchstart"]) {
    document.addEventListener(type, () => {
      pointer = true;
    }, true);
  }
}

/** Tabbed through the page and never pointed at it. */
export function keyboardOnly(): boolean {
  return keyboard && !pointer;
}

export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
    : false;
}

/** For tests: forget the input seen so far. */
export function resetInputModality(): void {
  keyboard = false;
  pointer = false;
}

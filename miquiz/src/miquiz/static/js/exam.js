// miquiz exam page behaviour (design §6.5, §13): the timer, the save state,
// and the keyboard shortcuts. The page works without this file: every
// button submits the form, which saves before it moves on.
//
// - The timer counts down from the server's figure (data-remaining), which
//   every autosave refreshes, so the student's clock never matters. It turns
//   to warn at 5 minutes and bad at 1, is announced to screen readers only at
//   those two points, and at 0 the page reloads after the server's grace, so
//   the server grades the attempt and shows the result.
// - htmx saves each change; this file shows "Saving…", and on a failed save
//   shows "Not saved – retrying" and posts the form again a little later.
// - Keys 1–5 toggle statements A–E and ←/→ go to the previous/next question,
//   only while focus is inside the question (not in the header or a text
//   field), and the switch in the exam bar turns them off (WCAG 2.1.4).
(function () {
  "use strict";

  var exam = document.querySelector("[data-exam]");
  if (!exam) {
    return;
  }
  var GRACE_MS = 6000;
  var SHORTCUTS_KEY = "miquiz-shortcuts";

  // --- timer ---------------------------------------------------------------
  var timer = document.getElementById("timer");
  var announce = document.getElementById("timer-announce");
  var deadline = null;
  var announced = {};

  function setRemaining(seconds) {
    var n = parseInt(seconds, 10);
    if (!isNaN(n) && n >= 0) {
      deadline = Date.now() + n * 1000;
    }
  }

  function pad(n) {
    return n < 10 ? "0" + n : String(n);
  }

  function tick() {
    if (!timer || deadline === null) {
      return;
    }
    var left = Math.max(0, Math.round((deadline - Date.now()) / 1000));
    var h = Math.floor(left / 3600);
    var m = Math.floor((left % 3600) / 60);
    var s = left % 60;
    timer.textContent = (h ? h + ":" + pad(m) : String(m)) + ":" + pad(s);
    timer.classList.toggle("timer-warn", left <= 300 && left > 60);
    timer.classList.toggle("timer-bad", left <= 60);
    [300, 60].forEach(function (mark) {
      if (left <= mark && left > mark - 5 && !announced[mark] && announce) {
        announced[mark] = true;
        announce.textContent = mark / 60 + (mark === 60 ? " minute" : " minutes") + " left";
      }
    });
    if (left === 0) {
      deadline = null;
      setTimeout(function () {
        window.location.assign("/student/attempt/" + exam.getAttribute("data-exam"));
      }, GRACE_MS);
    }
  }

  if (timer) {
    setRemaining(timer.getAttribute("data-remaining"));
    tick();
    setInterval(tick, 1000);
  }

  // --- save state ----------------------------------------------------------
  var form = document.querySelector("form.exam-form");
  var retry = null;

  function saveState() {
    return document.getElementById("save-state");
  }

  document.body.addEventListener("htmx:beforeRequest", function () {
    var el = saveState();
    if (el) {
      el.textContent = "Saving…";
    }
  });

  document.body.addEventListener("htmx:afterSwap", function () {
    var el = saveState();
    if (el && el.hasAttribute("data-remaining")) {
      setRemaining(el.getAttribute("data-remaining"));
    }
  });

  function failed() {
    var el = saveState();
    if (el) {
      el.textContent = "Not saved – retrying";
      el.classList.add("save-failed");
    }
    if (form && !retry) {
      retry = setTimeout(function () {
        retry = null;
        form.dispatchEvent(new Event("change", { bubbles: true }));
      }, 3000);
    }
  }
  document.body.addEventListener("htmx:sendError", failed);
  document.body.addEventListener("htmx:responseError", failed);

  // Keep the current tile in step with the marks (the server has them).
  if (form) {
    form.addEventListener("change", function () {
      var tile = form.querySelector(".tile-current");
      if (!tile) {
        return;
      }
      var marked = form.querySelectorAll('input[name="s"]:checked').length > 0;
      var flag = form.querySelector('input[name="flag"]');
      tile.classList.toggle("tile-answered", marked);
      tile.classList.toggle("tile-flagged", !!(flag && flag.checked));
    });
  }

  // --- keyboard shortcuts ---------------------------------------------------
  var question = document.getElementById("question");
  var toggle = document.getElementById("shortcuts");
  var enabled = true;
  try {
    enabled = window.localStorage.getItem(SHORTCUTS_KEY) !== "off";
  } catch (e) {
    // storage blocked: shortcuts stay on for this page
  }
  if (toggle) {
    toggle.checked = enabled;
    toggle.addEventListener("change", function () {
      enabled = toggle.checked;
      try {
        window.localStorage.setItem(SHORTCUTS_KEY, enabled ? "on" : "off");
      } catch (e) {
        // not remembered, still applied
      }
    });
  }
  if (question) {
    question.focus({ preventScroll: true });
  }

  document.addEventListener("keydown", function (event) {
    if (!enabled || !question || event.altKey || event.ctrlKey || event.metaKey) {
      return;
    }
    var target = event.target;
    if (!target || !question.contains(target)) {
      return;
    }
    var tag = target.tagName;
    if (tag === "TEXTAREA" || (tag === "INPUT" && target.type === "text")) {
      return;
    }
    var boxes = question.querySelectorAll('input[name="s"]');
    var index = "12345".indexOf(event.key);
    if (index >= 0 && index < boxes.length) {
      boxes[index].click();
      event.preventDefault();
    } else if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
      var which = event.key === "ArrowRight" ? "next" : "prev";
      var button = document.querySelector('button[data-key="' + which + '"]');
      if (button && !button.disabled) {
        button.click();
        event.preventDefault();
      }
    }
  });
})();

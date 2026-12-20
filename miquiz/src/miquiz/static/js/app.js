// miquiz page behaviour: the Display menu and the header menus (design §13).
//
// Kept small on purpose. The saved choice for a signed-in user is sent by
// htmx (hx-post on the form); this file only applies a choice at once and
// remembers it in this browser, and opens and closes the menus. Nothing
// here needs the network, and every value is checked against a fixed list
// before it reaches an attribute.
(function () {
  "use strict";

  var root = document.documentElement;
  var CHOICES = {
    theme: {
      attr: "data-theme",
      key: "miquiz-theme",
      allowed: ["system", "light", "dark"]
    },
    font_size: {
      attr: "data-font-size",
      key: "miquiz-font-size",
      allowed: ["XS", "S", "M", "L", "XL", "XXL", "XXXL"]
    }
  };

  function choiceFor(name) {
    return Object.prototype.hasOwnProperty.call(CHOICES, name) ? CHOICES[name] : null;
  }

  function remember(key, value) {
    try {
      window.localStorage.setItem(key, value);
    } catch (e) {
      // Private mode or blocked storage: the page still changes, it just
      // will not be remembered by this browser.
    }
  }

  // Apply a choice the moment a radio is picked.
  document.addEventListener("change", function (event) {
    var input = event.target;
    if (!input || input.type !== "radio" || !input.checked) {
      return;
    }
    var choice = choiceFor(input.name);
    var inDisplayForm = input.form && input.form.classList.contains("display-form");
    if (!choice || !inDisplayForm || choice.allowed.indexOf(input.value) < 0) {
      return;
    }
    root.setAttribute(choice.attr, input.value);
    remember(choice.key, input.value);
  });

  // Make the radios show what the page is really using (the saved choice
  // may come from this browser rather than from the server).
  function syncRadios() {
    var radios = document.querySelectorAll('form.display-form input[type="radio"]');
    for (var i = 0; i < radios.length; i++) {
      var choice = choiceFor(radios[i].name);
      if (choice) {
        radios[i].checked = root.getAttribute(choice.attr) === radios[i].value;
      }
    }
  }

  function menus() {
    return document.querySelectorAll("details.menu");
  }

  function closeMenu(menu) {
    menu.open = false;
  }

  // One menu open at a time. "toggle" does not bubble, so listen while the
  // event is still travelling down.
  document.addEventListener(
    "toggle",
    function (event) {
      var opened = event.target;
      if (!opened || !opened.open) {
        return;
      }
      var all = menus();
      for (var i = 0; i < all.length; i++) {
        if (all[i] !== opened) {
          closeMenu(all[i]);
        }
      }
    },
    true
  );

  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") {
      return;
    }
    var all = menus();
    for (var i = 0; i < all.length; i++) {
      if (all[i].open) {
        closeMenu(all[i]);
        var summary = all[i].querySelector("summary");
        if (summary) {
          summary.focus();
        }
      }
    }
  });

  document.addEventListener("click", function (event) {
    var all = menus();
    for (var i = 0; i < all.length; i++) {
      if (all[i].open && !all[i].contains(event.target)) {
        closeMenu(all[i]);
      }
    }
  });

  // "Select all" box in a list's header: ticks every row box of its form.
  document.addEventListener("change", function (event) {
    var box = event.target;
    if (!box || box.type !== "checkbox" || !box.hasAttribute("data-select-all") || !box.form) {
      return;
    }
    var rows = box.form.querySelectorAll('input[type="checkbox"][name="ids"]');
    for (var i = 0; i < rows.length; i++) {
      rows[i].checked = box.checked;
    }
  });

  var bankAnswers = document.querySelector("[data-bank-answers]");
  var bankPassphrase = document.querySelector("[data-bank-passphrase]");
  if (bankAnswers && bankPassphrase) {
    var passphraseInput = bankPassphrase.querySelector("input");
    var syncPassphrase = function () {
      var encrypted = bankAnswers.value.toLowerCase().endsWith(".gpg");
      bankPassphrase.hidden = !encrypted;
      passphraseInput.required = encrypted;
      if (!encrypted) {
        passphraseInput.value = "";
      }
    };
    bankAnswers.addEventListener("change", syncPassphrase);
    syncPassphrase();
  }

  // Print buttons on reports and certificates (no inline handlers: CSP).
  document.addEventListener("click", function (event) {
    var button = event.target && event.target.closest
      ? event.target.closest("[data-print], [data-print-pdf]")
      : null;
    if (button) {
      window.print();
    }
  });

  syncRadios();
})();

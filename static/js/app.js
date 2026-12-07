/* Small progressive enhancements. Every page also works without JavaScript. */
(function () {
  "use strict";

  // Installable app (Android, iOS, desktop): register the service worker.
  if ("serviceWorker" in navigator && window.isSecureContext) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register(document.documentElement.getAttribute("data-sw") || "/sw.js").catch(function () {});
    });
  }

  function parseAmount(value) {
    var n = parseFloat(String(value || "").replace(/,/g, ""));
    return isNaN(n) ? 0 : n;
  }

  function fmt(n) {
    var sign = n < 0 ? "-" : "";
    return sign + Math.abs(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  window.appFormat = fmt;
  window.appParse = parseAmount;

  // Public demo: one-click sign in.
  document.querySelectorAll("[data-demo-login]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var form = document.getElementById("id_username").form;
      form.elements.username.value = btn.getAttribute("data-demo-login");
      form.elements.password.value = btn.getAttribute("data-demo-password");
      form.submit();
    });
  });

  // Sidebar on small screens
  document.querySelectorAll("[data-toggle-sidebar]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      document.getElementById("sidebar").classList.toggle("show");
    });
  });

  // Wide tables scroll sideways inside their own box, so the page itself always fits the phone.
  document.querySelectorAll("main table").forEach(function (table) {
    for (var el = table.parentElement; el && el !== document.body; el = el.parentElement) {
      var overflow = getComputedStyle(el).overflowX;
      if (overflow === "auto" || overflow === "scroll" || overflow === "hidden") return;
    }
    var box = document.createElement("div");
    box.className = "table-responsive";
    table.parentNode.insertBefore(box, table);
    box.appendChild(table);
  });

  // Show/hide password: every password box gets an eye button. Passwords stay hidden while typing,
  // and hidden again when the form is sent, unless someone taps the eye to check what they typed.
  document.querySelectorAll('input[type="password"]').forEach(function (input) {
    if (input.closest(".pw-field") || input.hasAttribute("data-no-reveal")) return;
    var box = document.createElement("div");
    box.className = "pw-field";
    input.parentNode.insertBefore(box, input);
    box.appendChild(input);
    var eye = document.createElement("button");
    eye.type = "button";
    eye.className = "pw-toggle";
    function show(visible) {
      input.type = visible ? "text" : "password";
      eye.setAttribute("aria-pressed", String(visible));
      eye.setAttribute("aria-label", visible ? "Hide password" : "Show password");
      eye.title = visible ? "Hide password" : "Show password";
      eye.innerHTML = visible ? '<i class="bi bi-eye-slash" aria-hidden="true"></i>' : '<i class="bi bi-eye" aria-hidden="true"></i>';
    }
    show(false);
    eye.addEventListener("click", function () {
      var start = input.selectionStart, end = input.selectionEnd;
      show(input.type === "password");
      input.focus({ preventScroll: true });
      try { input.setSelectionRange(start, end); } catch (e) {}
    });
    box.appendChild(eye);
    if (input.form) input.form.addEventListener("submit", function () { show(false); });
  });

  // Dark mode toggle
  document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var root = document.documentElement;
      var next = root.getAttribute("data-bs-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-bs-theme", next);
      try { localStorage.setItem("theme", next); } catch (e) {}
      document.dispatchEvent(new CustomEvent("themechange"));
    });
  });

  // Copy-to-clipboard buttons
  document.querySelectorAll("[data-copy]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var input = document.querySelector(btn.getAttribute("data-copy"));
      if (!input) return;
      input.select();
      var done = function () { btn.innerHTML = '<i class="bi bi-check2"></i>'; setTimeout(function () { btn.innerHTML = '<i class="bi bi-clipboard"></i>'; }, 1500); };
      if (navigator.clipboard) navigator.clipboard.writeText(input.value).then(done, function () { document.execCommand("copy"); done(); });
      else { document.execCommand("copy"); done(); }
    });
  });

  // Bank linking: show the Paybill fields only for the M-Pesa method
  var mpesaOnly = document.querySelector("[data-mpesa-only]");
  if (mpesaOnly) {
    var radios = document.querySelectorAll('input[name="method"]');
    var sync = function () {
      var picked = document.querySelector('input[name="method"]:checked');
      mpesaOnly.hidden = !picked || picked.value !== "mpesa";
    };
    radios.forEach(function (r) { r.addEventListener("change", sync); });
    sync();
  }

  // Bank feed: gift vs other income, and the full giver list on demand
  document.querySelectorAll("[data-kind]").forEach(function (sel) {
    var form = sel.closest("form");
    var sync = function () { form.querySelectorAll("[data-gift-only]").forEach(function (el) { el.hidden = sel.value !== "gift"; }); };
    sel.addEventListener("change", sync);
    sync();
  });
  var donorTemplate = document.getElementById("donor-options");
  document.querySelectorAll("[data-donor-select]").forEach(function (sel) {
    var fill = function () {
      if (!donorTemplate || sel.dataset.filled) return;
      var chosen = sel.value;
      Array.prototype.forEach.call(donorTemplate.content.children, function (opt) {
        if (opt.value !== chosen) sel.appendChild(opt.cloneNode(true));
      });
      sel.dataset.filled = "1";
    };
    sel.addEventListener("focus", fill);
    sel.addEventListener("pointerdown", fill);
  });

  // Long-running forms: show progress and prevent double submits
  document.querySelectorAll("form[data-busy-text]").forEach(function (form) {
    form.addEventListener("submit", function () {
      var btn = form.querySelector("button:not([type=button])");
      if (!btn) return;
      setTimeout(function () { btn.disabled = true; btn.innerHTML = '<span class="spinner-border spinner-border-sm"></span> ' + form.getAttribute("data-busy-text"); }, 0);
    });
  });

  // Print buttons
  document.querySelectorAll("[data-print]").forEach(function (btn) {
    btn.addEventListener("click", function () { window.print(); });
  });

  // Confirmation prompts on destructive actions
  document.addEventListener("submit", function (e) {
    var msg = e.target.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  // Clickable table rows
  document.querySelectorAll("tr[data-href]").forEach(function (row) {
    row.classList.add("row-link");
    row.addEventListener("click", function (e) {
      if (e.target.closest("a, button, input, select, label, form")) return;
      window.location = row.getAttribute("data-href");
    });
  });

  // Auto-submit filter selects
  document.querySelectorAll("[data-autosubmit]").forEach(function (el) {
    el.addEventListener("change", function () { el.form.submit(); });
  });

  // Choosing a preset period clears any custom dates
  document.querySelectorAll("select[data-period-select]").forEach(function (sel) {
    sel.addEventListener("change", function () {
      sel.form.querySelectorAll("input[name=start], input[name=end]").forEach(function (i) { i.value = ""; });
      sel.form.submit();
    });
  });

  // ---- Formsets: add / remove rows ------------------------------------
  document.querySelectorAll("[data-formset]").forEach(function (container) {
    var prefix = container.getAttribute("data-formset");
    var totalInput = document.getElementById("id_" + prefix + "-TOTAL_FORMS");
    var template = container.querySelector("template");
    var body = container.querySelector("[data-formset-body]");
    var addBtn = container.querySelector("[data-formset-add]");

    function bindRow(row) {
      var del = row.querySelector("[data-formset-remove]");
      if (del) {
        del.addEventListener("click", function () {
          var checkbox = row.querySelector("input[name$='-DELETE']");
          if (checkbox) {
            checkbox.checked = true;
            row.classList.add("is-deleted");
          } else {
            row.remove();
          }
          container.dispatchEvent(new Event("input", { bubbles: true }));
        });
      }
    }

    body.querySelectorAll("[data-formset-row]").forEach(bindRow);

    if (addBtn && template && totalInput) {
      addBtn.addEventListener("click", function () {
        var index = parseInt(totalInput.value, 10);
        var html = template.innerHTML.replace(/__prefix__/g, String(index));
        var tmp = document.createElement("tbody");
        tmp.innerHTML = html.trim();
        var row = tmp.firstElementChild;
        // Copy fund / account selections from the previous visible row for faster entry
        var rows = body.querySelectorAll("[data-formset-row]:not(.is-deleted)");
        var last = rows[rows.length - 1];
        if (last) {
          row.querySelectorAll("select[data-sticky]").forEach(function (sel) {
            var name = sel.name.replace(/-\d+-/, "-");
            last.querySelectorAll("select").forEach(function (prev) {
              if (prev.name.replace(/-\d+-/, "-") === name) sel.value = prev.value;
            });
          });
        }
        body.appendChild(row);
        totalInput.value = index + 1;
        bindRow(row);
        var first = row.querySelector("select, input:not([type=hidden])");
        if (first) first.focus();
      });
    }
  });

  // ---- Live totals for line-item tables ---------------------------------
  document.querySelectorAll("[data-line-totals]").forEach(function (table) {
    function recalc() {
      var debit = 0, credit = 0, amount = 0;
      table.querySelectorAll("[data-formset-row]:not(.is-deleted)").forEach(function (row) {
        row.querySelectorAll("input[data-col='debit']").forEach(function (i) { debit += parseAmount(i.value); });
        row.querySelectorAll("input[data-col='credit']").forEach(function (i) { credit += parseAmount(i.value); });
        row.querySelectorAll("input[data-col='amount']").forEach(function (i) { amount += parseAmount(i.value); });
      });
      var set = function (sel, v) { table.querySelectorAll(sel).forEach(function (el) { el.textContent = fmt(v); }); };
      set("[data-total='debit']", debit);
      set("[data-total='credit']", credit);
      set("[data-total='amount']", amount);
      var diff = Math.round((debit - credit) * 100) / 100;
      table.querySelectorAll("[data-total='difference']").forEach(function (el) {
        el.textContent = diff === 0 ? "Balanced" : "Out of balance by " + fmt(Math.abs(diff));
        el.className = diff === 0 ? "badge text-bg-success" : "badge text-bg-danger";
      });
    }
    table.addEventListener("input", recalc);
    table.addEventListener("change", recalc);
    recalc();
  });

  // ---- Budget grid -------------------------------------------------------
  document.querySelectorAll("[data-budget-grid]").forEach(function (grid) {
    function rowTotal(row) {
      var t = 0;
      row.querySelectorAll("input[data-month]").forEach(function (i) { t += parseAmount(i.value); });
      var annual = row.querySelector("input[data-annual]");
      if (annual && document.activeElement !== annual) annual.value = t ? t.toFixed(2) : "";
      return t;
    }
    function totals() {
      var sections = {};
      grid.querySelectorAll("tr[data-row]").forEach(function (row) {
        var type = row.getAttribute("data-type");
        sections[type] = sections[type] || { months: new Array(12).fill(0), total: 0 };
        row.querySelectorAll("input[data-month]").forEach(function (i) {
          sections[type].months[parseInt(i.getAttribute("data-month"), 10)] += parseAmount(i.value);
        });
        sections[type].total += rowTotal(row);
      });
      Object.keys(sections).forEach(function (type) {
        var s = sections[type];
        grid.querySelectorAll("[data-sum='" + type + "']").forEach(function (cell) {
          var m = cell.getAttribute("data-m");
          cell.textContent = fmt(m === "total" ? s.total : s.months[parseInt(m, 10)]);
        });
      });
      var inc = sections.income || { months: new Array(12).fill(0), total: 0 };
      var exp = sections.expense || { months: new Array(12).fill(0), total: 0 };
      grid.querySelectorAll("[data-sum='net']").forEach(function (cell) {
        var m = cell.getAttribute("data-m");
        var v = m === "total" ? inc.total - exp.total : inc.months[+m] - exp.months[+m];
        cell.textContent = fmt(v);
        cell.classList.toggle("text-negative", v < 0);
      });
    }
    grid.addEventListener("input", function (e) {
      if (e.target.hasAttribute("data-annual")) {
        var row = e.target.closest("tr");
        var annual = parseAmount(e.target.value);
        var cents = Math.round(annual * 100);
        var base = Math.floor(cents / 12);
        var extra = cents - base * 12;
        row.querySelectorAll("input[data-month]").forEach(function (i, idx) {
          var v = base + (idx < extra ? 1 : 0);
          i.value = cents ? (v / 100).toFixed(2) : "";
        });
      }
      totals();
    });
    totals();
  });

  // ---- Bank reconciliation -----------------------------------------------
  document.querySelectorAll("[data-reconcile]").forEach(function (form) {
    var begin = parseAmount(form.getAttribute("data-beginning"));
    var statement = parseAmount(form.getAttribute("data-statement"));
    function recalc() {
      var cleared = 0, deposits = 0, payments = 0, nDep = 0, nPay = 0;
      form.querySelectorAll("input[data-amount]").forEach(function (cb) {
        if (!cb.checked) return;
        var a = parseAmount(cb.getAttribute("data-amount"));
        cleared += a;
        if (a >= 0) { deposits += a; nDep++; } else { payments += a; nPay++; }
      });
      var clearedBalance = Math.round((begin + cleared) * 100) / 100;
      var diff = Math.round((statement - clearedBalance) * 100) / 100;
      var set = function (key, v) { form.querySelectorAll("[data-out='" + key + "']").forEach(function (el) { el.textContent = v; }); };
      set("deposits", fmt(deposits) + " (" + nDep + ")");
      set("payments", fmt(-payments) + " (" + nPay + ")");
      set("cleared", fmt(clearedBalance));
      set("difference", fmt(diff));
      form.querySelectorAll("[data-out='difference']").forEach(function (el) {
        el.classList.toggle("text-negative", diff !== 0);
        el.classList.toggle("text-positive", diff === 0);
      });
      form.querySelectorAll("[data-finish]").forEach(function (b) { b.disabled = diff !== 0; });
    }
    form.addEventListener("change", recalc);
    form.querySelectorAll("[data-check-all]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var kind = btn.getAttribute("data-check-all");
        form.querySelectorAll("input[data-amount]").forEach(function (cb) {
          var a = parseAmount(cb.getAttribute("data-amount"));
          if (kind === "all" || (kind === "in" && a >= 0) || (kind === "out" && a < 0) || (kind === "feed" && cb.hasAttribute("data-feed"))) cb.checked = true;
          if (kind === "none") cb.checked = false;
        });
        recalc();
      });
    });
    recalc();
  });

  // ---- Envelope number lookup on contribution entry -----------------------
  document.querySelectorAll("[data-envelope-lookup]").forEach(function (input) {
    var select = document.getElementById(input.getAttribute("data-envelope-lookup"));
    if (!select) return;
    input.addEventListener("change", function () {
      var env = input.value.trim();
      if (!env) return;
      var found = select.querySelector("option[data-envelope='" + env.replace(/'/g, "") + "']");
      if (found) {
        select.value = found.value;
        input.classList.remove("is-invalid");
        select.dispatchEvent(new Event("change"));
      } else {
        input.classList.add("is-invalid");
      }
    });
  });

  // ---- Phone app: links to other websites open in the phone's own apps ----
  // (Google Meet, Google Maps, calendars.) The Android app does this through EcclesiaLinks; the
  // iPhone app already opens links that open a new window in Safari or the matching app.
  if (window.EcclesiaLinks && window.EcclesiaLinks.open) {
    document.addEventListener("click", function (event) {
      var link = event.target.closest && event.target.closest("a[data-external], a[target='_blank']");
      if (!link || event.defaultPrevented || !/^https?:/i.test(link.href)) return;
      event.preventDefault();
      window.EcclesiaLinks.open(link.href);
    });
  }

  // Pre-select a fund's default income category when the fund changes
  document.querySelectorAll("select[data-fund-defaults]").forEach(function (fundSelect) {
    var map = JSON.parse(fundSelect.getAttribute("data-fund-defaults") || "{}");
    var target = document.getElementById(fundSelect.getAttribute("data-category-target"));
    fundSelect.addEventListener("change", function () {
      if (target && map[fundSelect.value]) target.value = map[fundSelect.value];
    });
  });
})();

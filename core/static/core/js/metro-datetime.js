(function () {
  if (window.__mcDateTimeInit) return;
  window.__mcDateTimeInit = true;

  const MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
  ];
  const DAYS = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];

  function pad(n) {
    return String(n).padStart(2, "0");
  }

  function formatDisplay(dt) {
    let h = dt.getHours();
    const ampm = h >= 12 ? "PM" : "AM";
    h = h % 12 || 12;
    return `${pad(dt.getDate())}/${pad(dt.getMonth() + 1)}/${dt.getFullYear()}  ${pad(h)}:${pad(dt.getMinutes())} ${ampm}`;
  }

  function formatValue(dt) {
    return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}T${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
  }

  function parseValue(val) {
    if (!val) return null;
    const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(val.trim());
    if (!m) return null;
    return new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], 0, 0);
  }

  function startOfDay(d) {
    return new Date(d.getFullYear(), d.getMonth(), d.getDate());
  }

  function sameDay(a, b) {
    return (
      a.getFullYear() === b.getFullYear() &&
      a.getMonth() === b.getMonth() &&
      a.getDate() === b.getDate()
    );
  }

  let activePopover = null;
  let activeBackdrop = null;

  function closePopover() {
    if (activePopover) {
      activePopover.remove();
      activePopover = null;
    }
    if (activeBackdrop) {
      activeBackdrop.remove();
      activeBackdrop = null;
    }
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closePopover();
  });

  function enhanceInput(input) {
    if (input.dataset.mcEnhanced) return;
    input.dataset.mcEnhanced = "1";

    const hasMin = Boolean(input.getAttribute("min"));
    const blockPast = hasMin || input.name === "due_date" || input.name === "start_time";

    let selected = parseValue(input.value);
    if (!selected) {
      selected = new Date(Date.now() + 3 * 24 * 60 * 60 * 1000);
      selected.setSeconds(0, 0);
      input.value = formatValue(selected);
    }

    input.type = "hidden";

    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "form-control mc-dt-trigger";
    trigger.setAttribute("aria-label", "Choose date and time");
    trigger.innerHTML = `
      <span class="mc-dt-text">${formatDisplay(selected)}</span>
      <svg class="mc-dt-icon" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
        <rect x="3" y="4" width="18" height="18" rx="3"/>
        <path d="M16 2v4M8 2v4M3 10h18"/>
      </svg>
    `;
    input.insertAdjacentElement("afterend", trigger);

    function syncLabel() {
      trigger.querySelector(".mc-dt-text").textContent = formatDisplay(selected);
      input.value = formatValue(selected);
      input.dispatchEvent(new Event("change", { bubbles: true }));
    }

    function openPopover() {
      closePopover();
      const now = new Date();
      const today = startOfDay(now);
      let viewYear = selected.getFullYear();
      let viewMonth = selected.getMonth();

      const backdrop = document.createElement("div");
      backdrop.className = "mc-dt-backdrop";
      backdrop.addEventListener("click", closePopover);

      const pop = document.createElement("div");
      pop.className = "mc-dt-popover";
      pop.setAttribute("role", "dialog");
      pop.setAttribute("aria-label", "Date and time picker");

      function enforceFuture() {
        if (!blockPast) return false;
        const freshNow = new Date();
        const minValid = new Date(freshNow.getTime() + 60 * 1000);
        if (selected.getTime() < minValid.getTime()) {
          selected.setHours(minValid.getHours(), minValid.getMinutes(), 0, 0);
          if (selected.getTime() < minValid.getTime()) {
            selected = new Date(minValid.getTime());
            selected.setSeconds(0, 0);
          }
          return true;
        }
        return false;
      }

      function positionPopover() {
        if (window.innerWidth <= 600) {
          pop.style.left = "";
          pop.style.top = "";
          return;
        }
        const rect = trigger.getBoundingClientRect();
        const popW = pop.offsetWidth || 308;
        const popH = pop.offsetHeight || 390;
        let left = rect.left;
        if (left + popW > window.innerWidth - 12) {
          left = window.innerWidth - popW - 12;
        }
        if (left < 12) left = 12;
        let top = rect.bottom + 8;
        if (top + popH > window.innerHeight - 12 && rect.top - popH - 8 >= 12) {
          top = rect.top - popH - 8;
        }
        pop.style.left = `${left}px`;
        pop.style.top = `${top}px`;
      }

      function render() {
        const currentYear = today.getFullYear();
        const currentMonth = today.getMonth();
        const canPrev = !blockPast || viewYear > currentYear || (viewYear === currentYear && viewMonth > currentMonth);

        const firstDay = new Date(viewYear, viewMonth, 1).getDay();
        const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate();

        let cellsHtml = "";
        for (let i = 0; i < firstDay; i++) {
          cellsHtml += `<span class="mc-dt-day is-empty"></span>`;
        }
        for (let d = 1; d <= daysInMonth; d++) {
          const cellDate = new Date(viewYear, viewMonth, d);
          const isPast = blockPast && cellDate < today;
          const isToday = sameDay(cellDate, today);
          const isSelected = sameDay(cellDate, selected);
          cellsHtml += `<button type="button" class="mc-dt-day${isToday ? " is-today" : ""}${isSelected ? " is-selected" : ""}" data-day="${d}"${isPast ? " disabled" : ""}>${d}</button>`;
        }

        const hour24 = selected.getHours();
        const isPM = hour24 >= 12;
        const hour12 = hour24 % 12 || 12;
        const minute = selected.getMinutes();

        let hourOpts = "";
        for (let h = 1; h <= 12; h++) {
          hourOpts += `<option value="${h}"${h === hour12 ? " selected" : ""}>${pad(h)}</option>`;
        }
        let minOpts = "";
        for (let m = 0; m < 60; m++) {
          minOpts += `<option value="${m}"${m === minute ? " selected" : ""}>${pad(m)}</option>`;
        }

        const nowCheck = new Date();
        const isPastTime = blockPast && selected.getTime() <= nowCheck.getTime();

        pop.innerHTML = `
          <div class="mc-dt-head">
            <button type="button" class="mc-dt-nav" data-nav="-1"${canPrev ? "" : " disabled"} aria-label="Previous month">&lsaquo;</button>
            <strong class="mc-dt-month">${MONTHS[viewMonth]} ${viewYear}</strong>
            <button type="button" class="mc-dt-nav" data-nav="1" aria-label="Next month">&rsaquo;</button>
          </div>
          <div class="mc-dt-presets">
            <button type="button" class="mc-dt-preset" data-add="1">Tomorrow</button>
            <button type="button" class="mc-dt-preset" data-add="3">+3 days</button>
            <button type="button" class="mc-dt-preset" data-add="7">+7 days</button>
          </div>
          <div class="mc-dt-weekdays">
            ${DAYS.map((d) => `<span>${d}</span>`).join("")}
          </div>
          <div class="mc-dt-grid">${cellsHtml}</div>
          <div class="mc-dt-time">
            <span class="mc-dt-time-label">Time</span>
            <div class="mc-dt-time-controls">
              <select class="mc-dt-select" data-part="hour" aria-label="Hour">${hourOpts}</select>
              <span class="mc-dt-colon">:</span>
              <select class="mc-dt-select" data-part="min" aria-label="Minute">${minOpts}</select>
              <div class="mc-dt-ampm">
                <button type="button" class="mc-dt-ampm-btn${!isPM ? " is-active" : ""}" data-ampm="AM">AM</button>
                <button type="button" class="mc-dt-ampm-btn${isPM ? " is-active" : ""}" data-ampm="PM">PM</button>
              </div>
            </div>
          </div>
          ${isPastTime ? `<div class="mc-dt-warn">Pick a future time (auto-adjusts on Done).</div>` : ""}
          <div class="mc-dt-foot">
            <span class="mc-dt-preview">${formatDisplay(selected)}</span>
            <button type="button" class="btn btn-sm hub-primary-button mc-dt-done">Done</button>
          </div>
        `;

        pop.querySelectorAll("[data-nav]").forEach((btn) => {
          btn.addEventListener("click", () => {
            const delta = Number(btn.dataset.nav);
            viewMonth += delta;
            if (viewMonth < 0) {
              viewMonth = 11;
              viewYear -= 1;
            } else if (viewMonth > 11) {
              viewMonth = 0;
              viewYear += 1;
            }
            render();
          });
        });

        pop.querySelectorAll("[data-add]").forEach((btn) => {
          btn.addEventListener("click", () => {
            const next = new Date();
            next.setDate(next.getDate() + Number(btn.dataset.add));
            next.setHours(selected.getHours(), selected.getMinutes(), 0, 0);
            selected = next;
            viewYear = selected.getFullYear();
            viewMonth = selected.getMonth();
            syncLabel();
            render();
          });
        });

        pop.querySelectorAll(".mc-dt-day[data-day]").forEach((btn) => {
          btn.addEventListener("click", () => {
            selected = new Date(
              viewYear,
              viewMonth,
              Number(btn.dataset.day),
              selected.getHours(),
              selected.getMinutes(),
              0,
              0
            );
            syncLabel();
            render();
          });
        });

        pop.querySelector('[data-part="hour"]').addEventListener("change", (e) => {
          let h12 = Number(e.target.value);
          const pm = selected.getHours() >= 12;
          selected.setHours(pm ? (h12 % 12) + 12 : h12 % 12);
          syncLabel();
          render();
        });

        pop.querySelector('[data-part="min"]').addEventListener("change", (e) => {
          selected.setMinutes(Number(e.target.value));
          syncLabel();
          render();
        });

        pop.querySelectorAll("[data-ampm]").forEach((btn) => {
          btn.addEventListener("click", () => {
            const wantPM = btn.dataset.ampm === "PM";
            const h = selected.getHours();
            if (wantPM && h < 12) selected.setHours(h + 12);
            if (!wantPM && h >= 12) selected.setHours(h - 12);
            syncLabel();
            render();
          });
        });

        pop.querySelector(".mc-dt-done").addEventListener("click", () => {
          enforceFuture();
          syncLabel();
          closePopover();
        });

        positionPopover();
      }

      document.body.appendChild(backdrop);
      document.body.appendChild(pop);
      activeBackdrop = backdrop;
      activePopover = pop;
      render();
    }

    trigger.addEventListener("click", openPopover);
  }

  function init() {
    document.querySelectorAll('input[type="datetime-local"]').forEach(enhanceInput);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();

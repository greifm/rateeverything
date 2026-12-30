(function () {
  "use strict";

  var narrowQuery = window.matchMedia("(max-width: 760px)");

  function syncViewport() {
    document.documentElement.dataset.viewport = narrowQuery.matches
      ? "mobile"
      : "desktop";
  }

  function setupConfirmations() {
    document.querySelectorAll("form[data-confirm]").forEach(function (form) {
      form.addEventListener("submit", function (event) {
        if (!window.confirm(form.getAttribute("data-confirm"))) {
          event.preventDefault();
          event.stopImmediatePropagation();
        }
      });
    });
  }

  function headingForTable(table) {
    var container = table.closest("section, .panel, .card, .overall-card");
    if (container) {
      var heading = container.querySelector("h2, h3");
      if (heading) {
        var headingText = heading.textContent.replace(/\s+/g, " ").trim();
        if (headingText) return headingText;
      }
    }
    var caption = table.querySelector("caption");
    if (caption) {
      var captionText = caption.textContent.replace(/\s+/g, " ").trim();
      if (captionText) return captionText;
    }
    return "Scrollable data table";
  }

  function wrapTables() {
    var scrollRegions = [];
    document.querySelectorAll("table.table").forEach(function (table) {
      if (table.parentElement.classList.contains("table-scroll")) return;
      var wrapper = document.createElement("div");
      wrapper.className = "table-scroll";
      wrapper.dataset.tableLabel = headingForTable(table);
      table.parentNode.insertBefore(wrapper, table);
      wrapper.appendChild(table);
      scrollRegions.push(wrapper);
    });
    return scrollRegions;
  }

  function syncScrollRegions(regions) {
    regions.forEach(function (wrapper) {
      var table = wrapper.querySelector("table");
      if (!table) return;
      var scrollable = table.scrollWidth > wrapper.clientWidth + 1;
      wrapper.classList.toggle("is-scrollable", scrollable);
      if (scrollable) {
        wrapper.setAttribute("role", "region");
        wrapper.setAttribute("aria-label", wrapper.dataset.tableLabel);
        wrapper.setAttribute("tabindex", "0");
      } else {
        wrapper.removeAttribute("role");
        wrapper.removeAttribute("aria-label");
        wrapper.removeAttribute("tabindex");
      }
    });
  }

  function setupResponsiveTables() {
    var regions = wrapTables();
    var scheduled = false;
    function refresh() {
      if (scheduled) return;
      scheduled = true;
      window.requestAnimationFrame(function () {
        scheduled = false;
        syncScrollRegions(regions);
      });
    }
    syncScrollRegions(regions);
    window.addEventListener("resize", refresh);
    window.addEventListener("load", refresh);
  }

  function setupViewportTracking() {
    syncViewport();
    if (narrowQuery.addEventListener) {
      narrowQuery.addEventListener("change", syncViewport);
    } else if (narrowQuery.addListener) {
      narrowQuery.addListener(syncViewport);
    }
  }

  setupConfirmations();
  setupResponsiveTables();
  setupViewportTracking();
})();

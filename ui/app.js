(function () {
  "use strict";

  const canvas = document.getElementById("vdi-canvas");
  const themeSelect = document.getElementById("theme-select");
  const fileInput = document.getElementById("vdi-file-input");
  const statusEl = document.getElementById("meta-status");
  const hashEl = document.getElementById("meta-hash");

  let activeFrame = {
    vdi_sha384: "embedded-preview",
    ops: [
      { op: 1, sub: 0, c: 1, st: 1, pts: [], in: [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0], txt: "vdi01:" },
      { op: 3, sub: 0, c: 0, st: 1, pts: [] },
      { op: 6, sub: 0, c: 5, st: 1, pts: [800, 800, 31967, 800, 31967, 31967, 800, 31967, 800, 800] },
      { op: 8, sub: 0, c: 1, st: 1, pts: [1600, 29500], in: [2, 0], txt: "MPM-FRONTIER 15-BIT INTEGER VDI INSPECTOR" },
      { op: 8, sub: 0, c: 7, st: 1, pts: [1600, 25000], in: [1, 0], txt: "Run: mpm-frontier render-vdi --out trace.json, then load trace.json above." },
      { op: 4, sub: 0, c: 1, st: 1, pts: [] },
    ],
  };

  function redraw() {
    const theme = themeSelect.value;
    const res = window.MpmFrontierVdi.renderVdiDisplayList(canvas, activeFrame.ops || [], theme);
    statusEl.textContent = "Rendered " + res.drawn + " integer VDI ops (" + theme + ")";
    hashEl.textContent = "VDI SHA-384: " + String(activeFrame.vdi_sha384 || "unknown").slice(0, 32);
  }

  themeSelect.addEventListener("change", redraw);

  fileInput.addEventListener("change", function (ev) {
    const file = ev.target.files && ev.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = function () {
      try {
        const parsed = JSON.parse(String(reader.result || "{}"));
        if (!Array.isArray(parsed.ops)) {
          throw new Error("Missing ops array");
        }
        activeFrame = parsed;
        redraw();
      } catch (err) {
        statusEl.textContent = "Invalid VDI JSON: " + err.message;
      }
    };
    reader.readAsText(file);
  });

  redraw();
})();

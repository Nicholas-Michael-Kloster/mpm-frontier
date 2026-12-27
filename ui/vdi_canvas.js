/* Clean-room 15-bit integer GSX / GEM VDI (0..32767 NDC) Canvas 2D rasterizer.
 * Opcode-compatible with mpm_core.vdi_ndc and kildall_core.vdi_ndc.
 * Zero external CDNs, zero <ellipse>, strict integer NDC bounds.
 */
(function (global) {
  "use strict";

  const NDC_MAX = 32767;
  const OP_V_OPNWK = 0x01;
  const OP_V_CLSWK = 0x02;
  const OP_V_CLRWK = 0x03;
  const OP_V_UPDWK = 0x04;
  const OP_V_PLINE = 0x06;
  const OP_V_PMARKER = 0x07;
  const OP_V_GTEXT = 0x08;
  const OP_V_FILLAREA = 0x09;
  const OP_V_GDP = 0x0b;
  const OP_VS_CLIP = 0x81;

  const GDP_BAR = 1;
  const GDP_ARC = 2;
  const GDP_CIRCLE = 4;

  const PALETTES = {
    gem3: {
      0: "#0B0B0D",
      1: "#38BDF8",
      2: "#F472B6",
      3: "#FBBF24",
      4: "#FB7185",
      5: "#64748B",
      6: "#22D3EE",
      7: "#F1F5F9",
    },
    sm124: {
      0: "#F7F7F5",
      1: "#111111",
      2: "#222222",
      3: "#444444",
      4: "#000000",
      5: "#666666",
      6: "#333333",
      7: "#111111",
    },
    phosphor: {
      0: "#050B07",
      1: "#4BFF8B",
      2: "#38BDF8",
      3: "#F59E0B",
      4: "#FB7185",
      5: "#3A6B4C",
      6: "#2DD4BF",
      7: "#D1FAE5",
    },
  };

  function applyLineStyle(ctx, style) {
    if (style === 2) {
      ctx.setLineDash([7, 5]);
    } else if (style === 3) {
      ctx.setLineDash([2, 4]);
    } else {
      ctx.setLineDash([]);
    }
  }

  function renderVdiDisplayList(canvas, ops, theme) {
    if (!canvas || !Array.isArray(ops)) {
      return { drawn: 0 };
    }
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    const pal = PALETTES[theme] || PALETTES.gem3;
    const sx = w / NDC_MAX;
    const sy = h / NDC_MAX;
    const scaleMin = Math.min(sx, sy);
    const nx = (x) => x * sx;
    const ny = (y) => h - y * sy;

    let clipActive = false;
    let drawn = 0;

    ctx.save();
    ctx.lineCap = "square";
    ctx.lineJoin = "miter";

    for (let i = 0; i < ops.length; i++) {
      const rec = ops[i];
      const op = rec.op;
      const pts = rec.pts || [];
      const intin = rec.in || [];
      const color = pal[rec.c !== undefined ? rec.c : 1] || pal[1];
      const style = rec.st || 1;

      if (op === OP_V_OPNWK || op === OP_V_CLSWK || op === OP_V_UPDWK) {
        continue;
      }
      if (op === OP_V_CLRWK) {
        if (clipActive) {
          ctx.restore();
          clipActive = false;
        }
        ctx.fillStyle = pal[0];
        ctx.fillRect(0, 0, w, h);
        drawn++;
      } else if (op === OP_VS_CLIP) {
        if (clipActive) {
          ctx.restore();
          clipActive = false;
        }
        if (intin[0] === 1 && pts.length >= 4) {
          const rx0 = nx(pts[0]);
          const ry0 = ny(pts[3]);
          ctx.save();
          ctx.beginPath();
          ctx.rect(rx0, ry0, nx(pts[2]) - rx0, ny(pts[1]) - ry0);
          ctx.clip();
          clipActive = true;
        }
      } else if (op === OP_V_PLINE && pts.length >= 4) {
        ctx.strokeStyle = color;
        ctx.lineWidth = 1.5;
        applyLineStyle(ctx, style);
        ctx.beginPath();
        ctx.moveTo(nx(pts[0]), ny(pts[1]));
        for (let p = 2; p < pts.length; p += 2) {
          ctx.lineTo(nx(pts[p]), ny(pts[p + 1]));
        }
        ctx.stroke();
        ctx.setLineDash([]);
        drawn++;
      } else if (op === OP_V_PMARKER && pts.length >= 2) {
        const r = Math.max(3, Math.round(280 * scaleMin));
        ctx.strokeStyle = color;
        ctx.lineWidth = 1.4;
        for (let p = 0; p < pts.length; p += 2) {
          const cx = nx(pts[p]);
          const cy = ny(pts[p + 1]);
          ctx.beginPath();
          ctx.moveTo(cx - r, cy);
          ctx.lineTo(cx + r, cy);
          ctx.moveTo(cx, cy - r);
          ctx.lineTo(cx, cy + r);
          ctx.stroke();
        }
        drawn++;
      } else if (op === OP_V_GTEXT && pts.length >= 2) {
        const scale = intin[0] || 1;
        const align = intin[1] || 0;
        const pxSize = Math.max(11, Math.round((10 + (scale - 1) * 4) * (w / 760)));
        ctx.fillStyle = color;
        ctx.font = "600 " + pxSize + "px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace";
        ctx.textBaseline = "middle";
        ctx.textAlign = align === 1 ? "center" : align === 2 ? "right" : "left";
        ctx.fillText(String(rec.txt || ""), nx(pts[0]), ny(pts[1]));
        drawn++;
      } else if (op === OP_V_FILLAREA && pts.length >= 6) {
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.moveTo(nx(pts[0]), ny(pts[1]));
        for (let p = 2; p < pts.length; p += 2) {
          ctx.lineTo(nx(pts[p]), ny(pts[p + 1]));
        }
        ctx.closePath();
        ctx.fill();
        drawn++;
      } else if (op === OP_V_GDP) {
        if (rec.sub === GDP_BAR && pts.length >= 4) {
          const rx0 = nx(pts[0]);
          const ry0 = ny(pts[3]);
          ctx.fillStyle = color;
          ctx.fillRect(rx0, ry0, nx(pts[2]) - rx0, ny(pts[1]) - ry0);
          drawn++;
        } else if (rec.sub === GDP_CIRCLE && pts.length >= 2) {
          const rad = (intin[0] || 400) * scaleMin;
          ctx.strokeStyle = color;
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.arc(nx(pts[0]), ny(pts[1]), rad, 0, Math.PI * 2);
          ctx.stroke();
          drawn++;
        } else if (rec.sub === GDP_ARC && pts.length >= 2) {
          const rad = (intin[0] || 1000) * scaleMin;
          const begRad = -((intin[1] || 0) / 10) * (Math.PI / 180);
          const endRad = -((intin[2] || 1800) / 10) * (Math.PI / 180);
          ctx.strokeStyle = color;
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.arc(nx(pts[0]), ny(pts[1]), rad, begRad, endRad, true);
          ctx.stroke();
          drawn++;
        }
      }
    }

    if (clipActive) {
      ctx.restore();
    }
    ctx.restore();
    return { drawn };
  }

  global.MpmFrontierVdi = { PALETTES, renderVdiDisplayList };
})(window);

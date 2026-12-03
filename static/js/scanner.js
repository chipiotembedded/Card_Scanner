/* Camera capture, card auto-detection/cropping and in-browser OCR. */
(function () {
  "use strict";

  const MAX_SIDE = 2000;

  function loadImage(src) {
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error("Could not read this image."));
      img.src = src;
    });
  }

  function canvasFrom(source, sx = 0, sy = 0, sw, sh, maxSide = MAX_SIDE) {
    sw = sw || source.videoWidth || source.naturalWidth || source.width;
    sh = sh || source.videoHeight || source.naturalHeight || source.height;
    const scale = Math.min(1, maxSide / Math.max(sw, sh));
    const c = document.createElement("canvas");
    c.width = Math.round(sw * scale);
    c.height = Math.round(sh * scale);
    const ctx = c.getContext("2d");
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(source, sx, sy, sw, sh, 0, 0, c.width, c.height);
    return c;
  }

  function toBlob(canvas, quality = 0.9) {
    return new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
  }

  function rotateCanvas(canvas, deg = 90) {
    const c = document.createElement("canvas");
    const swap = deg % 180 !== 0;
    c.width = swap ? canvas.height : canvas.width;
    c.height = swap ? canvas.width : canvas.height;
    const ctx = c.getContext("2d");
    ctx.translate(c.width / 2, c.height / 2);
    ctx.rotate((deg * Math.PI) / 180);
    ctx.drawImage(canvas, -canvas.width / 2, -canvas.height / 2);
    return c;
  }

  /**
   * Find the business card in a photo.
   * Strategy: estimate the background colour from the image border, mark pixels that differ
   * from it, and take the bounding box of rows/columns that are mostly "card". Works well for a
   * card lying on a table/desk; returns null when it is not confident so the full image is kept.
   */
  function detectCard(canvas) {
    const W = 320;
    const scale = W / canvas.width;
    const H = Math.max(1, Math.round(canvas.height * scale));
    const small = document.createElement("canvas");
    small.width = W; small.height = H;
    const sctx = small.getContext("2d", { willReadFrequently: true });
    sctx.drawImage(canvas, 0, 0, W, H);
    const px = sctx.getImageData(0, 0, W, H).data;

    // Background model from a border band (5% of each side).
    const band = Math.max(2, Math.round(Math.min(W, H) * 0.05));
    let n = 0, mr = 0, mg = 0, mb = 0;
    const border = [];
    for (let y = 0; y < H; y++) {
      for (let x = 0; x < W; x++) {
        if (x < band || y < band || x >= W - band || y >= H - band) {
          const i = (y * W + x) * 4;
          border.push([px[i], px[i + 1], px[i + 2]]);
          mr += px[i]; mg += px[i + 1]; mb += px[i + 2]; n++;
        }
      }
    }
    mr /= n; mg /= n; mb /= n;
    let spread = 0;
    for (const [r, g, b] of border) spread += Math.hypot(r - mr, g - mg, b - mb);
    spread /= n;
    const thresh = Math.max(38, spread * 2.2);

    const rowCount = new Array(H).fill(0);
    const colCount = new Array(W).fill(0);
    for (let y = 0; y < H; y++) {
      for (let x = 0; x < W; x++) {
        const i = (y * W + x) * 4;
        if (Math.hypot(px[i] - mr, px[i + 1] - mg, px[i + 2] - mb) > thresh) {
          rowCount[y]++; colCount[x]++;
        }
      }
    }
    const span = (counts, len, other) => {
      const need = other * 0.35;
      let a = 0, b = len - 1;
      while (a < len && counts[a] < need) a++;
      while (b > a && counts[b] < need) b--;
      return [a, b];
    };
    const [top, bottom] = span(rowCount, H, W);
    const [left, right] = span(colCount, W, H);
    const bw = right - left, bh = bottom - top;
    if (bw <= 0 || bh <= 0) return null;
    const areaFrac = (bw * bh) / (W * H);
    const ratio = Math.max(bw, bh) / Math.min(bw, bh);
    if (areaFrac < 0.12 || areaFrac > 0.97 || ratio < 1.2 || ratio > 2.3) return null;
    const pad = 0.012;
    const inv = 1 / scale;
    const x0 = Math.max(0, (left - W * pad) * inv);
    const y0 = Math.max(0, (top - H * pad) * inv);
    const x1 = Math.min(canvas.width, (right + W * pad) * inv);
    const y1 = Math.min(canvas.height, (bottom + H * pad) * inv);
    return { x: x0, y: y0, width: x1 - x0, height: y1 - y0 };
  }

  function autoCrop(canvas) {
    const box = detectCard(canvas);
    if (!box) return { canvas, cropped: false };
    let out = canvasFrom(canvas, box.x, box.y, box.width, box.height);
    if (out.height > out.width * 1.15) out = rotateCanvas(out, 90); // portrait card -> landscape for OCR
    return { canvas: out, cropped: true };
  }

  /** Grayscale + contrast stretch + upscale small images: noticeably better Tesseract accuracy. */
  function preprocessForOcr(canvas) {
    const target = Math.max(1600, canvas.width);
    const s = Math.min(2.5, target / canvas.width);
    const c = document.createElement("canvas");
    c.width = Math.round(canvas.width * s);
    c.height = Math.round(canvas.height * s);
    const ctx = c.getContext("2d", { willReadFrequently: true });
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(canvas, 0, 0, c.width, c.height);
    const img = ctx.getImageData(0, 0, c.width, c.height);
    const d = img.data;
    const hist = new Uint32Array(256);
    for (let i = 0; i < d.length; i += 4) {
      const g = (d[i] * 0.299 + d[i + 1] * 0.587 + d[i + 2] * 0.114) | 0;
      d[i] = g; hist[g]++;
    }
    const total = d.length / 4;
    let lo = 0, hi = 255, acc = 0;
    for (; lo < 255; lo++) { acc += hist[lo]; if (acc > total * 0.02) break; }
    acc = 0;
    for (; hi > 0; hi--) { acc += hist[hi]; if (acc > total * 0.02) break; }
    const range = Math.max(1, hi - lo);
    for (let i = 0; i < d.length; i += 4) {
      let v = ((d[i] - lo) * 255) / range;
      v = v < 0 ? 0 : v > 255 ? 255 : v;
      d[i] = d[i + 1] = d[i + 2] = v;
    }
    ctx.putImageData(img, 0, 0);
    return c;
  }

  // ------------------------------------------------------------------ OCR (Tesseract.js)
  let workerPromise = null;
  let progressCb = null;
  function getWorker() {
    if (!window.Tesseract) return Promise.reject(new Error("OCR library failed to load. Check your internet connection."));
    if (!workerPromise) {
      workerPromise = Tesseract.createWorker("eng", 1, {
        logger: (m) => progressCb && progressCb(m),
      }).then(async (w) => {
        await w.setParameters({ preserve_interword_spaces: "1", user_defined_dpi: "300" });
        return w;
      }).catch((e) => { workerPromise = null; throw e; });
    }
    return workerPromise;
  }

  async function ocr(canvases, onProgress) {
    progressCb = onProgress;
    const worker = await getWorker();
    const texts = [];
    for (let i = 0; i < canvases.length; i++) {
      const pre = preprocessForOcr(canvases[i]);
      const { data } = await worker.recognize(pre);
      texts.push(data.text || "");
    }
    progressCb = null;
    return texts.join("\n");
  }

  // ------------------------------------------------------------------ camera
  const Camera = {
    stream: null,
    facing: "environment",
    async open(videoEl) {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        throw new Error(window.isSecureContext
          ? "This browser does not support camera access."
          : "Camera access needs HTTPS. Open the app over https:// (or use the Gallery button).");
      }
      this.close();
      const constraints = {
        audio: false,
        video: { facingMode: { ideal: this.facing }, width: { ideal: 3840 }, height: { ideal: 2160 } },
      };
      try {
        this.stream = await navigator.mediaDevices.getUserMedia(constraints);
      } catch (e) {
        if (e.name === "OverconstrainedError") {
          this.stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: this.facing }, audio: false });
        } else if (e.name === "NotAllowedError") {
          throw new Error("Camera permission was denied. Allow camera access in your browser settings, or use Gallery.");
        } else if (e.name === "NotFoundError") {
          throw new Error("No camera found on this device. Use the Gallery button instead.");
        } else {
          throw e;
        }
      }
      videoEl.srcObject = this.stream;
      await videoEl.play().catch(() => {});
      // Try to enable continuous autofocus where supported.
      const track = this.stream.getVideoTracks()[0];
      try {
        const caps = track.getCapabilities ? track.getCapabilities() : {};
        if (caps.focusMode && caps.focusMode.includes("continuous")) {
          await track.applyConstraints({ advanced: [{ focusMode: "continuous" }] });
        }
      } catch (_) { /* not supported */ }
    },
    close() {
      if (this.stream) this.stream.getTracks().forEach((t) => t.stop());
      this.stream = null;
    },
    /** Capture the region of the video under the on-screen guide frame. */
    capture(videoEl, guideEl) {
      const vw = videoEl.videoWidth, vh = videoEl.videoHeight;
      if (!vw || !vh) throw new Error("Camera is not ready yet.");
      const vr = videoEl.getBoundingClientRect();
      const gr = guideEl.getBoundingClientRect();
      // video uses object-fit: cover -> compute the displayed scale and offsets
      const scale = Math.max(vr.width / vw, vr.height / vh);
      const dispW = vw * scale, dispH = vh * scale;
      const offX = (vr.width - dispW) / 2, offY = (vr.height - dispH) / 2;
      const margin = 0.04; // keep a little around the frame so auto-detect can refine
      let sx = (gr.left - vr.left - offX) / scale, sy = (gr.top - vr.top - offY) / scale;
      let sw = gr.width / scale, sh = gr.height / scale;
      sx -= sw * margin; sy -= sh * margin; sw *= 1 + 2 * margin; sh *= 1 + 2 * margin;
      sx = Math.max(0, sx); sy = Math.max(0, sy);
      sw = Math.min(vw - sx, sw); sh = Math.min(vh - sy, sh);
      return canvasFrom(videoEl, sx, sy, sw, sh);
    },
  };

  window.Scanner = { loadImage, canvasFrom, toBlob, rotateCanvas, autoCrop, detectCard, preprocessForOcr, ocr, Camera };
})();

// Annotation workspace: open a project's images, draw labels, save them.
// Shapes are stored as fractions of the image (0 to 1), so they do not depend on screen size.

let annotateSession = null;

// Called by the router before leaving a page, so drawn labels are saved first.
function pendingAnnotationSave() {
  return annotateSession && annotateSession.dirty ? annotateSession.save() : null;
}

document.addEventListener("keydown", (event) => {
  if (annotateSession) annotateSession.onKey(event);
});

async function annotateView(view, projectId) {
  annotateSession = null;
  const ws = await api.get(`/api/projects/${projectId}/workspace`);

  if (!ws.task_type) {
    view.innerHTML = `
      <p><a href="#/projects/${projectId}">← Back to project</a></p>
      <div class="card">
        <h1>${esc(ws.project.name)}</h1>
        <p>The project manager has not chosen an annotation type yet.</p>
        <a class="button" href="#/projects/${projectId}">Choose an annotation type</a>
      </div>`;
    return;
  }

  const el = (id) => document.getElementById(id);
  const canAnnotate = ws.can_annotate;
  const isClassification = ws.task_type === "classification";
  const classById = new Map(ws.classes.map((c) => [c.id, c]));
  const items = ws.items;
  const s = {
    index: 0,
    labelId: ws.classes.length ? ws.classes[0].id : null, // label for new shapes, or the image's class
    shapes: [],
    selected: -1,
    draft: null, // polygon corners placed so far
    drag: null, // box being dragged
    dirty: false,
    changes: 0,
    loadToken: 0,
    urls: new Map(),
  };

  view.innerHTML = `
    <p><a href="#/projects/${projectId}">← Back to ${esc(ws.project.name)}</a></p>
    <h1>${esc(ws.project.name)} <span class="muted">· ${esc(TASK_TYPE_NAMES[ws.task_type])}</span></h1>
    <p class="muted">${esc(TASK_TYPE_HELP[ws.task_type])}${canAnnotate ? "" : " You can view this project but not change its annotations."}</p>
    <div id="msg"></div>
    <div class="annotate">
      <aside class="card side">
        <h2>Labels</h2>
        <div id="labels"></div>
        <h2>Images <span id="progress" class="muted"></span></h2>
        <div id="item-list"></div>
      </aside>
      <section class="card">
        <div class="toolbar">
          <button type="button" class="secondary" id="prev">← Previous</button>
          <span id="position" class="muted"></span>
          <button type="button" class="secondary" id="next">Next →</button>
          <span class="spacer"></span>
          <button type="button" class="secondary" id="delete-sel">Delete selected</button>
          <button type="button" class="secondary" id="clear">Clear image</button>
          <button type="button" id="save">Save</button>
          <span id="status" class="muted" role="status"></span>
        </div>
        <div id="stage" class="stage"><p>Loading…</p></div>
        <p class="muted hint">Keys: ← → move between images · 1–9 choose a label · Ctrl+S save · Delete removes the selected shape${ws.task_type === "polygon" ? " · Enter closes a polygon" : ""}</p>
      </section>
    </div>`;

  function setStatus(text) {
    el("status").textContent = text;
  }

  function changed() {
    s.dirty = true;
    s.changes += 1;
    setStatus("Unsaved changes");
  }

  function colourOf(labelId) {
    return (classById.get(labelId) || { colour: "#2563eb" }).colour;
  }

  function renderLabels() {
    const noLabel = isClassification
      ? `<label class="label-choice"><input type="radio" name="label" value="" ${s.labelId === null ? "checked" : ""}>
           <span>No label</span></label>`
      : "";
    const options = ws.classes.map((c, i) => `
      <label class="label-choice">
        <input type="radio" name="label" value="${c.id}" ${s.labelId === c.id ? "checked" : ""}>
        <span class="swatch" style="background:${esc(c.colour)}"></span>
        <span>${esc(c.name)}</span>${i < 9 ? ` <span class="muted">(${i + 1})</span>` : ""}
      </label>`).join("");
    el("labels").innerHTML = ws.classes.length
      ? `<fieldset class="labels"><legend class="sr-only">Label</legend>${noLabel}${options}</fieldset>`
      : `<p class="muted">No labels yet. Ask the project manager to add classes on the project page.</p>`;
    el("labels").querySelectorAll('input[name="label"]').forEach((input) => {
      input.disabled = !canAnnotate;
      input.onchange = () => {
        s.labelId = input.value === "" ? null : Number(input.value);
        if (isClassification) changed();
        drawShapes();
      };
    });
  }

  function renderItemList() {
    const done = items.filter((item) => item.annotated).length;
    el("progress").textContent = `${done} of ${items.length} done`;
    el("item-list").innerHTML = items.length
      ? items.map((item, i) => {
          const locked = item.kind !== "image";
          return `
          <button type="button" class="item-btn${i === s.index ? " current" : ""}" data-i="${i}"
            ${locked ? "disabled" : ""} ${i === s.index ? 'aria-current="true"' : ""}>
            <span class="tick" aria-hidden="true">${item.annotated ? "✓" : "○"}</span>
            <span class="name">${esc(item.filename)}</span>
            ${item.annotated ? '<span class="sr-only">(annotated)</span>' : ""}
            ${locked ? `<span class="muted">${esc(item.kind)}</span>` : ""}
          </button>`;
        }).join("")
      : `<p class="muted">No files yet. Upload images on the project page.</p>`;
    el("item-list").querySelectorAll(".item-btn").forEach((button) => {
      button.onclick = () => showItem(Number(button.dataset.i));
    });
  }

  async function imageUrl(itemId) {
    if (!s.urls.has(itemId)) {
      const res = await netFetch(`/api/projects/${projectId}/items/${itemId}/file`,
        { headers: { Authorization: "Bearer " + api.token() } });
      if (!res.ok) throw new Error("The image could not be loaded.");
      s.urls.set(itemId, URL.createObjectURL(await res.blob()));
    }
    return s.urls.get(itemId);
  }

  function shapeSvg(shape, i) {
    const colour = colourOf(shape.label_id);
    const g = shape.geometry;
    const name = esc(classById.get(shape.label_id)?.name || "Label");
    const common = `fill="${colour}" fill-opacity="0.15" stroke="${colour}"
      stroke-width="${i === s.selected ? 4 : 2}" vector-effect="non-scaling-stroke" data-i="${i}"`;
    if (ws.task_type === "detection") {
      return `<rect x="${g.x}" y="${g.y}" width="${g.w}" height="${g.h}" ${common}><title>${name}</title></rect>`;
    }
    if (ws.task_type === "polygon") {
      return `<polygon points="${g.points.map((p) => p.join(",")).join(" ")}" ${common}><title>${name}</title></polygon>`;
    }
    return `<circle cx="${g.x}" cy="${g.y}" r="0.008" ${common}><title>${name}</title></circle>`;
  }

  function drawShapes() {
    const svg = el("overlay");
    if (!svg) return;
    const parts = s.shapes.map((shape, i) => shapeSvg(shape, i));
    const colour = colourOf(s.labelId);
    if (s.draft && s.draft.length) {
      parts.push(`<polyline points="${s.draft.map((p) => p.join(",")).join(" ")}" fill="none" stroke="${colour}"
        stroke-width="2" stroke-dasharray="6 4" vector-effect="non-scaling-stroke"/>`);
      parts.push(...s.draft.map((p) => `<circle cx="${p[0]}" cy="${p[1]}" r="0.006" fill="${colour}"/>`));
    }
    if (s.drag) {
      const d = s.drag;
      parts.push(`<rect x="${Math.min(d.x0, d.x1)}" y="${Math.min(d.y0, d.y1)}"
        width="${Math.abs(d.x1 - d.x0)}" height="${Math.abs(d.y1 - d.y0)}" fill="none" stroke="${colour}"
        stroke-width="2" stroke-dasharray="6 4" vector-effect="non-scaling-stroke"/>`);
    }
    svg.innerHTML = parts.join("");
  }

  // Position of the pointer as fractions of the image, clamped to 0..1.
  function fraction(event, svg) {
    const r = svg.getBoundingClientRect();
    const clamp = (v) => Math.min(1, Math.max(0, v));
    return [clamp((event.clientX - r.left) / r.width), clamp((event.clientY - r.top) / r.height)];
  }

  function addCorner(x, y) {
    s.draft = s.draft || [];
    const first = s.draft[0];
    if (first && s.draft.length >= 3 && Math.hypot(x - first[0], y - first[1]) < 0.015) {
      closePolygon();
      return;
    }
    const last = s.draft[s.draft.length - 1];
    if (last && Math.hypot(x - last[0], y - last[1]) < 0.002) return; // a double click adds the same corner twice
    s.draft.push([x, y]);
  }

  function closePolygon() {
    if (!s.draft || s.draft.length < 3) {
      setStatus("A polygon needs at least 3 corners");
      return;
    }
    if (s.labelId === null) {
      setStatus("Choose a label first");
      return;
    }
    s.shapes.push({ label_id: s.labelId, geometry: { points: s.draft } });
    s.selected = s.shapes.length - 1;
    s.draft = null;
    changed();
    drawShapes();
  }

  function bindCanvas() {
    const svg = el("overlay");
    if (!canAnnotate || isClassification || !svg) return;

    svg.addEventListener("pointerdown", (event) => {
      const hit = event.target.closest("[data-i]");
      if (hit) {
        s.selected = Number(hit.dataset.i);
        drawShapes();
        return;
      }
      if (s.labelId === null) {
        setStatus("Choose a label first");
        return;
      }
      const [x, y] = fraction(event, svg);
      svg.setPointerCapture(event.pointerId);
      if (ws.task_type === "detection") {
        s.drag = { x0: x, y0: y, x1: x, y1: y };
      } else if (ws.task_type === "keypoint") {
        s.shapes.push({ label_id: s.labelId, geometry: { x, y } });
        s.selected = s.shapes.length - 1;
        changed();
      } else {
        addCorner(x, y);
      }
      drawShapes();
    });

    svg.addEventListener("pointermove", (event) => {
      if (!s.drag) return;
      const [x, y] = fraction(event, svg);
      s.drag.x1 = x;
      s.drag.y1 = y;
      drawShapes();
    });

    svg.addEventListener("pointerup", () => {
      if (s.drag) {
        const d = s.drag;
        s.drag = null;
        const w = Math.abs(d.x1 - d.x0);
        const h = Math.abs(d.y1 - d.y0);
        if (w > 0.004 && h > 0.004) {
          s.shapes.push({ label_id: s.labelId, geometry: { x: Math.min(d.x0, d.x1), y: Math.min(d.y0, d.y1), w, h } });
          s.selected = s.shapes.length - 1;
          changed();
        }
      }
      drawShapes();
    });

    svg.addEventListener("dblclick", () => {
      if (ws.task_type === "polygon") closePolygon();
    });
  }

  async function save() {
    if (!s.dirty || !canAnnotate) return true;
    const item = items[s.index];
    const body = isClassification
      ? { class_id: s.labelId, shapes: [] }
      : { class_id: null, shapes: s.shapes };
    const before = s.changes;
    setStatus("Saving…");
    try {
      await api.put(`/api/projects/${projectId}/items/${item.id}/annotations`, body);
      if (s.changes === before) s.dirty = false; // not changed again while the save was running
      item.annotated = isClassification ? s.labelId !== null : s.shapes.length > 0;
      renderItemList();
      setStatus(s.dirty ? "Unsaved changes" : "Saved");
      return true;
    } catch (err) {
      setStatus("Not saved");
      showMsg("#msg", err.message);
      return false;
    }
  }

  async function showItem(index) {
    if (index < 0 || index >= items.length) return;
    await save(); // keep the image being left
    const token = ++s.loadToken;
    s.index = index;
    s.selected = -1;
    s.draft = null;
    s.drag = null;
    const item = items[index];
    el("position").textContent = `Image ${index + 1} of ${items.length}`;
    el("prev").disabled = index === 0;
    el("next").disabled = index === items.length - 1;
    renderItemList();

    if (item.kind !== "image") {
      s.shapes = [];
      s.dirty = false;
      el("stage").innerHTML = `<p class="notice warn">${esc(item.filename)} is a ${esc(item.kind)} volume. The 3D viewer is not built yet, so it cannot be annotated.</p>`;
      setStatus("");
      return;
    }

    el("stage").innerHTML = `<p>Loading ${esc(item.filename)}…</p>`;
    try {
      const [saved, url] = await Promise.all([
        api.get(`/api/projects/${projectId}/items/${item.id}/annotations`),
        imageUrl(item.id),
      ]);
      if (token !== s.loadToken) return; // the user already moved on
      if (isClassification) s.labelId = saved.class_id;
      s.shapes = saved.shapes;
      s.dirty = false;
      el("stage").innerHTML = `
        <div class="frame">
          <img alt="${esc(item.filename)}" src="${url}">
          <svg id="overlay" viewBox="0 0 1 1" preserveAspectRatio="none" role="img"
            aria-label="Annotations on ${esc(item.filename)}"></svg>
        </div>`;
      el("stage").querySelector("img").onerror = () => {
        el("stage").innerHTML = `<p class="notice error">This image format cannot be shown in the browser.</p>`;
      };
      renderLabels();
      drawShapes();
      bindCanvas();
      setStatus(canAnnotate ? "Saved" : "View only");
    } catch (err) {
      if (token === s.loadToken) el("stage").innerHTML = `<p class="notice error">${esc(err.message)}</p>`;
    }
  }

  function deleteSelected() {
    if (!canAnnotate || s.selected < 0) return;
    s.shapes.splice(s.selected, 1);
    s.selected = -1;
    changed();
    drawShapes();
  }

  function clearImage() {
    if (!canAnnotate) return;
    if (isClassification) s.labelId = null;
    else s.shapes = [];
    s.selected = -1;
    s.draft = null;
    renderLabels();
    changed();
    drawShapes();
  }

  function onKey(event) {
    if (!el("prev")) { // the page was left
      annotateSession = null;
      return;
    }
    if (["INPUT", "SELECT", "TEXTAREA"].includes(event.target.tagName)) return;
    const key = event.key;
    if ((event.ctrlKey || event.metaKey) && key.toLowerCase() === "s") {
      event.preventDefault();
      save();
    } else if (key === "ArrowLeft") {
      event.preventDefault();
      showItem(s.index - 1);
    } else if (key === "ArrowRight") {
      event.preventDefault();
      showItem(s.index + 1);
    } else if (/^[1-9]$/.test(key) && ws.classes[Number(key) - 1]) {
      s.labelId = ws.classes[Number(key) - 1].id;
      renderLabels();
      if (isClassification) changed();
      drawShapes();
    } else if (key === "Enter" && ws.task_type === "polygon") {
      event.preventDefault();
      closePolygon();
    } else if (key === "Backspace" && s.draft && s.draft.length) {
      event.preventDefault();
      s.draft.pop();
      drawShapes();
    } else if (key === "Delete" || key === "Backspace") {
      event.preventDefault();
      deleteSelected();
    } else if (key === "Escape") {
      s.draft = null;
      s.drag = null;
      s.selected = -1;
      drawShapes();
    }
  }

  el("prev").onclick = () => showItem(s.index - 1);
  el("next").onclick = () => showItem(s.index + 1);
  el("delete-sel").onclick = deleteSelected;
  el("clear").onclick = clearImage;
  el("save").onclick = save;
  if (!canAnnotate) {
    el("save").disabled = true;
    el("delete-sel").disabled = true;
    el("clear").disabled = true;
  }

  annotateSession = {
    get dirty() { return s.dirty; },
    save,
    onKey,
  };

  renderLabels();
  renderItemList();
  if (items.length) showItem(0);
  else el("stage").innerHTML = `<p class="muted">This project has no files yet.</p>`;
}

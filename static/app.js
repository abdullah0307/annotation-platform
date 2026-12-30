// Annotation Platform UI. Plain JavaScript, no build step.
// Everything the server returns is escaped before it goes into the page.

const TOKEN_KEY = "annot_token";
const PROJECT_ROLES = ["manager", "reviewer", "annotator", "viewer"];
const PROJECT_ROLE_LABELS = {
  manager: "Project manager",
  reviewer: "Clinical reviewer",
  annotator: "Annotator",
  viewer: "Viewer",
};
const PROFESSIONAL_TYPES = {
  doctor: "Doctor",
  clinical_staff: "Clinical staff",
  researcher: "Researcher",
  student: "Student / trainee",
  other: "Other",
};

const TASK_TYPE_NAMES = {
  classification: "Classification",
  detection: "Object detection (boxes)",
  polygon: "Segmentation (polygons)",
  keypoint: "Keypoints (points)",
};
const TASK_TYPE_HELP = {
  classification: "Each image gets one label.",
  detection: "Draw a labelled box around each object.",
  polygon: "Outline each object with a polygon.",
  keypoint: "Place labelled points on landmarks.",
};

const state = { me: null };

// ---------- helpers ----------

const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const can = (perm) => !!state.me && state.me.global_permissions.includes(perm);
const roleLabel = (role) => PROJECT_ROLE_LABELS[role] || role;
const profLabel = (type) => PROFESSIONAL_TYPES[type] || type;
const badge = (text, kind = "") => `<span class="badge ${kind}">${esc(text)}</span>`;

function fmtDate(value) {
  if (!value) return "—";
  const hasZone = /([zZ]|[+-]\d\d:?\d\d)$/.test(value);
  return new Date(hasZone ? value : value + "Z").toLocaleString();
}

function fmtBytes(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 ** 2).toFixed(1)} MB`;
}

// Form values -> JSON body. Empty text becomes null so optional fields are cleared.
function formToObject(form) {
  const out = {};
  for (const [key, value] of new FormData(form).entries()) {
    out[key] = typeof value === "string" && value.trim() === "" ? null : value;
  }
  for (const box of form.querySelectorAll('input[type="checkbox"][name]')) {
    out[box.name] = box.checked;
  }
  return out;
}

function showMsg(target, text, kind = "error") {
  const el = typeof target === "string" ? $(target) : target;
  if (el) el.innerHTML = text ? `<div class="notice ${kind}">${esc(text)}</div>` : "";
}

function go(hash) {
  if (location.hash === hash) render();
  else location.hash = hash;
}

// fetch() rejects with a bare "Failed to fetch" when the server cannot be reached. Say what that means instead.
async function netFetch(url, opts) {
  try {
    return await fetch(url, opts);
  } catch {
    const message = location.protocol === "file:"
      ? "This page was opened as a file, so it cannot reach the server. Open the app at http://127.0.0.1:8000 instead."
      : `Cannot reach the Annotation Platform server at ${location.origin}. Check that it is running (./run.sh), then reload this page.`;
    throw new Error(message);
  }
}

// ---------- API client ----------

const api = {
  token() {
    try { return sessionStorage.getItem(TOKEN_KEY); } catch { return null; }
  },
  setToken(token) {
    try {
      if (token) sessionStorage.setItem(TOKEN_KEY, token);
      else sessionStorage.removeItem(TOKEN_KEY);
    } catch { /* storage blocked: the user will simply sign in again */ }
  },
  async request(method, path, body) {
    const headers = {};
    const opts = { method, headers };
    if (body instanceof FormData) {
      opts.body = body;
    } else if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    if (api.token()) headers.Authorization = "Bearer " + api.token();

    const res = await netFetch(path, opts);
    if (res.status === 204) return null;
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const detail = data.detail;
      let message = "Something went wrong";
      if (typeof detail === "string") message = detail;
      else if (detail && detail.message) message = detail.message;
      else if (Array.isArray(detail) && detail[0]) message = detail[0].msg;
      const err = new Error(message);
      err.status = res.status;
      err.code = detail && detail.code;
      if (res.status === 401 && path !== "/api/auth/login") {
        api.setToken(null);
        state.me = null;
      }
      throw err;
    }
    return data;
  },
  get: (p) => api.request("GET", p),
  post: (p, b) => api.request("POST", p, b),
  put: (p, b) => api.request("PUT", p, b),
  patch: (p, b) => api.request("PATCH", p, b),
  del: (p) => api.request("DELETE", p),
};

async function loadMe() {
  if (!api.token()) { state.me = null; return null; }
  state.me = await api.get("/api/auth/me");
  return state.me;
}

// ---------- chrome (nav + who am I) ----------

function renderChrome() {
  const nav = $("#nav");
  const who = $("#who");
  if (!state.me) {
    nav.innerHTML = "";
    who.innerHTML = "";
    return;
  }
  const links = [["#/projects", "Projects"]];
  if (can("users.manage")) links.push(["#/users", "Users"]);
  if (can("audit.view")) links.push(["#/audit", "Audit log"]);
  links.push(["#/roles", "Roles & access"], ["#/profile", "My profile"]);
  const current = location.hash.split("?")[0];
  nav.innerHTML = links
    .map(([href, label]) => `<a href="${href}" class="${current.startsWith(href) ? "active" : ""}">${label}</a>`)
    .join("");
  who.innerHTML = `<span>${esc(state.me.user.full_name)}</span>
    <button class="secondary small" id="signout" type="button">Sign out</button>`;
  $("#signout").onclick = () => {
    api.setToken(null);
    state.me = null;
    go("#/login");
  };
}

// ---------- router ----------

const routes = [
  [/^\/projects$/, projectsView],
  [/^\/projects\/(\d+)$/, projectView],
  [/^\/projects\/(\d+)\/annotate$/, (view, id) => annotateView(view, id)],
  [/^\/users$/, usersView],
  [/^\/audit$/, auditView],
  [/^\/roles$/, rolesView],
  [/^\/profile$/, profileView],
];

let renderCount = 0;

async function render() {
  const run = ++renderCount;
  await pendingAnnotationSave();  // do not lose drawn labels when leaving the workspace
  const view = $("#view");
  const path = location.hash.replace(/^#/, "") || "/projects";
  try {
    if (!api.token()) {
      renderChrome();
      return loginView(view);
    }
    if (!state.me) {
      try {
        await loadMe();
      } catch (err) {
        renderChrome();
        loginView(view);
        showMsg("#msg", err.message);
        return;
      }
      if (!state.me) return loginView(view);
    }
    renderChrome();
    if (state.me.user.must_change_password && path !== "/profile") {
      return go("#/profile");
    }
    if (path === "/login") return go("#/projects");

    for (const [pattern, handler] of routes) {
      const match = path.match(pattern);
      if (match) {
        await handler(view, ...match.slice(1));
        return;
      }
    }
    view.innerHTML = `<div class="card"><p>Page not found.</p><a href="#/projects">Back to projects</a></div>`;
  } catch (err) {
    if (run === renderCount) {
      view.innerHTML = `<div class="notice error">${esc(err.message)}</div>`;
    }
  }
}

window.addEventListener("hashchange", render);
window.addEventListener("DOMContentLoaded", render);

// ---------- login ----------

function loginView(view) {
  view.innerHTML = `
    <div class="card login">
      <h1>Sign in</h1>
      <div id="msg"></div>
      <form id="login-form">
        <label for="email">Email</label>
        <input id="email" name="email" type="email" required autocomplete="username">
        <label for="password">Password</label>
        <input id="password" name="password" type="password" required autocomplete="current-password">
        <button type="submit">Sign in</button>
      </form>
      <p class="muted">Accounts are created by a system administrator. Ask them if you do not have one.</p>
    </div>`;
  $("#login-form").onsubmit = async (e) => {
    e.preventDefault();
    const form = formToObject(e.target);
    try {
      const res = await api.post("/api/auth/login", { email: form.email, password: form.password });
      api.setToken(res.access_token);
      await loadMe();
      go("#/projects");
    } catch (err) {
      showMsg("#msg", err.message);
    }
  };
}

// ---------- projects ----------

async function projectsView(view) {
  const projects = await api.get("/api/projects");
  const canCreate = can("projects.create");
  view.innerHTML = `
    <h1>Projects</h1>
    ${canCreate ? `
    <div class="card">
      <h2>New project</h2>
      <div id="msg"></div>
      <form id="new-project">
        <div class="row">
          <div><label for="p-name">Name</label><input id="p-name" name="name" required minlength="3" maxlength="150"></div>
          <div><label for="p-mod">Modality</label>
            <select id="p-mod" name="modality">
              <option>2D</option><option>2.5D</option><option>3D</option><option>mixed</option>
            </select></div>
          <div><label for="p-ethics">Ethics / IRB reference</label><input id="p-ethics" name="ethics_reference" maxlength="120"></div>
        </div>
        <label for="p-desc">Description</label>
        <textarea id="p-desc" name="description" maxlength="2000"></textarea>
        <div class="row">
          <div><label for="p-mgr">Project manager</label><select id="p-mgr" name="manager_id"><option value="">Assign later</option></select></div>
        </div>
        <button type="submit">Create project</button>
      </form>
    </div>` : ""}
    <div class="card">
      <table>
        <thead><tr><th>Project</th><th>Modality</th><th>Status</th><th>Your role</th></tr></thead>
        <tbody>
          ${projects.length ? projects.map((p) => `
            <tr>
              <td><a href="#/projects/${p.id}">${esc(p.name)}</a></td>
              <td>${esc(p.modality)}</td>
              <td>${badge(p.status, p.status === "active" ? "ok" : "")}</td>
              <td>${p.my_role ? esc(roleLabel(p.my_role)) : '<span class="muted">System admin (no clinical role)</span>'}</td>
            </tr>`).join("") : `<tr><td colspan="4" class="muted">No projects yet.</td></tr>`}
        </tbody>
      </table>
    </div>`;

  if (canCreate) {
    const people = await api.get("/api/users?active=true&limit=200");
    $("#p-mgr").insertAdjacentHTML("beforeend", people.items
      .map((u) => `<option value="${u.id}">${esc(u.full_name)} (${esc(profLabel(u.professional_type))})</option>`)
      .join(""));
    $("#new-project").onsubmit = async (e) => {
      e.preventDefault();
      const body = formToObject(e.target);
      if (body.manager_id) body.manager_id = Number(body.manager_id);
      try {
        const created = await api.post("/api/projects", body);
        go(`#/projects/${created.id}`);
      } catch (err) {
        showMsg("#msg", err.message);
      }
    };
  }
}

async function projectView(view, idText) {
  const id = Number(idText);
  const [project, classes, items] = await Promise.all([
    api.get(`/api/projects/${id}`),
    api.get(`/api/projects/${id}/classes`),
    api.get(`/api/projects/${id}/items`),
  ]);
  const perms = new Set(project.my_permissions);
  const canManage = perms.has("project.manage");
  const canUpload = perms.has("data.upload");
  const members = canManage ? await api.get(`/api/projects/${id}/members`) : [];
  const task = await api.get(`/api/projects/${id}/task`);
  const taskCard = `
    <div class="card">
      <h2>Annotation task</h2>
      <p>${task.task_type
        ? `<strong>${esc(TASK_TYPE_NAMES[task.task_type])}</strong>. ${esc(TASK_TYPE_HELP[task.task_type])}`
        : `<span class="muted">No annotation type chosen yet.</span>`}</p>
      ${canManage ? `
      <form id="task-form" class="row">
        <div><label for="task-type">Type of annotation</label>
          <select id="task-type" name="task_type">
            ${Object.keys(TASK_TYPE_NAMES).map((k) => `<option value="${k}" ${k === task.task_type ? "selected" : ""}>${esc(TASK_TYPE_NAMES[k])}</option>`).join("")}
          </select></div>
        <button type="submit">Save annotation type</button>
      </form>` : ""}
      ${perms.has("data.view") ? `<p><a class="button" href="#/projects/${id}/annotate">Open annotation workspace</a></p>` : ""}
    </div>`;

  view.innerHTML = `
    <p><a href="#/projects">← All projects</a></p>
    <h1>${esc(project.name)} ${badge(project.status, project.status === "active" ? "ok" : "off")}</h1>
    <p class="muted">Modality ${esc(project.modality)} · Ethics ref ${esc(project.ethics_reference || "—")} ·
      ${project.my_role ? `Your role: ${esc(roleLabel(project.my_role))}` : "Viewing as system administrator"}</p>
    <div id="msg"></div>

    <div class="card">
      <h2>About</h2>
      <p>${esc(project.description || "No description.")}</p>
      ${canManage ? `
      <form id="edit-project">
        <div class="row">
          <div><label>Name</label><input name="name" value="${esc(project.name)}" minlength="3" maxlength="150"></div>
          <div><label>Modality</label>
            <select name="modality">${["2D", "2.5D", "3D", "mixed"].map((m) =>
              `<option ${m === project.modality ? "selected" : ""}>${m}</option>`).join("")}</select></div>
          <div><label>Ethics / IRB reference</label><input name="ethics_reference" value="${esc(project.ethics_reference || "")}"></div>
          <div><label>Status</label>
            <select name="status">
              <option value="active" ${project.status === "active" ? "selected" : ""}>Active</option>
              <option value="archived" ${project.status === "archived" ? "selected" : ""}>Archived (read-only)</option>
            </select></div>
        </div>
        <label>Description</label>
        <textarea name="description" maxlength="2000">${esc(project.description || "")}</textarea>
        <button type="submit">Save project</button>
      </form>` : ""}
    </div>

    ${taskCard}
    ${canManage ? `
    <div class="card">
      <h2>Members</h2>
      <table>
        <thead><tr><th>Name</th><th>Profile</th><th>Project role</th><th></th></tr></thead>
        <tbody>
          ${members.map((m) => `
            <tr>
              <td>${esc(m.full_name)}<br><span class="muted">${esc(m.email)}</span></td>
              <td>${esc(profLabel(m.professional_type))} ${m.credentials_verified ? badge("verified", "ok") : badge("not verified", "off")}</td>
              <td>
                <select data-member="${m.user_id}" class="member-role" style="margin:0">
                  ${PROJECT_ROLES.map((r) => `<option value="${r}" ${r === m.role ? "selected" : ""}>${roleLabel(r)}</option>`).join("")}
                </select>
              </td>
              <td class="actions"><button class="danger small remove-member" data-member="${m.user_id}" type="button">Remove</button></td>
            </tr>`).join("") || `<tr><td colspan="4" class="muted">No members yet.</td></tr>`}
        </tbody>
      </table>
      <h2 style="margin-top:16px">Add a member</h2>
      <div class="row">
        <div><label for="member-q">Search by name</label><input id="member-q" placeholder="Type a name"></div>
        <button class="secondary" id="member-search" type="button">Search</button>
      </div>
      <div class="row">
        <div><label for="member-pick">Person</label><select id="member-pick"><option value="">Search first</option></select></div>
        <div><label for="member-role">Role</label>
          <select id="member-role">${PROJECT_ROLES.map((r) => `<option value="${r}">${roleLabel(r)}</option>`).join("")}</select></div>
        <button id="member-add" type="button">Add</button>
      </div>
      <p class="muted">Clinical reviewers must be doctors whose credentials an administrator has verified.</p>
      <div id="member-msg"></div>
    </div>` : ""}

    <div class="card">
      <h2>Label classes</h2>
      <p>${classes.map((c) => `<span class="badge" style="border-color:${esc(c.colour)};color:${esc(c.colour)}">${esc(c.name)}</span>
        ${canManage ? `<button class="danger small del-class" data-class="${c.id}" type="button">×</button>` : ""}`).join(" ") || '<span class="muted">No classes defined.</span>'}</p>
      ${canManage ? `
      <form id="add-class" class="row">
        <div><label for="c-name">Class name</label><input id="c-name" name="name" required maxlength="80"></div>
        <div style="flex:0 0 90px"><label for="c-colour">Colour</label><input id="c-colour" name="colour" type="color" value="#2563eb"></div>
        <button type="submit">Add class</button>
      </form>` : ""}
    </div>

    <div class="card">
      <h2>Data (${items.length} files)</h2>
      ${canUpload ? `
      <form id="upload-form" class="row">
        <div><label for="files">Add images, DICOM (.dcm) or NIfTI (.nii / .nii.gz)</label>
          <input id="files" type="file" multiple accept=".png,.jpg,.jpeg,.tif,.tiff,.bmp,.dcm,.nii,.gz"></div>
        <button type="submit">Upload</button>
      </form>
      <div id="upload-msg"></div>` : ""}
      <table>
        <thead><tr><th>File</th><th>Type</th><th>Size</th><th>Uploaded by</th><th></th></tr></thead>
        <tbody>
          ${items.map((it) => `
            <tr>
              <td>${esc(it.filename)}</td>
              <td>${esc(it.kind)}</td>
              <td>${fmtBytes(it.size_bytes)}</td>
              <td>${esc(it.uploaded_by || "—")}<br><span class="muted">${fmtDate(it.uploaded_at)}</span></td>
              <td class="actions">
                <button class="secondary small download" data-item="${it.id}" data-name="${esc(it.filename)}" type="button">Download</button>
                ${canUpload ? `<button class="danger small del-item" data-item="${it.id}" type="button">Delete</button>` : ""}
              </td>
            </tr>`).join("") || `<tr><td colspan="5" class="muted">No files yet.</td></tr>`}
        </tbody>
      </table>
    </div>`;

  bindProjectActions(id, project, classes, canManage, canUpload);
}

function bindProjectActions(id, project, classes, canManage, canUpload) {
  const reload = () => render();

  if (canManage) {
    if ($("#task-form")) {
      $("#task-form").onsubmit = async (e) => {
        e.preventDefault();
        try {
          await api.put(`/api/projects/${id}/task`, { task_type: $("#task-type").value });
          showMsg("#msg", "Annotation type saved.", "ok");
          setTimeout(reload, 400);
        } catch (err) {
          showMsg("#msg", err.message);
        }
      };
    }

    $("#edit-project").onsubmit = async (e) => {
      e.preventDefault();
      const body = formToObject(e.target);
      try {
        await api.patch(`/api/projects/${id}`, body);
        showMsg("#msg", "Project saved.", "ok");
        setTimeout(reload, 400);
      } catch (err) {
        showMsg("#msg", err.message);
      }
    };

    $("#member-search").onclick = async () => {
      const q = $("#member-q").value.trim();
      try {
        const people = await api.get(`/api/users/directory?q=${encodeURIComponent(q)}&limit=20`);
        $("#member-pick").innerHTML = people.length
          ? people.map((p) => `<option value="${p.id}">${esc(p.full_name)} — ${esc(profLabel(p.professional_type))}${p.credentials_verified ? " (verified)" : ""}</option>`).join("")
          : '<option value="">No matches</option>';
      } catch (err) {
        showMsg("#member-msg", err.message);
      }
    };

    $("#member-add").onclick = async () => {
      const userId = $("#member-pick").value;
      if (!userId) return showMsg("#member-msg", "Search for a person first.");
      try {
        await api.put(`/api/projects/${id}/members/${userId}`, { role: $("#member-role").value });
        reload();
      } catch (err) {
        showMsg("#member-msg", err.message);
      }
    };

    document.querySelectorAll(".member-role").forEach((sel) => {
      sel.onchange = async () => {
        try {
          await api.put(`/api/projects/${id}/members/${sel.dataset.member}`, { role: sel.value });
          reload();
        } catch (err) {
          showMsg("#msg", err.message);
          reload();
        }
      };
    });

    document.querySelectorAll(".remove-member").forEach((btn) => {
      btn.onclick = async () => {
        if (!confirm("Remove this person from the project?")) return;
        try {
          await api.del(`/api/projects/${id}/members/${btn.dataset.member}`);
          reload();
        } catch (err) {
          showMsg("#msg", err.message);
        }
      };
    });

    $("#add-class").onsubmit = async (e) => {
      e.preventDefault();
      const body = formToObject(e.target);
      try {
        await api.post(`/api/projects/${id}/classes`, body);
        reload();
      } catch (err) {
        showMsg("#msg", err.message);
      }
    };

    document.querySelectorAll(".del-class").forEach((btn) => {
      btn.onclick = async () => {
        try {
          await api.del(`/api/projects/${id}/classes/${btn.dataset.class}`);
          reload();
        } catch (err) {
          showMsg("#msg", err.message);
        }
      };
    });
  }

  if (canUpload) {
    $("#upload-form").onsubmit = async (e) => {
      e.preventDefault();
      const files = $("#files").files;
      if (!files.length) return showMsg("#upload-msg", "Choose at least one file.");
      const form = new FormData();
      for (const f of files) form.append("files", f);
      try {
        const result = await api.post(`/api/projects/${id}/items`, form);
        const skipped = result.skipped.map((s) => `${s.filename}: ${s.reason}`).join(" · ");
        showMsg("#upload-msg",
          `Uploaded ${result.uploaded.length} file(s).${skipped ? " Skipped: " + skipped : ""}`,
          result.skipped.length ? "warn" : "ok");
        setTimeout(reload, result.skipped.length ? 2500 : 400);
      } catch (err) {
        showMsg("#upload-msg", err.message);
      }
    };

    document.querySelectorAll(".del-item").forEach((btn) => {
      btn.onclick = async () => {
        if (!confirm("Delete this file from the project?")) return;
        try {
          await api.del(`/api/projects/${id}/items/${btn.dataset.item}`);
          reload();
        } catch (err) {
          showMsg("#msg", err.message);
        }
      };
    });
  }

  document.querySelectorAll(".download").forEach((btn) => {
    btn.onclick = async () => {
      try {
        const res = await netFetch(`/api/projects/${id}/items/${btn.dataset.item}/file`,
          { headers: { Authorization: "Bearer " + api.token() } });
        if (!res.ok) throw new Error("Download failed");
        const url = URL.createObjectURL(await res.blob());
        const a = document.createElement("a");
        a.href = url;
        a.download = btn.dataset.name;
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      } catch (err) {
        showMsg("#msg", err.message);
      }
    };
  });
}

// ---------- user management (admin) ----------

async function usersView(view) {
  view.innerHTML = `
    <h1>User management</h1>
    <div class="card">
      <h2>Create user</h2>
      <div id="msg"></div>
      <form id="create-user">
        <div class="grid">
          <div><label>Full name</label><input name="full_name" required minlength="2" maxlength="150"></div>
          <div><label>Email</label><input name="email" type="email" required></div>
          <div><label>Temporary password (12+ characters, letters and numbers)</label>
            <input name="password" type="password" required minlength="12" autocomplete="new-password"></div>
          <div><label>Profile type</label>${profileSelect("professional_type", "other")}</div>
          <div><label>System role</label>
            <select name="global_role"><option value="user">Standard user</option><option value="admin">System administrator</option></select></div>
          <div><label>Specialty</label><input name="specialty" maxlength="120"></div>
          <div><label>Licence number</label><input name="licence_number" maxlength="80"></div>
          <div><label>Department</label><input name="department" maxlength="120"></div>
          <div><label>Institution</label><input name="institution" maxlength="120"></div>
          <div><label>Phone</label><input name="phone" maxlength="40"></div>
        </div>
        <label><input type="checkbox" name="credentials_verified"> Credentials verified by an administrator</label>
        <p class="muted">The person must change this temporary password at first sign-in.</p>
        <button type="submit">Create user</button>
      </form>
    </div>
    <div class="card">
      <div class="row">
        <div><label for="u-q">Search</label><input id="u-q" placeholder="Name or email"></div>
        <div><label for="u-type">Profile</label>
          <select id="u-type"><option value="">All profiles</option>
            ${Object.entries(PROFESSIONAL_TYPES).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("")}
          </select></div>
        <div><label for="u-active">Status</label>
          <select id="u-active"><option value="">All</option><option value="true">Active</option><option value="false">Inactive</option></select></div>
        <button class="secondary" id="u-search" type="button">Search</button>
      </div>
      <div id="users-table"></div>
    </div>
    <div id="edit-panel"></div>`;

  $("#create-user").onsubmit = async (e) => {
    e.preventDefault();
    const body = formToObject(e.target);
    body.credentials_verified = e.target.credentials_verified.checked;
    try {
      await api.post("/api/users", body);
      showMsg("#msg", "User created. Share the temporary password with them securely.", "ok");
      e.target.reset();
      loadUsers();
    } catch (err) {
      showMsg("#msg", err.message);
    }
  };
  $("#u-search").onclick = loadUsers;
  await loadUsers();
}

function profileSelect(name, selected) {
  return `<select name="${name}">${Object.entries(PROFESSIONAL_TYPES).map(([k, v]) =>
    `<option value="${k}" ${k === selected ? "selected" : ""}>${esc(v)}</option>`).join("")}</select>`;
}

async function loadUsers() {
  const params = new URLSearchParams({ limit: "200" });
  if ($("#u-q").value.trim()) params.set("q", $("#u-q").value.trim());
  if ($("#u-type").value) params.set("professional_type", $("#u-type").value);
  if ($("#u-active").value) params.set("active", $("#u-active").value);
  const data = await api.get(`/api/users?${params}`);
  $("#users-table").innerHTML = `
    <p class="muted">${data.total} user(s)</p>
    <table>
      <thead><tr><th>Name</th><th>Profile</th><th>System role</th><th>Status</th><th>Last sign-in</th><th></th></tr></thead>
      <tbody>
        ${data.items.map((u) => `
          <tr>
            <td>${esc(u.full_name)}<br><span class="muted">${esc(u.email)}</span></td>
            <td>${esc(profLabel(u.professional_type))}${u.specialty ? `<br><span class="muted">${esc(u.specialty)}</span>` : ""}
              <br>${u.credentials_verified ? badge("verified", "ok") : badge("not verified", "off")}</td>
            <td>${u.global_role === "admin" ? badge("admin", "ok") : "Standard"}</td>
            <td>${u.is_active ? badge("active", "ok") : badge("inactive", "off")}
              ${u.must_change_password ? `<br>${badge("must change password")}` : ""}</td>
            <td>${fmtDate(u.last_login_at)}</td>
            <td class="actions"><button class="secondary small edit-user" data-user="${u.id}" type="button">Edit</button></td>
          </tr>`).join("")}
      </tbody>
    </table>`;
  document.querySelectorAll(".edit-user").forEach((btn) => {
    btn.onclick = () => openEditUser(Number(btn.dataset.user));
  });
}

async function openEditUser(id) {
  const u = await api.get(`/api/users/${id}`);
  const isSelf = u.id === state.me.user.id;
  $("#edit-panel").innerHTML = `
    <div class="card">
      <h2>Edit ${esc(u.full_name)} <span class="muted">${esc(u.email)}</span></h2>
      <div id="edit-msg"></div>
      <form id="edit-user">
        <div class="grid">
          <div><label>Full name</label><input name="full_name" value="${esc(u.full_name)}" minlength="2" maxlength="150"></div>
          <div><label>Profile type</label>${profileSelect("professional_type", u.professional_type)}</div>
          <div><label>System role</label>
            <select name="global_role">
              <option value="user" ${u.global_role === "user" ? "selected" : ""}>Standard user</option>
              <option value="admin" ${u.global_role === "admin" ? "selected" : ""}>System administrator</option>
            </select></div>
          <div><label>Specialty</label><input name="specialty" value="${esc(u.specialty || "")}"></div>
          <div><label>Licence number</label><input name="licence_number" value="${esc(u.licence_number || "")}"></div>
          <div><label>Department</label><input name="department" value="${esc(u.department || "")}"></div>
          <div><label>Institution</label><input name="institution" value="${esc(u.institution || "")}"></div>
          <div><label>Phone</label><input name="phone" value="${esc(u.phone || "")}"></div>
        </div>
        <label><input type="checkbox" name="credentials_verified" ${u.credentials_verified ? "checked" : ""}> Credentials verified</label>
        <label><input type="checkbox" name="is_active" ${u.is_active ? "checked" : ""} ${isSelf ? "disabled" : ""}> Active</label>
        <button type="submit">Save changes</button>
      </form>
      <hr style="border:0;border-top:1px solid var(--line);margin:18px 0">
      <h2>Reset password</h2>
      <p class="muted">Sets a new temporary password. The person must change it at next sign-in and all their sessions end.</p>
      <form id="reset-pw" class="row">
        <div><label>New temporary password</label><input name="new_password" type="password" required minlength="12" autocomplete="new-password"></div>
        <button class="danger" type="submit">Reset password</button>
      </form>
    </div>`;

  $("#edit-user").onsubmit = async (e) => {
    e.preventDefault();
    const body = formToObject(e.target);
    body.credentials_verified = e.target.credentials_verified.checked;
    body.is_active = e.target.is_active ? e.target.is_active.checked : undefined;
    try {
      await api.patch(`/api/users/${id}`, body);
      showMsg("#edit-msg", "Saved.", "ok");
      loadUsers();
    } catch (err) {
      showMsg("#edit-msg", err.message);
    }
  };

  $("#reset-pw").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api.post(`/api/users/${id}/reset-password`, formToObject(e.target));
      showMsg("#edit-msg", "Temporary password set. Share it securely.", "ok");
      e.target.reset();
      loadUsers();
    } catch (err) {
      showMsg("#edit-msg", err.message);
    }
  };
}

// ---------- audit log (admin) ----------

async function auditView(view) {
  view.innerHTML = `
    <h1>Audit log</h1>
    <div class="card">
      <div class="row">
        <div><label for="a-action">Action starts with</label><input id="a-action" placeholder="e.g. project. or user."></div>
        <button class="secondary" id="a-search" type="button">Filter</button>
      </div>
      <div id="audit-table"></div>
    </div>`;
  const load = async () => {
    const params = new URLSearchParams({ limit: "200" });
    if ($("#a-action").value.trim()) params.set("action", $("#a-action").value.trim());
    const rows = await api.get(`/api/audit?${params}`);
    $("#audit-table").innerHTML = `
      <table>
        <thead><tr><th>When</th><th>Who</th><th>Action</th><th>Object</th><th>Details</th></tr></thead>
        <tbody>
          ${rows.map((r) => `
            <tr>
              <td>${fmtDate(r.created_at)}</td>
              <td>${esc(r.actor_email || "system")}</td>
              <td>${esc(r.action)}</td>
              <td>${esc(r.entity_type)} ${esc(r.entity_id || "")}</td>
              <td><code>${esc(JSON.stringify(r.details))}</code></td>
            </tr>`).join("") || `<tr><td colspan="5" class="muted">Nothing recorded.</td></tr>`}
        </tbody>
      </table>`;
  };
  $("#a-search").onclick = load;
  await load();
}

// ---------- roles & access matrix ----------

async function rolesView(view) {
  const m = await api.get("/api/meta/roles");
  const permissions = [...new Set(Object.values(m.project_roles).flatMap((r) => r.permissions))].sort();
  const tick = (ok) => (ok ? "✓" : "—");
  view.innerHTML = `
    <h1>Roles & access</h1>
    <div class="card">
      <h2>Project roles</h2>
      <p class="muted">Each person has one role per project. System administrators manage every project, but they
        do not label or approve clinical data unless they are also a member with that role.</p>
      <div style="overflow-x:auto">
      <table class="matrix">
        <thead><tr><th>Permission</th>${PROJECT_ROLES.map((r) => `<th>${esc(roleLabel(r))}</th>`).join("")}<th>Admin (non-member)</th></tr></thead>
        <tbody>
          ${permissions.map((p) => `
            <tr>
              <td><code>${esc(p)}</code></td>
              ${PROJECT_ROLES.map((r) => `<td>${tick(m.project_roles[r].permissions.includes(p))}</td>`).join("")}
              <td>${tick(m.admin_in_non_member_projects.includes(p))}</td>
            </tr>`).join("")}
        </tbody>
      </table>
      </div>
    </div>
    <div class="card">
      <h2>Profile types</h2>
      <ul>${Object.entries(m.professional_types).map(([k, v]) => `<li><strong>${esc(v)}</strong></li>`).join("")}</ul>
      <p class="muted">Only a doctor whose credentials an administrator has verified can be a clinical reviewer.</p>
    </div>
    <div class="card">
      <h2>System roles</h2>
      <ul>
        <li><strong>System administrator</strong>: manages users, creates projects, sees the audit log, manages every project.</li>
        <li><strong>Standard user</strong>: works only in the projects they are assigned to.</li>
      </ul>
    </div>`;
}

// ---------- my profile ----------

async function profileView(view) {
  const u = state.me.user;
  const mustChange = u.must_change_password;
  view.innerHTML = `
    <h1>My profile</h1>
    ${mustChange ? `<div class="notice warn">You are using a temporary password. Set a new one below before continuing.</div>` : ""}
    <div class="grid">
      <div class="card">
        <h2>Account</h2>
        <p><strong>${esc(u.full_name)}</strong><br><span class="muted">${esc(u.email)}</span></p>
        <p>Profile: ${esc(profLabel(u.professional_type))}
          ${u.credentials_verified ? badge("credentials verified", "ok") : badge("credentials not verified", "off")}</p>
        <p>Licence: ${esc(u.licence_number || "—")}</p>
        <p>System role: ${u.global_role === "admin" ? "System administrator" : "Standard user"}</p>
        <p class="muted">Profile type, licence and system role are set by an administrator.</p>
      </div>
      <div class="card">
        <h2>Edit details</h2>
        <div id="profile-msg"></div>
        <form id="profile-form">
          <label>Full name</label><input name="full_name" value="${esc(u.full_name)}" minlength="2" maxlength="150">
          <label>Specialty</label><input name="specialty" value="${esc(u.specialty || "")}">
          <label>Department</label><input name="department" value="${esc(u.department || "")}">
          <label>Institution</label><input name="institution" value="${esc(u.institution || "")}">
          <label>Phone</label><input name="phone" value="${esc(u.phone || "")}">
          <button type="submit">Save details</button>
        </form>
      </div>
    </div>
    <div class="card">
      <h2>Change password</h2>
      <div id="pw-msg"></div>
      <form id="pw-form">
        <div class="row">
          <div><label>Current password</label><input name="current_password" type="password" required autocomplete="current-password"></div>
          <div><label>New password (12+ characters, letters and numbers)</label><input name="new_password" type="password" required minlength="12" autocomplete="new-password"></div>
        </div>
        <button type="submit">Change password</button>
      </form>
    </div>`;

  $("#profile-form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api.patch("/api/auth/me", formToObject(e.target));
      await loadMe();
      showMsg("#profile-msg", "Details saved.", "ok");
    } catch (err) {
      showMsg("#profile-msg", err.message);
    }
  };

  $("#pw-form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      const res = await api.post("/api/auth/change-password", formToObject(e.target));
      api.setToken(res.access_token);
      await loadMe();
      showMsg("#pw-msg", "Password changed.", "ok");
      setTimeout(() => go("#/projects"), 500);
    } catch (err) {
      showMsg("#pw-msg", err.message);
    }
  };
}

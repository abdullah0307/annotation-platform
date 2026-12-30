"""Access control, profiles, user management and project management rules."""

from conftest import (
    ADMIN_EMAIL,
    NEW_PASSWORD,
    bearer,
    login_after_first_change,
    make_user,
    png_bytes,
    sign_in,
    upload,
)


def _me(client, token):
    return client.get("/api/auth/me", headers=bearer(token)).json()


# ---- Authentication ----------------------------------------------------------

def test_unauthenticated_requests_are_rejected(client):
    assert client.get("/api/users").status_code == 401
    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/auth/me", headers=bearer("not-a-token")).status_code == 401


def test_admin_has_system_permissions(client, admin_token):
    perms = _me(client, admin_token)["global_permissions"]
    assert {"users.manage", "audit.view", "projects.create", "projects.view_all"} <= set(perms)


def test_standard_user_cannot_administer(client, admin_token):
    make_user(client, admin_token, "std@test.org", full_name="Standard User", professional_type="researcher")
    token = login_after_first_change(client, "std@test.org")

    assert client.get("/api/users", headers=bearer(token)).status_code == 403
    assert client.get("/api/audit", headers=bearer(token)).status_code == 403
    assert client.post("/api/projects", headers=bearer(token),
                       json={"name": "Sneaky Project"}).status_code == 403
    assert _me(client, token)["global_permissions"] == []


def test_forced_password_change_blocks_other_endpoints(client, admin_token):
    make_user(client, admin_token, "forced@test.org", full_name="Forced Change")
    temp = sign_in(client, "forced@test.org", NEW_PASSWORD)

    blocked = client.get("/api/projects", headers=bearer(temp))
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == "password_change_required"
    assert client.get("/api/auth/me", headers=bearer(temp)).status_code == 200


def test_password_change_signs_out_old_sessions(client, admin_token):
    make_user(client, admin_token, "rotate@test.org", full_name="Rotate Pass")
    temp = sign_in(client, "rotate@test.org", NEW_PASSWORD)
    res = client.post("/api/auth/change-password", headers=bearer(temp),
                      json={"current_password": NEW_PASSWORD, "new_password": "Another-Pass-9999"})
    assert res.status_code == 200
    assert client.get("/api/auth/me", headers=bearer(temp)).status_code == 401
    assert client.get("/api/auth/me", headers=bearer(res.json()["access_token"])).status_code == 200


def test_wrong_password_is_rejected_with_generic_message(client):
    res = client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": "wrong-password-here"})
    assert res.status_code == 401
    assert res.json()["detail"] == "Invalid email or password"


# ---- Profiles ----------------------------------------------------------------

def test_users_cannot_self_grant_clinical_profile(client, admin_token):
    make_user(client, admin_token, "selfedit@test.org", full_name="Self Edit", professional_type="student")
    token = login_after_first_change(client, "selfedit@test.org")

    res = client.patch("/api/auth/me", headers=bearer(token), json={
        "professional_type": "doctor", "credentials_verified": True, "global_role": "admin",
        "specialty": "Radiology", "full_name": "Self Edited",
    })
    assert res.status_code == 200
    body = res.json()
    assert body["professional_type"] == "student"
    assert body["credentials_verified"] is False
    assert body["global_role"] == "user"
    assert body["specialty"] == "Radiology"
    assert body["full_name"] == "Self Edited"


# ---- User management ---------------------------------------------------------

def test_duplicate_email_and_weak_password_are_rejected(client, admin_token):
    make_user(client, admin_token, "dupe@test.org", full_name="First Copy")
    again = client.post("/api/users", headers=bearer(admin_token), json={
        "email": "DUPE@test.org", "password": NEW_PASSWORD, "full_name": "Second Copy"})
    assert again.status_code == 409

    weak = client.post("/api/users", headers=bearer(admin_token), json={
        "email": "weak@test.org", "password": "short1", "full_name": "Weak Password"})
    assert weak.status_code == 422


def test_deactivation_revokes_access_immediately(client, admin_token):
    leaver = make_user(client, admin_token, "leaver@test.org", full_name="Leaving Soon")
    token = login_after_first_change(client, "leaver@test.org")
    assert client.get("/api/auth/me", headers=bearer(token)).status_code == 200

    res = client.patch(f"/api/users/{leaver['id']}", headers=bearer(admin_token), json={"is_active": False})
    assert res.status_code == 200
    assert client.get("/api/auth/me", headers=bearer(token)).status_code == 401
    assert client.post("/api/auth/login", json={"email": "leaver@test.org", "password": "Own" + NEW_PASSWORD}).status_code == 401


def test_admin_cannot_remove_own_admin_access(client, admin_token):
    my_id = _me(client, admin_token)["user"]["id"]
    res = client.patch(f"/api/users/{my_id}", headers=bearer(admin_token), json={"global_role": "user"})
    assert res.status_code == 409


def test_directory_is_for_managers_and_hides_contact_details(client, admin_token):
    make_user(client, admin_token, "dirperson@test.org", full_name="Directory Person Zed", professional_type="doctor")
    lead = make_user(client, admin_token, "dirlead@test.org", full_name="Directory Lead", professional_type="researcher")
    make_user(client, admin_token, "diranno@test.org", full_name="Directory Annotator", professional_type="student")
    client.post("/api/projects", headers=bearer(admin_token), json={
        "name": "Directory Access Study", "modality": "2D", "manager_id": lead["id"]})

    annotator = login_after_first_change(client, "diranno@test.org")
    assert client.get("/api/users/directory", headers=bearer(annotator),
                      params={"q": "zed"}).status_code == 403

    manager = login_after_first_change(client, "dirlead@test.org")
    res = client.get("/api/users/directory", headers=bearer(manager), params={"q": "directory person zed"})
    assert res.status_code == 200
    rows = res.json()
    assert rows and "email" not in rows[0] and "password_hash" not in rows[0]


def test_required_fields_cannot_be_cleared(client, admin_token):
    user = make_user(client, admin_token, "nullcheck@test.org", full_name="Null Check Person")
    res = client.patch(f"/api/users/{user['id']}", headers=bearer(admin_token), json={"full_name": None})
    assert res.status_code == 422
    res = client.patch(f"/api/users/{user['id']}", headers=bearer(admin_token), json={"is_active": None})
    assert res.status_code == 422


# ---- Project roles and membership -------------------------------------------

def test_reviewer_role_requires_verified_doctor(client, admin_token):
    manager = make_user(client, admin_token, "mgr1@test.org", full_name="Project Lead", professional_type="researcher")
    nurse = make_user(client, admin_token, "nurse1@test.org", full_name="Nurse Reviewer", professional_type="clinical_staff")
    doctor = make_user(client, admin_token, "doc1@test.org", full_name="Dr Unverified", professional_type="doctor")

    project = client.post("/api/projects", headers=bearer(admin_token), json={
        "name": "Chest X-ray Study", "modality": "2D", "manager_id": manager["id"]}).json()
    pid = project["id"]

    assert client.put(f"/api/projects/{pid}/members/{nurse['id']}", headers=bearer(admin_token),
                      json={"role": "reviewer"}).status_code == 422
    assert client.put(f"/api/projects/{pid}/members/{doctor['id']}", headers=bearer(admin_token),
                      json={"role": "reviewer"}).status_code == 422

    verified = client.patch(f"/api/users/{doctor['id']}", headers=bearer(admin_token),
                            json={"credentials_verified": True, "licence_number": "MED-12345"})
    assert verified.status_code == 200
    assert client.put(f"/api/projects/{pid}/members/{doctor['id']}", headers=bearer(admin_token),
                      json={"role": "reviewer"}).status_code == 200


def test_project_roles_limit_what_people_can_do(client, admin_token):
    manager = make_user(client, admin_token, "mgr2@test.org", full_name="Manager Two", professional_type="researcher")
    annotator = make_user(client, admin_token, "annot2@test.org", full_name="Annotator Two", professional_type="student")
    pid = client.post("/api/projects", headers=bearer(admin_token), json={
        "name": "Brain MRI Study", "modality": "3D", "manager_id": manager["id"]}).json()["id"]

    mgr_token = login_after_first_change(client, "mgr2@test.org")
    assert client.put(f"/api/projects/{pid}/members/{annotator['id']}", headers=bearer(mgr_token),
                      json={"role": "annotator"}).status_code == 200

    ann_token = login_after_first_change(client, "annot2@test.org")
    project_view = client.get(f"/api/projects/{pid}", headers=bearer(ann_token)).json()
    assert project_view["my_role"] == "annotator"
    assert "data.annotate" in project_view["my_permissions"]
    assert "project.manage" not in project_view["my_permissions"]

    assert client.get(f"/api/projects/{pid}/members", headers=bearer(ann_token)).status_code == 403
    assert client.patch(f"/api/projects/{pid}", headers=bearer(ann_token),
                        json={"name": "Hijacked"}).status_code == 403
    assert upload(client, ann_token, pid, [("scan.png", png_bytes(1))]).status_code == 403
    assert any(p["id"] == pid for p in client.get("/api/projects", headers=bearer(ann_token)).json())


def test_non_members_cannot_see_projects(client, admin_token):
    manager = make_user(client, admin_token, "mgr3@test.org", full_name="Manager Three", professional_type="researcher")
    make_user(client, admin_token, "outsider@test.org", full_name="Outsider Person", professional_type="other")
    pid = client.post("/api/projects", headers=bearer(admin_token), json={
        "name": "Private Skin Study", "modality": "2D", "manager_id": manager["id"]}).json()["id"]

    outsider = login_after_first_change(client, "outsider@test.org")
    assert client.get(f"/api/projects/{pid}", headers=bearer(outsider)).status_code == 404
    assert all(p["id"] != pid for p in client.get("/api/projects", headers=bearer(outsider)).json())


def test_admin_manages_projects_without_clinical_actions(client, admin_token):
    manager = make_user(client, admin_token, "mgr4@test.org", full_name="Manager Four", professional_type="researcher")
    pid = client.post("/api/projects", headers=bearer(admin_token), json={
        "name": "Admin View Study", "modality": "mixed", "manager_id": manager["id"]}).json()["id"]

    view = client.get(f"/api/projects/{pid}", headers=bearer(admin_token)).json()
    assert view["my_role"] is None
    assert "project.manage" in view["my_permissions"]
    assert "data.annotate" not in view["my_permissions"]
    assert "data.review" not in view["my_permissions"]


def test_last_manager_cannot_be_removed_or_demoted(client, admin_token):
    manager = make_user(client, admin_token, "mgr5@test.org", full_name="Manager Five", professional_type="researcher")
    pid = client.post("/api/projects", headers=bearer(admin_token), json={
        "name": "Single Lead Study", "modality": "2D", "manager_id": manager["id"]}).json()["id"]

    assert client.delete(f"/api/projects/{pid}/members/{manager['id']}",
                         headers=bearer(admin_token)).status_code == 409
    assert client.put(f"/api/projects/{pid}/members/{manager['id']}", headers=bearer(admin_token),
                      json={"role": "viewer"}).status_code == 409


# ---- Data upload -------------------------------------------------------------

def test_upload_checks_type_and_duplicates(client, admin_token):
    manager = make_user(client, admin_token, "mgr6@test.org", full_name="Manager Six", professional_type="researcher")
    pid = client.post("/api/projects", headers=bearer(admin_token), json={
        "name": "Upload Rules Study", "modality": "2D", "manager_id": manager["id"]}).json()["id"]
    mgr_token = login_after_first_change(client, "mgr6@test.org")

    res = upload(client, mgr_token, pid, [
        ("a.png", png_bytes(1)),
        ("a_copy.png", png_bytes(1)),   # same bytes -> duplicate
        ("virus.exe", b"MZ" + b"0" * 32),
        ("series/slice001.dcm", png_bytes(2)),
    ])
    assert res.status_code == 201, res.text
    body = res.json()
    assert sorted(i["filename"] for i in body["uploaded"]) == ["a.png", "slice001.dcm"]
    reasons = {s["filename"]: s["reason"] for s in body["skipped"]}
    assert reasons["a_copy.png"].startswith("Duplicate")
    assert reasons["virus.exe"] == "Unsupported file type"

    again = upload(client, mgr_token, pid, [("later.png", png_bytes(1))]).json()
    assert again["uploaded"] == [] and again["skipped"][0]["reason"].startswith("Duplicate")

    items = client.get(f"/api/projects/{pid}/items", headers=bearer(mgr_token)).json()
    assert len(items) == 2
    assert {i["kind"] for i in items} == {"image", "dicom"}


def test_archived_project_is_read_only(client, admin_token):
    manager = make_user(client, admin_token, "mgr7@test.org", full_name="Manager Seven", professional_type="researcher")
    pid = client.post("/api/projects", headers=bearer(admin_token), json={
        "name": "Archive Study", "modality": "2D", "manager_id": manager["id"]}).json()["id"]
    mgr_token = login_after_first_change(client, "mgr7@test.org")

    assert client.patch(f"/api/projects/{pid}", headers=bearer(mgr_token),
                        json={"status": "archived"}).status_code == 200
    assert upload(client, mgr_token, pid, [("late.png", png_bytes(7))]).status_code == 409
    assert client.patch(f"/api/projects/{pid}", headers=bearer(mgr_token),
                        json={"name": "Renamed While Archived"}).status_code == 409
    assert client.patch(f"/api/projects/{pid}", headers=bearer(mgr_token),
                        json={"status": "active"}).status_code == 200


# ---- Audit and roles --------------------------------------------------------

def test_audit_log_is_admin_only_and_records_changes(client, admin_token):
    assert client.get("/api/audit", headers=bearer(admin_token)).status_code == 200
    rows = client.get("/api/audit", headers=bearer(admin_token), params={"action": "project."}).json()
    assert any(r["action"] == "project.create" for r in rows)
    assert all("details" in r for r in rows)


def test_roles_matrix_is_exposed(client, admin_token):
    matrix = client.get("/api/meta/roles", headers=bearer(admin_token)).json()
    assert "data.review" in matrix["project_roles"]["reviewer"]["permissions"]
    assert "data.review" not in matrix["project_roles"]["manager"]["permissions"]
    assert "doctor" in matrix["professional_types"]

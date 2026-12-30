"""Annotation workspace: task types, saving labels and shapes, and the rules around them."""

from conftest import bearer, login_after_first_change, make_user, png_bytes, upload


def _setup(client, admin_token, tag, task):
    lead = make_user(client, admin_token, f"lead-{tag}@test.org", full_name=f"Lead {tag}",
                     professional_type="researcher")
    worker = make_user(client, admin_token, f"worker-{tag}@test.org", full_name=f"Worker {tag}",
                       professional_type="student")
    watcher = make_user(client, admin_token, f"watch-{tag}@test.org", full_name=f"Watcher {tag}",
                        professional_type="other")
    pid = client.post("/api/projects", headers=bearer(admin_token), json={
        "name": f"Annotation {tag}", "modality": "2D", "manager_id": lead["id"]}).json()["id"]
    assert client.put(f"/api/projects/{pid}/members/{worker['id']}", headers=bearer(admin_token),
                      json={"role": "annotator"}).status_code == 200
    assert client.put(f"/api/projects/{pid}/members/{watcher['id']}", headers=bearer(admin_token),
                      json={"role": "viewer"}).status_code == 200

    lead_token = login_after_first_change(client, f"lead-{tag}@test.org")
    worker_token = login_after_first_change(client, f"worker-{tag}@test.org")
    watcher_token = login_after_first_change(client, f"watch-{tag}@test.org")
    cat = client.post(f"/api/projects/{pid}/classes", headers=bearer(lead_token),
                      json={"name": "Cat", "colour": "#dc2626"}).json()["id"]
    dog = client.post(f"/api/projects/{pid}/classes", headers=bearer(lead_token),
                      json={"name": "Dog", "colour": "#2563eb"}).json()["id"]
    assert client.put(f"/api/projects/{pid}/task", headers=bearer(lead_token),
                      json={"task_type": task}).status_code == 200
    item = upload(client, lead_token, pid, [(f"img-{tag}.png", png_bytes(1))]).json()["uploaded"][0]["id"]
    return {"pid": pid, "lead": lead_token, "worker": worker_token, "watcher": watcher_token,
            "cat": cat, "dog": dog, "item": item}


def _url(s, item=None):
    return f"/api/projects/{s['pid']}/items/{item or s['item']}/annotations"


def test_only_managers_choose_the_annotation_type(client, admin_token):
    s = _setup(client, admin_token, "task1", "detection")
    res = client.put(f"/api/projects/{s['pid']}/task", headers=bearer(s["worker"]), json={"task_type": "polygon"})
    assert res.status_code == 403
    assert client.get(f"/api/projects/{s['pid']}/task", headers=bearer(s["worker"])).json()["task_type"] == "detection"
    assert client.put(f"/api/projects/{s['pid']}/task", headers=bearer(s["lead"]),
                      json={"task_type": "segmentation-by-hand"}).status_code == 422


def test_boxes_are_saved_returned_and_replaced(client, admin_token):
    s = _setup(client, admin_token, "box1", "detection")
    box = {"label_id": s["cat"], "geometry": {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}}
    res = client.put(_url(s), headers=bearer(s["worker"]), json={"shapes": [box]})
    assert res.status_code == 200 and res.json()["saved"] == 1
    got = client.get(_url(s), headers=bearer(s["worker"])).json()
    assert got["shapes"] == [{"label_id": s["cat"], "geometry": {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}}]
    client.put(_url(s), headers=bearer(s["worker"]), json={"shapes": []})
    assert client.get(_url(s), headers=bearer(s["worker"])).json()["shapes"] == []


def test_boxes_must_be_valid_and_inside_the_image(client, admin_token):
    s = _setup(client, admin_token, "geo1", "detection")
    outside = {"label_id": s["cat"], "geometry": {"x": 0.9, "y": 0.1, "w": 0.3, "h": 0.2}}
    empty = {"label_id": s["cat"], "geometry": {"x": 0.1, "y": 0.1, "w": 0.0, "h": 0.2}}
    stray_label = {"label_id": s["cat"] + 10000, "geometry": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}}
    assert client.put(_url(s), headers=bearer(s["worker"]), json={"shapes": [outside]}).status_code == 422
    assert client.put(_url(s), headers=bearer(s["worker"]), json={"shapes": [empty]}).status_code == 422
    assert client.put(_url(s), headers=bearer(s["worker"]), json={"shapes": [stray_label]}).status_code == 422
    assert client.put(_url(s), headers=bearer(s["worker"]), json={"class_id": s["cat"]}).status_code == 422
    # A rejected save changes nothing
    assert client.get(_url(s), headers=bearer(s["worker"])).json()["shapes"] == []


def test_classification_gives_one_label_per_image(client, admin_token):
    s = _setup(client, admin_token, "cls1", "classification")
    assert client.put(_url(s), headers=bearer(s["worker"]), json={"class_id": s["dog"]}).json()["saved"] == 1
    got = client.get(_url(s), headers=bearer(s["worker"])).json()
    assert got["class_id"] == s["dog"] and got["shapes"] == []
    ws = client.get(f"/api/projects/{s['pid']}/workspace", headers=bearer(s["worker"])).json()
    assert ws["items"][0]["annotated"] is True
    with_shape = {"class_id": s["dog"], "shapes": [{"label_id": s["cat"],
                                                    "geometry": {"x": 0.1, "y": 0.1, "w": 0.1, "h": 0.1}}]}
    assert client.put(_url(s), headers=bearer(s["worker"]), json=with_shape).status_code == 422
    assert client.put(_url(s), headers=bearer(s["worker"]), json={"class_id": None}).json()["saved"] == 0
    assert client.get(_url(s), headers=bearer(s["worker"])).json()["class_id"] is None


def test_polygons_need_three_valid_corners(client, admin_token):
    s = _setup(client, admin_token, "poly1", "polygon")
    two = {"label_id": s["cat"], "geometry": {"points": [[0.1, 0.1], [0.5, 0.5]]}}
    bad = {"label_id": s["cat"], "geometry": {"points": [[0.1, 0.1], [1.5, 0.1], [0.3, 0.6]]}}
    good = {"label_id": s["cat"], "geometry": {"points": [[0.1, 0.1], [0.5, 0.1], [0.3, 0.6]]}}
    assert client.put(_url(s), headers=bearer(s["worker"]), json={"shapes": [two]}).status_code == 422
    assert client.put(_url(s), headers=bearer(s["worker"]), json={"shapes": [bad]}).status_code == 422
    assert client.put(_url(s), headers=bearer(s["worker"]), json={"shapes": [good]}).json()["saved"] == 1


def test_keypoints_need_coordinates_inside_the_image(client, admin_token):
    s = _setup(client, admin_token, "kp1", "keypoint")
    point = {"label_id": s["dog"], "geometry": {"x": 0.25, "y": 0.75}}
    missing_y = {"label_id": s["dog"], "geometry": {"x": 0.25}}
    assert client.put(_url(s), headers=bearer(s["worker"]), json={"shapes": [missing_y]}).status_code == 422
    assert client.put(_url(s), headers=bearer(s["worker"]), json={"shapes": [point]}).json()["saved"] == 1


def test_viewers_volumes_and_archived_projects_are_read_only(client, admin_token):
    s = _setup(client, admin_token, "ro1", "detection")
    box = {"label_id": s["cat"], "geometry": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}}
    assert client.put(_url(s), headers=bearer(s["watcher"]), json={"shapes": [box]}).status_code == 403

    dicom = upload(client, s["lead"], s["pid"], [("scan.dcm", b"DICM" + b"0" * 64)]).json()["uploaded"][0]["id"]
    assert client.put(_url(s, dicom), headers=bearer(s["worker"]), json={"shapes": []}).status_code == 409

    assert client.patch(f"/api/projects/{s['pid']}", headers=bearer(s["lead"]),
                        json={"status": "archived"}).status_code == 200
    assert client.put(_url(s), headers=bearer(s["worker"]), json={"shapes": [box]}).status_code == 409
    ws = client.get(f"/api/projects/{s['pid']}/workspace", headers=bearer(s["watcher"])).json()
    assert ws["can_annotate"] is False


def test_workspace_tracks_progress_and_locks_the_task_type(client, admin_token):
    s = _setup(client, admin_token, "ws1", "detection")
    ws = client.get(f"/api/projects/{s['pid']}/workspace", headers=bearer(s["worker"])).json()
    assert ws["task_type"] == "detection" and ws["can_annotate"] is True
    assert [i["annotated"] for i in ws["items"]] == [False]
    box = {"label_id": s["cat"], "geometry": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}}
    client.put(_url(s), headers=bearer(s["worker"]), json={"shapes": [box]})
    ws = client.get(f"/api/projects/{s['pid']}/workspace", headers=bearer(s["worker"])).json()
    assert ws["items"][0]["annotated"] is True
    assert client.put(f"/api/projects/{s['pid']}/task", headers=bearer(s["lead"]),
                      json={"task_type": "polygon"}).status_code == 409


def test_labels_in_use_are_protected_and_deleted_images_take_their_labels(client, admin_token):
    s = _setup(client, admin_token, "del1", "detection")
    box = {"label_id": s["dog"], "geometry": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}}
    client.put(_url(s), headers=bearer(s["worker"]), json={"shapes": [box]})
    assert client.delete(f"/api/projects/{s['pid']}/classes/{s['dog']}",
                         headers=bearer(s["lead"])).status_code == 409
    assert client.delete(f"/api/projects/{s['pid']}/items/{s['item']}",
                         headers=bearer(s["lead"])).status_code == 204
    assert client.delete(f"/api/projects/{s['pid']}/classes/{s['dog']}",
                         headers=bearer(s["lead"])).status_code == 204

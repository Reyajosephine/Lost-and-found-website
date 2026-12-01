from tests.conftest import create_test_user, make_png_bytes


def test_public_items_never_leak_private_details_or_reporter_pii(test_ctx):
    client = test_ctx["client"]
    _reporter, rep_hdr = create_test_user(
        test_ctx, email="finder@college.edu", full_name="Alice Finder"
    )
    _other, other_hdr = create_test_user(
        test_ctx, email="viewer@college.edu", full_name="Bob Viewer"
    )
    _admin, adm_hdr = create_test_user(
        test_ctx, email="mod@college.edu", role="admin", user_type="staff"
    )

    cats = client.get("/api/categories", headers=rep_hdr).json()
    cat_id = cats[0]["id"]

    # Found item requires photo; includes sensitive private details
    res = client.post(
        "/api/items/found",
        headers=rep_hdr,
        data={
            "item_name": "Silver Laptop Charger",
            "category_id": cat_id,
            "description": "Found a USB-C laptop power brick near the cafeteria.",
            "found_location": "Main Cafeteria",
            "found_date": "2026-11-30",
            "found_time": "10:30 AM",
            "current_item_location": "SECRET_LOCKER_99",
            "exact_location": "SECRET_TABLE_42",
            "phone_number": "9998887776",
            "private_identifying_details": "SECRET_SERIAL_XYZ123",
        },
        files={"photo": ("charger.png", make_png_bytes(), "image/png")},
    )
    assert res.status_code == 201
    item_id = res.json()["id"]

    # Pending review item shouldn't appear publicly before admin approval
    browse_before = client.get("/api/items", headers=other_hdr).json()
    assert browse_before["total"] == 0

    # Admin approves item
    mod_res = client.patch(
        f"/api/admin/reports/{item_id}",
        headers=adm_hdr,
        json={"action": "approve"},
    )
    assert mod_res.status_code == 200

    # Other student browses & views item detail -> MUST NEVER see private fields or reporter email/phone
    browse_after = client.get("/api/items", headers=other_hdr).json()
    assert browse_after["total"] == 1
    public_text = str(browse_after).lower()
    for secret in ("secret_locker_99", "secret_table_42", "9998887776", "secret_serial_xyz123", "finder@college.edu"):
        assert secret not in public_text

    detail_other = client.get(f"/api/items/{item_id}", headers=other_hdr)
    assert detail_other.status_code == 200
    detail_json = detail_other.json()
    assert "private_details" not in detail_json
    assert "reporter_email" not in detail_json
    assert "phone_number" not in str(detail_json)
    assert "current_storage_location" not in str(detail_json)

    # Other student cannot edit or delete reporter's item
    assert (
        client.patch(
            f"/api/items/{item_id}",
            headers=other_hdr,
            json={"item_name": "Hijacked Name"},
        ).status_code
        == 403
    )
    assert client.delete(f"/api/items/{item_id}", headers=other_hdr).status_code == 403

    # Owner CAN see their own private details
    detail_owner = client.get(f"/api/items/{item_id}", headers=rep_hdr).json()
    assert detail_owner["private_details"]["current_storage_location"] == "SECRET_LOCKER_99"

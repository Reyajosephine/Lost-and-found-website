from app.middleware.rate_limit import rate_limiter
from tests.conftest import create_test_user, make_png_bytes


def test_admin_rbac_super_admin_roles_return_code_and_malicious_uploads(test_ctx):
    client = test_ctx["client"]
    stu, stu_hdr = create_test_user(test_ctx, email="student_rbac@college.edu", role="student")
    _rep, rep_hdr = create_test_user(test_ctx, email="rep_rbac@college.edu", role="student")
    _adm, adm_hdr = create_test_user(test_ctx, email="admin_rbac@college.edu", role="admin", user_type="staff")
    _sup, sup_hdr = create_test_user(
        test_ctx, email="super_rbac@college.edu", role="super_admin", user_type="staff"
    )

    # Students blocked from all admin endpoints including audit logs
    for ep in ("/api/admin/dashboard", "/api/admin/reports", "/api/admin/users", "/api/admin/audit-logs"):
        assert client.get(ep, headers=stu_hdr).status_code == 403

    # Regular admin cannot promote user roles (requires super_admin)
    assert (
        client.patch(
            f"/api/admin/users/{stu.id}/role",
            headers=adm_hdr,
            json={"role": "admin"},
        ).status_code
        == 403
    )

    # Super-admin CAN promote user role
    prom = client.patch(
        f"/api/admin/users/{stu.id}/role",
        headers=sup_hdr,
        json={"role": "admin"},
    )
    assert prom.status_code == 200
    assert prom.json()["role"] == "admin"

    # Malicious non-image file disguised as .jpg is rejected by magic-byte check
    cat_id = client.get("/api/categories", headers=rep_hdr).json()[0]["id"]
    bad_upload = client.post(
        "/api/items/found",
        headers=rep_hdr,
        data={
            "item_name": "Fake Image Test",
            "category_id": cat_id,
            "description": "Testing spoofed upload payload rejection.",
            "found_location": "Lab 1",
            "found_date": "2026-11-30",
            "found_time": "9:00 AM",
            "current_item_location": "Desk",
        },
        files={"photo": ("evil.jpg", b"<html><script>alert(1)</script></html>", "image/jpeg")},
    )
    assert bad_upload.status_code == 415

    # Valid upload + full Return Verification workflow with one-time code
    good_item = client.post(
        "/api/items/found",
        headers=rep_hdr,
        data={
            "item_name": "Campus ID Card",
            "category_id": cat_id,
            "description": "Found green student ID holder at gym.",
            "found_location": "Sports Complex",
            "found_date": "2026-11-30",
            "found_time": "4:00 PM",
            "current_item_location": "Security Office",
        },
        files={"photo": ("id.png", make_png_bytes(), "image/png")},
    ).json()
    client.patch(f"/api/admin/reports/{good_item['id']}", headers=adm_hdr, json={"action": "approve"})

    # Second student claims item
    _clm2, clm2_hdr = create_test_user(test_ctx, email="owner_id@college.edu")
    claim = client.post(
        "/api/claims",
        headers=clm2_hdr,
        data={"item_id": good_item["id"], "ownership_explanation": "My student ID card with blue lanyard."},
    ).json()
    client.post(f"/api/admin/claims/{claim['id']}/approve", headers=adm_hdr, json={"notes": "Verified ID"})

    # Schedule return -> generates 8-char code
    sched = client.post(
        "/api/admin/returns",
        headers=adm_hdr,
        json={"claim_id": claim["id"], "collection_location": "Security Office Counter 1"},
    )
    assert sched.status_code == 201
    ret_id = sched.json()["id"]
    code = sched.json()["verification_code"]

    # Wrong code fails
    assert (
        client.post(
            f"/api/admin/returns/{ret_id}/verify",
            headers=adm_hdr,
            json={"verification_code": "WRONGCODE"},
        ).status_code
        == 400
    )

    # Correct code completes return & marks item + claim returned
    ok_ret = client.post(
        f"/api/admin/returns/{ret_id}/verify",
        headers=adm_hdr,
        json={"verification_code": code},
    )
    assert ok_ret.status_code == 200
    assert client.get(f"/api/items/{good_item['id']}", headers=clm2_hdr).json()["status"] == "returned"
    assert client.get(f"/api/claims/{claim['id']}", headers=clm2_hdr).json()["status"] == "returned"


def test_rate_limiter_enforces_429(test_ctx):
    client = test_ctx["client"]
    rate_limiter.reset()
    # Auth login route uses settings.RATE_LIMIT_AUTH_PER_MINUTE (overridden to 200 in conftest, let's test limiter directly)
    for _ in range(5):
        allowed, _ = rate_limiter.check("test_scope", "1.2.3.4", limit=5, window_seconds=60)
        assert allowed is True
    allowed, retry = rate_limiter.check("test_scope", "1.2.3.4", limit=5, window_seconds=60)
    assert allowed is False
    assert retry >= 1
    assert client.get("/api/health").status_code == 200

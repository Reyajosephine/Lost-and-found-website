from tests.conftest import create_test_user


def test_register_enforces_college_domain_and_blocks_admin_escalation(test_ctx):
    client = test_ctx["client"]

    # Non-college email rejected
    r1 = client.post(
        "/api/auth/register",
        json={
            "full_name": "Outsider User",
            "email": "outsider@gmail.com",
            "password": "StrongPass123",
            "confirm_password": "StrongPass123",
            "department": "CS",
            "year_of_study": "2nd Year",
            "user_type": "student",
        },
    )
    assert r1.status_code == 400
    assert "approved college email" in r1.json()["detail"].lower()

    # Attempt to pass role=admin in registration payload (must fail or be ignored; user_type restricts to student|staff)
    r2 = client.post(
        "/api/auth/register",
        json={
            "full_name": "Valid Student",
            "email": "student1@college.edu",
            "password": "StrongPass123",
            "confirm_password": "StrongPass123",
            "department": "Computer Science",
            "year_of_study": "3rd Year",
            "user_type": "student",
            "role": "super_admin",
        },
    )
    assert r2.status_code == 201
    assert r2.json()["user"]["role"] == "student"
    assert r2.json()["requires_email_verification"] is True

    # Duplicate registration rejected
    r3 = client.post(
        "/api/auth/register",
        json={
            "full_name": "Valid Student",
            "email": "student1@college.edu",
            "password": "StrongPass123",
            "confirm_password": "StrongPass123",
            "department": "Computer Science",
            "year_of_study": "3rd Year",
            "user_type": "student",
        },
    )
    assert r3.status_code == 409


def test_unverified_email_blocked_and_admin_login_restricted(test_ctx):
    client = test_ctx["client"]

    # Unverified student cannot log in
    create_test_user(
        test_ctx,
        email="unverified@college.edu",
        confirmed=False,
        account_status="pending_verification",
    )
    r_login = client.post(
        "/api/auth/login",
        json={"email": "unverified@college.edu", "password": "StrongPass123"},
    )
    assert r_login.status_code == 403

    # Verified student cannot log into admin portal
    _stu, stu_hdr = create_test_user(test_ctx, email="verified@college.edu", role="student")
    r_stu_admin = client.post(
        "/api/auth/admin-login",
        json={"email": "verified@college.edu", "password": "StrongPass123"},
    )
    assert r_stu_admin.status_code == 403

    # Admin login succeeds and writes audit log
    _adm, adm_hdr = create_test_user(
        test_ctx, email="admin@college.edu", role="admin", user_type="staff"
    )
    r_adm = client.post(
        "/api/auth/admin-login",
        json={"email": "admin@college.edu", "password": "StrongPass123"},
    )
    assert r_adm.status_code == 200
    assert r_adm.json()["user"]["role"] == "admin"

    logs = client.get("/api/admin/audit-logs", headers=adm_hdr)
    assert logs.status_code == 200
    assert any(l["action"] == "ADMIN_LOGIN" for l in logs.json())

    # Authenticated admin pages render cleanly (200)
    for page in ("/dashboard", "/browse", "/report-lost", "/report-found", "/my-activity", "/claims", "/messages", "/notifications", "/profile", "/admin/dashboard", "/admin/reports", "/admin/claims", "/admin/communication", "/admin/users", "/admin/returns", "/admin/analytics", "/admin/audit-logs", "/admin/settings"):
        assert client.get(page).status_code == 200

    # Clear cookies -> unauthenticated SSR pages redirect cleanly
    client.cookies.clear()
    assert client.get("/dashboard", follow_redirects=False).status_code == 302
    assert client.get("/admin/dashboard", follow_redirects=False).status_code == 302
    assert client.get("/login").status_code == 200
    assert client.get("/register").status_code == 200
    assert client.get("/admin/login").status_code == 200

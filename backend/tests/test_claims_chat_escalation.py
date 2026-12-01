from datetime import datetime, timedelta, timezone

from app.models import Claim
from app.services.escalation_service import escalate_timed_out_claims
from tests.conftest import create_test_user, make_png_bytes


def _setup_active_found_item(ctx, rep_hdr, adm_hdr, name="Blue Backpack"):
    client = ctx["client"]
    cat_id = client.get("/api/categories", headers=rep_hdr).json()[0]["id"]
    item = client.post(
        "/api/items/found",
        headers=rep_hdr,
        data={
            "item_name": name,
            "category_id": cat_id,
            "description": "Found a blue canvas backpack in Library Hall.",
            "found_location": "Central Library",
            "found_date": "2026-11-30",
            "found_time": "1:00 PM",
            "current_item_location": "Security Desk",
        },
        files={"photo": ("bag.png", make_png_bytes(), "image/png")},
    ).json()
    client.patch(f"/api/admin/reports/{item['id']}", headers=adm_hdr, json={"action": "approve"})
    return item["id"]


def test_consent_chat_security_and_evidence_access(test_ctx):
    client = test_ctx["client"]
    _rep, rep_hdr = create_test_user(test_ctx, email="rep@college.edu", full_name="Reporter User")
    _clm, clm_hdr = create_test_user(test_ctx, email="clm@college.edu", full_name="Claimant User")
    _stranger, str_hdr = create_test_user(test_ctx, email="stranger@college.edu", full_name="Stranger User")
    _adm, adm_hdr = create_test_user(test_ctx, email="admin@college.edu", role="admin", user_type="staff")

    item_id = _setup_active_found_item(test_ctx, rep_hdr, adm_hdr)

    # Reporter cannot claim their own item
    assert (
        client.post(
            "/api/claims",
            headers=rep_hdr,
            data={"item_id": item_id, "ownership_explanation": "Trying to self-claim my own post."},
        ).status_code
        == 400
    )

    # Claimant submits claim with private evidence
    claim_res = client.post(
        "/api/claims",
        headers=clm_hdr,
        data={
            "item_id": item_id,
            "ownership_explanation": "It has my physics notebook and a brass zipper tag inside.",
            "lost_location": "Library 2nd floor",
            "identifying_features": "Brass zipper tag",
        },
        files={"proof": ("receipt.png", make_png_bytes(), "image/png")},
    )
    assert claim_res.status_code == 201
    claim_data = claim_res.json()
    claim_id = claim_data["id"]
    conv_id = claim_data["conversation_id"]
    evidence_url = claim_data["evidence"][0]["download_url"]

    # Duplicate active claim prevented
    dup_res = client.post(
        "/api/claims",
        headers=clm_hdr,
        data={"item_id": item_id, "ownership_explanation": "Duplicate claim attempt for same item."},
    )
    assert dup_res.status_code == 409

    # Private evidence download: claimant & admin allowed; reporter & stranger FORBIDDEN
    assert client.get(evidence_url, headers=clm_hdr).status_code == 200
    assert client.get(evidence_url, headers=str_hdr).status_code == 403
    assert client.get(evidence_url, headers=rep_hdr).status_code == 403
    assert client.get(evidence_url, headers=adm_hdr).status_code == 200

    # Chat is blocked until reporter accepts consent
    assert (
        client.post(
            f"/api/conversations/{conv_id}/messages",
            headers=clm_hdr,
            json={"content": "Hello before consent"},
        ).status_code
        == 403
    )

    # Claimant cannot forge reporter consent
    assert (
        client.post(
            f"/api/claims/{claim_id}/decision",
            headers=clm_hdr,
            json={"decision": "accept"},
        ).status_code
        == 403
    )

    # Reporter accepts consent -> chat opens
    accept_res = client.post(
        f"/api/claims/{claim_id}/decision",
        headers=rep_hdr,
        json={"decision": "accept"},
    )
    assert accept_res.status_code == 200
    assert accept_res.json()["status"] == "chat_active"

    # PII (email / phone) blocked in chat
    pii_res = client.post(
        f"/api/conversations/{conv_id}/messages",
        headers=clm_hdr,
        json={"content": "Call me at 555-123-4567 or email me@college.edu"},
    )
    assert pii_res.status_code == 400

    # Safe message succeeds
    msg_res = client.post(
        f"/api/conversations/{conv_id}/messages",
        headers=clm_hdr,
        json={"content": "Can we meet at the Student Center Security Desk at 3 PM?"},
    )
    assert msg_res.status_code == 201

    # Stranger cannot access or post to conversation
    assert client.get(f"/api/conversations/{conv_id}/messages", headers=str_hdr).status_code == 403
    assert (
        client.post(
            f"/api/conversations/{conv_id}/messages",
            headers=str_hdr,
            json={"content": "Sneaking into chat"},
        ).status_code
        == 403
    )


def test_decline_and_24h_timeout_escalation(test_ctx):
    client = test_ctx["client"]
    _rep, rep_hdr = create_test_user(test_ctx, email="rep2@college.edu")
    _clm1, clm1_hdr = create_test_user(test_ctx, email="clm1@college.edu")
    _clm2, clm2_hdr = create_test_user(test_ctx, email="clm2@college.edu")
    _adm, adm_hdr = create_test_user(test_ctx, email="adm2@college.edu", role="admin", user_type="staff")

    item1_id = _setup_active_found_item(test_ctx, rep_hdr, adm_hdr, "Scientific Calculator")
    item2_id = _setup_active_found_item(test_ctx, rep_hdr, adm_hdr, "Wireless Earbuds")

    # Case 1: Reporter declines -> admin_assistance_required
    c1 = client.post(
        "/api/claims",
        headers=clm1_hdr,
        data={"item_id": item1_id, "ownership_explanation": "Casio fx-991EX with my initials on back."},
    ).json()
    dec = client.post(
        f"/api/claims/{c1['id']}/decision",
        headers=rep_hdr,
        json={"decision": "decline"},
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "admin_assistance_required"
    assert dec.json()["conversation_status"] == "declined"

    # Direct message remains blocked
    assert (
        client.post(
            f"/api/conversations/{c1['conversation_id']}/messages",
            headers=clm1_hdr,
            json={"content": "Trying to message after decline"},
        ).status_code
        == 403
    )

    # Admin sees escalated thread in Communication Management and can post intervention
    comm = client.get("/api/admin/communications", headers=adm_hdr).json()
    assert any(t["id"] == c1["conversation_id"] for t in comm["threads"])
    adm_msg = client.post(
        f"/api/admin/communications/{c1['conversation_id']}/messages",
        headers=adm_hdr,
        json={"content": "Please bring proof of purchase to the Security Desk."},
    )
    assert adm_msg.status_code == 201

    # Case 2: 24-hour timeout automatic escalation
    c2 = client.post(
        "/api/claims",
        headers=clm2_hdr,
        data={"item_id": item2_id, "ownership_explanation": "Left earbud has a tiny scratch."},
    ).json()

    import uuid
    db = test_ctx["db_factory"]()
    claim_row = db.query(Claim).filter(Claim.id == uuid.UUID(c2["id"])).first()
    claim_row.response_deadline_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db.commit()
    escalated = escalate_timed_out_claims(db)
    db.close()

    assert escalated == 1
    refetched = client.get(f"/api/claims/{c2['id']}", headers=clm2_hdr).json()
    assert refetched["status"] == "admin_assistance_required"
    assert refetched["conversation_status"] == "escalated_to_admin"

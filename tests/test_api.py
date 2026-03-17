from __future__ import annotations

import json

import pytest


def test_health_endpoint(api_client):
    resp = api_client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_process_ticket_returns_201(api_client, sample_ticket):
    payload = {
        "ticket": {
            "subject": sample_ticket.subject,
            "body": sample_ticket.body,
            "customer_email": str(sample_ticket.customer_email),
        }
    }
    resp = api_client.post("/api/v1/tickets/", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert data["success"] is True
    assert "data" in data
    assert data["data"]["assigned_team"]


def test_process_ticket_invalid_email(api_client):
    payload = {
        "ticket": {
            "subject": "S",
            "body": "B",
            "customer_email": "not-valid",
        }
    }
    resp = api_client.post("/api/v1/tickets/", json=payload)
    assert resp.status_code == 422


def test_batch_endpoint(api_client):
    tickets = [
        {"subject": f"Issue {i}", "body": "Details.", "customer_email": f"u{i}@test.com"}
        for i in range(3)
    ]
    resp = api_client.post("/api/v1/tickets/batch", json={"tickets": tickets})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 3
    assert data["succeeded"] == 3


def test_batch_rejects_over_100_tickets(api_client):
    tickets = [
        {"subject": f"S{i}", "body": "B", "customer_email": f"u{i}@test.com"}
        for i in range(101)
    ]
    resp = api_client.post("/api/v1/tickets/batch", json={"tickets": tickets})
    assert resp.status_code == 422


def test_review_queue_empty(api_client):
    resp = api_client.get("/api/v1/review-queue/")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 0
    assert data["items"] == []


def test_review_queue_count(api_client):
    resp = api_client.get("/api/v1/review-queue/count")
    assert resp.status_code == 200
    assert "count" in resp.json()


def test_review_queue_delete_404_for_unknown(api_client):
    resp = api_client.delete("/api/v1/review-queue/nonexistent-id")
    assert resp.status_code == 404


def test_batch_file_upload_json(api_client, tmp_path):
    tickets = [
        {"subject": "Upload test", "body": "Testing file upload.", "customer_email": "file@test.com"}
    ]
    json_file = tmp_path / "upload.json"
    json_file.write_text(json.dumps(tickets))

    with open(json_file, "rb") as f:
        resp = api_client.post(
            "/api/v1/tickets/batch/file",
            files={"file": ("upload.json", f, "application/json")},
        )
    assert resp.status_code == 200
    assert resp.json()["total"] == 1

def test_create_review_flags_bare_except(client, auth_headers):
    code = "try:\n    risky()\nexcept:\n    pass\n"
    resp = client.post("/reviews", json={"code": code, "language": "python"}, headers=auth_headers)
    assert resp.status_code == 201
    body = resp.json()
    assert body["source"] == "rule_based"
    categories = [i["category"] for i in body["issues"]]
    assert "error-handling" in categories
    assert body["score"] < 100


def test_clean_code_scores_100(client, auth_headers):
    code = "def add(a: int, b: int) -> int:\n    return a + b\n"
    resp = client.post("/reviews", json={"code": code, "language": "python"}, headers=auth_headers)
    assert resp.status_code == 201
    assert resp.json()["score"] == 100.0
    assert resp.json()["issues"] == []


def test_list_reviews(client, auth_headers):
    client.post("/reviews", json={"code": "print('hi')", "language": "python"}, headers=auth_headers)
    resp = client.get("/reviews", headers=auth_headers)
    assert resp.status_code == 200
    assert len(resp.json()) == 1


def test_stats_endpoint(client, auth_headers):
    client.post("/reviews", json={"code": "print('hi')", "language": "python"}, headers=auth_headers)
    resp = client.get("/reviews/stats", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_reviews"] == 1
    assert "logging" in body["issues_by_category"]


def test_reviews_require_auth(client):
    resp = client.post("/reviews", json={"code": "print('hi')"})
    assert resp.status_code == 401

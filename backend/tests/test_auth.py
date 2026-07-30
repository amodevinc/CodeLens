def test_register_and_login(client):
    resp = client.post("/auth/register", json={"email": "a@example.com", "password": "password123"})
    assert resp.status_code == 201
    assert resp.json()["email"] == "a@example.com"

    resp = client.post("/auth/login", data={"username": "a@example.com", "password": "password123"})
    assert resp.status_code == 200
    assert "access_token" in resp.json()


def test_login_wrong_password(client):
    client.post("/auth/register", json={"email": "b@example.com", "password": "password123"})
    resp = client.post("/auth/login", data={"username": "b@example.com", "password": "wrong"})
    assert resp.status_code == 401


def test_duplicate_registration_rejected(client):
    client.post("/auth/register", json={"email": "c@example.com", "password": "password123"})
    resp = client.post("/auth/register", json={"email": "c@example.com", "password": "password123"})
    assert resp.status_code == 400


def test_me_requires_auth(client):
    resp = client.get("/auth/me")
    assert resp.status_code == 401

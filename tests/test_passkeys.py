"""Passkeys: add one with your password, then sign in with it alone. A fake phone signs like a real one."""
import base64
import hashlib
import json
import os

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from conftest import PASSWORD


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class Phone:
    def __init__(self, rp="localhost", origin="http://localhost"):
        self.key, self.id, self.rp, self.origin, self.count = ec.generate_private_key(ec.SECP256R1()), os.urandom(16), rp, origin, 0

    def _cd(self, kind, challenge):
        return json.dumps({"type": kind, "challenge": challenge, "origin": self.origin}).encode()

    def create(self, challenge, name="iPhone"):
        cd = self._cd("webauthn.create", challenge)
        ad = hashlib.sha256(self.rp.encode()).digest() + bytes([0x45]) + (0).to_bytes(4, "big") + bytes(16) + len(self.id).to_bytes(2, "big") + self.id
        spki = self.key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        return {"id": b64(self.id), "client_data": b64(cd), "auth_data": b64(ad), "public_key": b64(spki), "alg": -7, "name": name}

    def get(self, challenge, flags=0x05):
        cd = self._cd("webauthn.get", challenge)
        ad = hashlib.sha256(self.rp.encode()).digest() + bytes([flags]) + self.count.to_bytes(4, "big")
        sig = self.key.sign(ad + hashlib.sha256(cd).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": b64(self.id), "client_data": b64(cd), "auth_data": b64(ad), "signature": b64(sig)}


def _add(client, phone):
    r = client.post("/api/me/passkeys/start", json={"password": PASSWORD})
    assert r.status_code == 200, r.text
    r = client.post("/api/me/passkeys", json=phone.create(r.json()["challenge"]))
    assert r.status_code == 201, r.text
    return r.json()["passkeys"]


def _sign_in(client, phone, **kw):
    return client.post("/api/passkey/login", json=phone.get(client.post("/api/passkey/start", json={}).json()["challenge"], **kw))


def test_add_a_passkey_then_sign_in_with_it_alone(client):
    phone = Phone()
    assert [p["name"] for p in _add(client, phone)] == ["iPhone"]
    client.post("/api/logout", json={})
    assert client.get("/api/session").json()["user"] is None
    assert _sign_in(client, phone).status_code == 200
    assert client.get("/api/session").json()["user"]["username"] == "admin"


def test_passkey_skips_the_two_step_code_and_the_password_lockout(client):
    phone = Phone()
    _add(client, phone)
    client.post("/api/logout", json={})
    for _ in range(6):   # someone guessing locks the password
        client.post("/api/login", json={"username": "admin", "password": "wrong guess here"})
    assert client.post("/api/login", json={"username": "admin", "password": PASSWORD}).status_code == 429
    assert _sign_in(client, phone).status_code == 200   # the owner still gets in


def test_adding_needs_the_password(client):
    assert client.post("/api/me/passkeys/start", json={"password": "not it at all"}).status_code == 403


def test_a_forged_or_replayed_sign_in_is_refused(client):
    phone = Phone()
    _add(client, phone)
    client.post("/api/logout", json={})
    thief = Phone()
    thief.id = phone.id   # same credential id, different key
    assert _sign_in(client, thief).status_code == 401
    ch = client.post("/api/passkey/start", json={}).json()["challenge"]
    good = phone.get(ch)
    assert client.post("/api/passkey/login", json=good).status_code == 200
    client.post("/api/logout", json={})
    assert client.post("/api/passkey/login", json=good).status_code == 401   # challenge used once
    assert _sign_in(client, Phone(origin="https://evil.example")).status_code == 401
    assert _sign_in(client, phone, flags=0x01).status_code == 401   # no Face ID or PIN check
    assert client.get("/api/session").json()["user"] is None


def test_an_add_challenge_cant_sign_anyone_in(client):
    phone = Phone()
    _add(client, phone)
    ch = client.post("/api/me/passkeys/start", json={"password": PASSWORD}).json()["challenge"]
    client.post("/api/logout", json={})
    assert client.post("/api/passkey/login", json=phone.get(ch)).status_code == 401


def test_removed_passkey_stops_working(client):
    phone = Phone()
    pk = _add(client, phone)[0]
    assert client.delete(f"/api/me/passkeys/{pk['id']}", headers={"Content-Type": "application/json"}).json()["passkeys"] == []
    client.post("/api/logout", json={})
    assert _sign_in(client, phone).status_code == 401


def test_view_only_people_can_add_their_own_passkey(client):
    r = client.post("/api/admin/users", json={"username": "viewer", "household": "Home", "password": PASSWORD, "role": "viewer"},
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 201, r.text
    client.post("/api/logout", json={})
    client.post("/api/login", json={"username": "viewer", "password": PASSWORD})
    pk = _add(client, Phone())[0]
    assert client.delete(f"/api/me/passkeys/{pk['id']}", headers={"Content-Type": "application/json"}).status_code == 200

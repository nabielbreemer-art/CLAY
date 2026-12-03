"""
Tes Face ID: pendaftaran, verifikasi, liveness, lockout, dan penjagaan sesi.
Memakai mesin wajah TIRUAN (tanpa OpenCV/model), jadi cepat dan
deterministik. Yang diuji adalah logika keputusan + rute Flask-nya.
"""
import io
import json
import os
import sys
import time

import numpy as np
import pytest
from flask import Flask
from flask_login import LoginManager, login_required

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import face_auth, auth as auth_module
from src.auth import auth_bp, enforce_session_freshness
from src.models import db, User

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---------- mesin tiruan ----------

def _person_vec(name):
    rng = np.random.default_rng(abs(hash(name)) % (2**32) if False else sum(map(ord, name)) * 7919)
    v = rng.normal(size=128).astype(np.float32)
    return v / np.linalg.norm(v)


class FakeEngine:
    """Frame = JSON {"p": orang, "yaw": float} atau {"none": true}."""

    def analyse(self, data):
        info = json.loads(data.decode())
        if info.get("none"):
            return face_auth.FrameResult(False, "no_face")
        rng = np.random.default_rng(int(info.get("n", 0)) + 1)
        v = _person_vec(info["p"]) + rng.normal(scale=0.01, size=128).astype(np.float32)
        return face_auth.FrameResult(True, embedding=v / np.linalg.norm(v), yaw=info["yaw"])


def frame(p="A", yaw=0.0, n=0):
    return json.dumps({"p": p, "yaw": yaw, "n": n})


def burst(p="A", yaws=(0, 0, 0, 0, 0.3, 0.3, 0.3, 0.3, 0, 0)):
    return [frame(p, y, i) for i, y in enumerate(yaws)]


STATIC = [0.01, 0.0, 0.02, 0.01, 0.0, 0.01, 0.02, 0.0, 0.01, 0.0]   # foto diam


# ---------- fixture ----------

@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(face_auth, "FACE_DATA_DIR", str(tmp_path / "face"))
    monkeypatch.setattr(face_auth, "FACE_STORE_PATH", str(tmp_path / "face" / "owner_face.json"))
    monkeypatch.setattr(face_auth, "ACCESS_LOG_PATH", str(tmp_path / "access.log"))
    monkeypatch.setenv("CLAY_LOCK_MINUTES", "30")
    monkeypatch.delenv("FACE_LIVENESS", raising=False)
    face_auth.set_engine(FakeEngine())
    face_auth.reset_lockout()

    app = Flask(
        __name__,
        template_folder=os.path.join(ROOT, "web", "templates"),
        static_folder=os.path.join(ROOT, "web", "static"),
    )
    app.config.update(
        SECRET_KEY="t", TESTING=True,
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
    )
    db.init_app(app)
    lm = LoginManager()
    lm.init_app(app)
    lm.login_view = "auth.unlock_page"
    lm.user_loader(lambda uid: db.session.get(User, int(uid)))
    app.register_blueprint(auth_bp)

    @app.before_request
    def _fresh():
        enforce_session_freshness()

    @app.route("/")
    @login_required
    def index():
        return "chat"

    with app.app_context():
        db.create_all()
        yield app

    face_auth.set_engine(None)


def post(client, url, frames):
    data = {"frames": [(io.BytesIO(f.encode()), f"f{i}.jpg") for i, f in enumerate(frames)]}
    return client.post(url, data=data, content_type="multipart/form-data")


def enrolled_client(app):
    c = app.test_client()
    r = post(c, "/api/face/enroll", burst("A", (0, 0, 0, 0, 0, 0.3, 0.3, 0, 0, -0.3, -0.3, 0)))
    assert r.status_code == 200, r.get_json()
    c.get("/lock")                      # kunci lagi, seperti buka CLAY besok
    return c


# ---------- geometri ----------

def test_yaw_ratio_frontal_vs_turned():
    frontal = [[40, 50], [60, 50], [50, 60], [42, 70], [58, 70]]
    turned = [[40, 50], [60, 50], [57, 60], [42, 70], [58, 70]]
    assert abs(face_auth.yaw_ratio(frontal)) < 0.01
    assert abs(face_auth.yaw_ratio(turned)) > 0.3


# ---------- alur utama ----------

def test_locked_by_default(env):
    c = env.test_client()
    assert c.get("/").status_code == 302
    assert "/unlock" in c.get("/").headers["Location"]


def test_first_run_redirects_to_enroll(env):
    c = env.test_client()
    assert "/enroll" in c.get("/unlock").headers["Location"]
    assert c.get("/enroll").status_code == 200


def test_enroll_then_owner_can_unlock(env):
    c = enrolled_client(env)
    assert c.get("/").status_code == 302                     # sudah terkunci
    r = post(c, "/api/face/verify", burst("A"))
    assert r.status_code == 200 and r.get_json()["ok"]
    assert c.get("/").status_code == 200


def test_impostor_rejected(env):
    c = enrolled_client(env)
    r = post(c, "/api/face/verify", burst("B"))
    assert r.status_code == 403 and r.get_json()["code"] == "mismatch"
    assert c.get("/").status_code == 302


def test_photo_without_head_turn_rejected(env):
    c = enrolled_client(env)
    r = post(c, "/api/face/verify", burst("A", STATIC))
    assert r.status_code == 403 and r.get_json()["code"] == "liveness"


def test_liveness_can_be_disabled(env, monkeypatch):
    c = enrolled_client(env)
    monkeypatch.setenv("FACE_LIVENESS", "false")
    assert post(c, "/api/face/verify", burst("A", STATIC)).status_code == 200


def test_lockout_after_repeated_failures(env):
    c = enrolled_client(env)
    codes = [post(c, "/api/face/verify", burst("B")).status_code for _ in range(5)]
    assert codes[-1] == 403 and codes[:-1] == [403] * 4
    r = post(c, "/api/face/verify", burst("A"))            # bahkan pemilik pun ditahan
    assert r.status_code == 429 and r.get_json()["retry_after"] > 0


def test_camera_problems_do_not_count_as_failures(env):
    c = enrolled_client(env)
    for _ in range(8):
        r = post(c, "/api/face/verify", [json.dumps({"none": True})] * 10)
        assert r.status_code == 400 and r.get_json()["code"] == "no_face"
    assert post(c, "/api/face/verify", burst("A")).status_code == 200


def test_cannot_enroll_over_existing_face_without_scan(env):
    c = enrolled_client(env)
    r = post(c, "/api/face/enroll", burst("B", (0,) * 12))
    assert r.status_code == 403
    assert "/unlock" in c.get("/enroll").headers["Location"]


def test_reenroll_after_fresh_scan(env):
    c = enrolled_client(env)
    assert post(c, "/api/face/verify", burst("A")).status_code == 200
    assert c.get("/enroll").status_code == 200
    r = post(c, "/api/face/enroll", burst("C", (0, 0, 0, 0, 0, 0.3, 0.3, 0, 0, -0.3, -0.3, 0)))
    assert r.status_code == 200
    c.get("/lock")
    assert post(c, "/api/face/verify", burst("C")).status_code == 200


def test_enroll_rejects_two_different_people(env):
    c = env.test_client()
    mixed = [frame("A", 0, i) if i % 2 == 0 else frame("B", 0, i) for i in range(12)]
    r = post(c, "/api/face/enroll", mixed)
    assert r.status_code == 400 and r.get_json()["code"] == "inconsistent"
    assert not face_auth.is_enrolled()


def test_corrupted_store_does_not_reopen_enrollment(env):
    c = enrolled_client(env)
    with open(face_auth.FACE_STORE_PATH, "w") as f:
        f.write("{rusak")
    assert post(c, "/api/face/verify", burst("A")).status_code == 503
    assert "/unlock" in c.get("/enroll").headers["Location"]
    assert post(c, "/api/face/enroll", burst("B", (0,) * 12)).status_code == 403


def test_biometric_file_has_no_images(env):
    enrolled_client(env)
    data = json.load(open(face_auth.FACE_STORE_PATH))
    assert set(data) == {"version", "model", "created_at", "templates"}
    assert all(len(t["v"]) == 128 for t in data["templates"])


# ---------- sesi ----------

def test_lock_route_closes_session(env):
    c = enrolled_client(env)
    post(c, "/api/face/verify", burst("A"))
    assert c.get("/").status_code == 200
    c.get("/lock")
    assert c.get("/").status_code == 302


def test_session_invalid_after_server_restart(env, monkeypatch):
    c = enrolled_client(env)
    post(c, "/api/face/verify", burst("A"))
    monkeypatch.setattr(auth_module, "BOOT_ID", "boot-baru")
    assert c.get("/").status_code == 302


def test_session_locks_after_idle(env):
    c = enrolled_client(env)
    post(c, "/api/face/verify", burst("A"))
    with c.session_transaction() as s:
        s["last_seen"] = time.time() - 31 * 60
    assert c.get("/").status_code == 302


def test_open_redirect_blocked():
    assert auth_module._safe_next("https://evil.com") == "/"
    assert auth_module._safe_next("//evil.com") == "/"
    assert auth_module._safe_next("/enroll") == "/enroll"

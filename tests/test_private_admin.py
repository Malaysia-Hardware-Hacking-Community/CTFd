from CTFd.models import Users
from tests.helpers import (
    create_ctfd,
    destroy_ctfd,
    gen_token,
    login_as_user,
    register_user,
)


def test_admin_access_is_private():
    app = create_ctfd()
    with app.app_context():
        register_user(app)
        token = gen_token(app.db, user_id=Users.query.filter_by(type="admin").one().id)
        token.value = "test-admin-token"
        app.db.session.commit()
        app.config["ADMIN_HOST"] = "organizer.test"
        player = login_as_user(app)
        assert player.get("/user").status_code == 200
        assert player.get("/admin/config").status_code == 404
        assert player.get("/setup").status_code == 404
        public = app.test_client()
        public.get("/login")
        with public.session_transaction() as session:
            nonce = session["nonce"]
        login = {"name": "admin", "password": "password", "nonce": nonce}
        assert public.post("/login", data=login).status_code == 403
        headers = {"Authorization": "Token test-admin-token"}
        assert (
            public.get("/api/v1/users/me", json={}, headers=headers).status_code == 403
        )

        app.config["ADMIN_HOST"] = "localhost"
        admin = login_as_user(app, name="admin")
        assert admin.get("/admin/config").status_code == 200
        assert (
            public.get("/api/v1/users/me", json={}, headers=headers).status_code == 200
        )
        app.config["ADMIN_HOST"] = "organizer.test"
        assert admin.get("/api/v1/users/me").status_code == 403
    destroy_ctfd(app)

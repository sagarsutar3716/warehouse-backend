from .base import PASSWORD, ApiTestCase


class UserAdminTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.admin)

    def create(self, username="new_user", password="Another-Str0ng-Pass", role="technician"):
        return self.client.post("/api/users/", {"username": username, "password": password, "role": role}, format="json")

    def test_create_user_and_new_user_can_log_in(self):
        self.assertEqual(self.create().status_code, 201)
        self.client.credentials()
        res = self.client.post("/api/auth/login/", {"username": "new_user", "password": "Another-Str0ng-Pass"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["user"]["role"], "technician")

    def test_cannot_create_admin_or_duplicate_or_weak_password(self):
        self.assertEqual(self.create(role="admin").status_code, 400)
        self.create()
        self.assertEqual(self.create().status_code, 400)  # duplicate username
        self.assertEqual(self.create(username="u2", password="short").status_code, 400)
        self.assertEqual(self.create(username="u3", password="has a space in it 1").status_code, 400)

    def test_change_role(self):
        res = self.client.patch(f"/api/users/{self.tech.id}/", {"role": "auditor"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.tech.refresh_from_db()
        self.assertEqual(self.tech.role, "auditor")

    def test_reset_password_revokes_sessions(self):
        self.client.credentials()
        self.login(self.tech)
        tech_headers = self.client._credentials
        self.client.credentials()
        self.login(self.admin)
        res = self.client.post(f"/api/users/{self.tech.id}/reset-password/", {"password": "Brand-New-Pass-42"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.client.credentials(**tech_headers)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)  # old token revoked
        self.client.credentials()
        ok = self.client.post("/api/auth/login/", {"username": "t_tech", "password": "Brand-New-Pass-42"}, format="json")
        self.assertEqual(ok.status_code, 200)

    def test_remove_access_blocks_login_and_existing_session(self):
        self.client.credentials()
        self.login(self.tech)
        tech_headers = self.client._credentials
        self.client.credentials()
        self.login(self.admin)
        self.assertEqual(self.client.delete(f"/api/users/{self.tech.id}/").status_code, 200)
        self.client.credentials(**tech_headers)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)
        self.client.credentials()
        res = self.client.post("/api/auth/login/", {"username": "t_tech", "password": PASSWORD}, format="json")
        self.assertEqual(res.status_code, 401)

    def test_admin_accounts_and_self_are_protected(self):
        self.assertEqual(self.client.delete(f"/api/users/{self.admin.id}/").status_code, 403)
        self.assertEqual(self.client.patch(f"/api/users/{self.admin.id}/", {"role": "auditor"}, format="json").status_code, 403)

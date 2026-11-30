from .base import ApiTestCase

READ_ENDPOINTS = ["/api/locations/", "/api/locations/B2/", "/api/pallets/", "/api/shuttle/", "/api/auth/me/"]


class PermissionTests(ApiTestCase):
    def test_anonymous_gets_401_everywhere_except_health_and_login(self):
        for url in READ_ENDPOINTS + ["/api/dashboard/", "/api/users/"]:
            self.assertEqual(self.client.get(url).status_code, 401, url)
        self.assertEqual(self.client.post("/api/pallets/load/", {}, format="json").status_code, 401)
        self.assertEqual(self.client.get("/health/").status_code, 200)

    def test_every_role_can_read_map_pallets_and_shuttle(self):
        for user in (self.admin, self.auditor, self.tech):
            self.login(user)
            for url in READ_ENDPOINTS:
                self.assertEqual(self.client.get(url).status_code, 200, (user.role, url))

    def test_auditor_is_read_only(self):
        self.login(self.auditor)
        self.assertEqual(self.load().status_code, 403)
        self.assertEqual(self.client.post("/api/locations/B2/unload/").status_code, 403)
        self.assertEqual(self.client.get("/api/users/").status_code, 403)
        self.assertEqual(self.client.get("/api/dashboard/").status_code, 200)

    def test_technician_cannot_see_dashboard_or_users(self):
        self.login(self.tech)
        self.assertEqual(self.client.get("/api/dashboard/").status_code, 403)
        self.assertEqual(self.client.get("/api/users/").status_code, 403)
        self.assertEqual(self.load().status_code, 201)

    def test_admin_can_do_everything(self):
        self.login(self.admin)
        self.assertEqual(self.load().status_code, 201)
        self.assertEqual(self.client.get("/api/dashboard/").status_code, 200)
        self.assertEqual(self.client.get("/api/users/").status_code, 200)
        self.assertEqual(self.client.post("/api/locations/B2/unload/").status_code, 200)

    def test_wrong_password_and_logout(self):
        bad = self.client.post("/api/auth/login/", {"username": "t_tech", "password": "nope"}, format="json")
        self.assertEqual(bad.status_code, 401)
        self.login(self.tech)
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 204)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

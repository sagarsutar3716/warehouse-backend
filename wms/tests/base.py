from django.core.cache import cache
from rest_framework.test import APITestCase

from wms.models import Role, User

PASSWORD = "S3cure-Test-Pass!"


class ApiTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("t_admin", password=PASSWORD, role=Role.ADMIN)
        cls.auditor = User.objects.create_user("t_auditor", password=PASSWORD, role=Role.AUDITOR)
        cls.tech = User.objects.create_user("t_tech", password=PASSWORD, role=Role.TECHNICIAN)

    def setUp(self):
        cache.clear()
        super().setUp()

    def login(self, user):
        res = self.client.post("/api/auth/login/", {"username": user.username, "password": PASSWORD}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['token']}")

    def load(self, number="PLT-1", barcode="BC-1", item="Widgets", qty=5, dest="B2"):
        return self.client.post("/api/pallets/load/", {
            "pallet_number": number, "barcode": barcode, "item_name": item, "quantity": qty, "destination": dest,
        }, format="json")

import os
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from wms.models import OccupancySnapshot, Pallet, StockMovement, User

from .base import ApiTestCase

SEED_ENV = {
    "EVAL_ADMIN_USERNAME": "e_admin", "EVAL_ADMIN_PASSWORD": "admin-pass-12345",
    "EVAL_AUDITOR_USERNAME": "e_auditor", "EVAL_AUDITOR_PASSWORD": "auditor-pass-12345",
    "EVAL_TECHNICIAN_USERNAME": "e_tech", "EVAL_TECHNICIAN_PASSWORD": "tech-pass-12345",
}


class DashboardTests(ApiTestCase):
    def test_counts_and_seven_day_history_sum_to_capacity(self):
        self.login(self.tech)
        self.load()
        self.load(number="PLT-2", barcode="BC-2", dest="C3")
        self.client.credentials()
        self.login(self.auditor)
        data = self.client.get("/api/dashboard/").data
        self.assertEqual(data["current"], {"total_storage": 24, "occupied": 2, "free": 22, "occupancy_percent": 8.3})
        self.assertEqual(len(data["history"]), 7)
        self.assertEqual(data["history"][-1]["source"], "live")
        self.assertEqual(data["history"][-1]["occupied"], 2)
        self.assertTrue(all(p["occupied"] + p["free"] == 24 for p in data["history"]))
        self.assertEqual(len(data["pallets"]), 2)
        self.assertEqual(len(data["recent_movements"]), 2)

    def test_history_uses_snapshot_then_derives_from_timestamps(self):
        today = timezone.localdate()
        OccupancySnapshot.objects.create(date=today - timedelta(days=2), occupied_count=11, free_count=13)
        # A pallet loaded 3 days ago and unloaded yesterday was in stock at the end of days -3 and -2.
        pallet = Pallet.objects.create(pallet_number="OLD", barcode="OLD", item_name="x", quantity=1,
                                       location=None, loaded_by=self.tech, status="unloaded",
                                       loaded_at=timezone.now() - timedelta(days=3, hours=1),
                                       unloaded_at=timezone.now() - timedelta(hours=1))
        self.login(self.admin)
        by_date = {p["date"]: p for p in self.client.get("/api/dashboard/").data["history"]}
        self.assertEqual(by_date[(today - timedelta(days=2)).isoformat()]["occupied"], 11)  
        self.assertEqual(by_date[(today - timedelta(days=2)).isoformat()]["source"], "seeded")
        self.assertEqual(by_date[(today - timedelta(days=3)).isoformat()]["occupied"], 1)  
        self.assertEqual(by_date[(today - timedelta(days=5)).isoformat()]["occupied"], 0)
        self.assertEqual(by_date[today.isoformat()]["occupied"], 0)  


class SeedTests(ApiTestCase):
    def run_seed(self, *args, env=SEED_ENV):
        with mock.patch.dict(os.environ, env, clear=False):
            call_command("seed_demo", *args, stdout=StringIO())

    def test_seed_is_idempotent(self):
        self.run_seed()
        counts = (User.objects.count(), Pallet.objects.count(), StockMovement.objects.count(),
                  OccupancySnapshot.objects.count())
        self.run_seed()
        self.assertEqual(counts, (User.objects.count(), Pallet.objects.count(), StockMovement.objects.count(),
                                  OccupancySnapshot.objects.count()))
        self.assertEqual(counts[1], 8)
        self.assertEqual(counts[3], 6)
        self.assertEqual(User.objects.get(username="e_admin").role, "admin")

    def test_seed_updates_password_and_leaves_real_data_alone(self):
        self.run_seed()
        with mock.patch.dict(os.environ, {**SEED_ENV, "EVAL_TECHNICIAN_PASSWORD": "rotated-pass-98765"}):
            call_command("seed_demo", stdout=StringIO())
        self.assertTrue(User.objects.get(username="e_tech").check_password("rotated-pass-98765"))
        self.assertTrue(User.objects.filter(username="t_admin").exists())  # non-demo account untouched

    def test_seed_requires_passwords(self):
        env = {k: v for k, v in SEED_ENV.items() if not k.endswith("PASSWORD")}
        with mock.patch.dict(os.environ, env), mock.patch.dict(os.environ, {"EVAL_ADMIN_PASSWORD": ""}):
            for k in ("EVAL_AUDITOR_PASSWORD", "EVAL_TECHNICIAN_PASSWORD"):
                os.environ.pop(k, None)
            with self.assertRaises(CommandError):
                call_command("seed_demo", stdout=StringIO())

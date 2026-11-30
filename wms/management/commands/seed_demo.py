"""Idempotent demo setup: demo accounts (from EVAL_* env vars), sample pallets and 6 days of sample history.

Safe to re-run: accounts are updated in place, sample pallets are only added to an EMPTY warehouse, and
history rows are only created for dates that have none. It never deletes anything.
"""
import os
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from wms.bootstrap import ensure_reference_data
from wms.models import Location, OccupancySnapshot, Pallet, Role, StockMovement, User

ACCOUNTS = [  # (role, env prefix, default username)
    (Role.ADMIN, "EVAL_ADMIN", "demo_admin"),
    (Role.AUDITOR, "EVAL_AUDITOR", "demo_auditor"),
    (Role.TECHNICIAN, "EVAL_TECHNICIAN", "demo_technician"),
]

# Fixed sample: end-of-day occupied counts for the 6 days before today, oldest first.
SAMPLE_HISTORY = [7, 10, 13, 12, 9, 8]

SAMPLE_PALLETS = [  # (pallet_number, barcode, item, qty, location)
    ("PLT-1001", "8901000000011", "Copper wire spools", 120, "B2"),
    ("PLT-1002", "8901000000028", "Steel brackets", 400, "B3"),
    ("PLT-1003", "8901000000035", "Packaging film rolls", 60, "C1"),
    ("PLT-1004", "8901000000042", "LED panels", 85, "C4"),
    ("PLT-1005", "8901000000059", "Ceramic tiles", 200, "D2"),
    ("PLT-1006", "8901000000066", "Lubricant drums", 24, "D5"),
    ("PLT-1007", "8901000000073", "Cardboard cartons", 900, "E1"),
    ("PLT-1008", "8901000000080", "Battery packs", 150, "E4"),
]


class Command(BaseCommand):
    help = "Create/update demo accounts and (on an empty warehouse) sample pallets and history."

    def add_arguments(self, parser):
        parser.add_argument("--accounts-only", action="store_true", help="Skip sample pallets and history.")

    @transaction.atomic
    def handle(self, *args, **options):
        missing = [f"{p}_PASSWORD" for _, p, _ in ACCOUNTS if not os.environ.get(f"{p}_PASSWORD")]
        if missing:
            raise CommandError("Set these environment variables first (see .env.example): " + ", ".join(missing))

        ensure_reference_data()
        users = {}
        for role, prefix, default_name in ACCOUNTS:
            username = os.environ.get(f"{prefix}_USERNAME") or default_name
            password = os.environ[f"{prefix}_PASSWORD"]
            user, created = User.objects.get_or_create(username=username, defaults={"role": role})
            user.role, user.is_active = role, True
            if not user.check_password(password):
                user.set_password(password)
            user.save()
            users[role] = user
            self.stdout.write(f"{'created' if created else 'updated'} {role} account '{username}'")

        if options["accounts_only"]:
            return
        self._seed_pallets(users[Role.TECHNICIAN])
        self._seed_history()

    def _seed_pallets(self, technician):
        if Pallet.objects.exists():
            self.stdout.write("warehouse already has pallet records; sample pallets skipped")
            return
        now = timezone.now()
        for i, (number, barcode, item, qty, code) in enumerate(SAMPLE_PALLETS):
            loaded_at = now - timedelta(minutes=10 * (len(SAMPLE_PALLETS) - i))
            location = Location.objects.get(code=code)
            pallet = Pallet.objects.create(
                pallet_number=number, barcode=barcode, item_name=item, quantity=qty,
                location=location, loaded_by=technician, loaded_at=loaded_at,
            )
            StockMovement.objects.create(
                movement_type=StockMovement.Type.LOAD, pallet=pallet, location=location, performed_by=technician,
                pallet_number=number, barcode=barcode, item_name=item, quantity=qty, created_at=loaded_at,
            )
        self.stdout.write(f"loaded {len(SAMPLE_PALLETS)} sample pallets")

    def _seed_history(self):
        today = timezone.localdate()
        capacity = Location.objects.filter(is_transfer_point=False).count()
        created = 0
        for offset, occupied in enumerate(reversed(SAMPLE_HISTORY), start=1):  # offset 1 = yesterday
            _, was_created = OccupancySnapshot.objects.get_or_create(
                date=today - timedelta(days=offset),
                defaults={"occupied_count": occupied, "free_count": capacity - occupied,
                          "source": OccupancySnapshot.Source.SEEDED},
            )
            created += was_created
        self.stdout.write(f"history: {created} new sample day(s)")

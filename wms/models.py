from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .constants import GRID_ROWS


class Role(models.TextChoices):
    ADMIN = "admin", "Admin"
    AUDITOR = "auditor", "Auditor"
    TECHNICIAN = "technician", "Technician"


class UserManager(DjangoUserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", Role.ADMIN)  # `createsuperuser` must yield an app admin
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    """Roles are fixed and few, so a column is simpler and safer than a role table."""

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.AUDITOR)  # least privilege by default
    objects = UserManager()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(role__in=[r.value for r in Role]), name="user_role_valid"),
        ]


class Location(models.Model):
    """One cell of the 5x5 floor. Rows are created by `bootstrap.ensure_locations` (idempotent)."""

    code = models.CharField(max_length=2, unique=True)  # e.g. "B2"
    column = models.CharField(max_length=1)
    row = models.PositiveSmallIntegerField()
    is_transfer_point = models.BooleanField(default=False)

    class Meta:
        ordering = ["row", "column"]
        constraints = [
            models.UniqueConstraint(fields=["column", "row"], name="uniq_location_cell"),
            models.CheckConstraint(condition=Q(row__gte=1, row__lte=GRID_ROWS), name="location_row_in_grid"),
        ]

    def __str__(self):
        return self.code


class Pallet(models.Model):
    """A pallet record. Unloaded pallets are kept (status=unloaded) so history and audit stay intact."""

    class Status(models.TextChoices):
        STORED = "stored", "Stored"
        UNLOADED = "unloaded", "Unloaded"

    pallet_number = models.CharField(max_length=50)
    barcode = models.CharField(max_length=64)
    item_name = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.STORED)
    location = models.ForeignKey(Location, null=True, blank=True, on_delete=models.PROTECT, related_name="pallets")
    loaded_by = models.ForeignKey("wms.User", on_delete=models.PROTECT, related_name="+")
    unloaded_by = models.ForeignKey("wms.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    loaded_at = models.DateTimeField(default=timezone.now)
    unloaded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-loaded_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["location"], condition=Q(status="stored"), name="uniq_stored_pallet_per_location"
            ),
            models.UniqueConstraint(
                fields=["pallet_number"], condition=Q(status="stored"), name="uniq_stored_pallet_number"
            ),
            models.UniqueConstraint(fields=["barcode"], condition=Q(status="stored"), name="uniq_stored_barcode"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="pallet_quantity_positive"),
            models.CheckConstraint(
                condition=(
                    Q(status="stored", location__isnull=False, unloaded_at__isnull=True)
                    | Q(status="unloaded", location__isnull=True, unloaded_at__isnull=False)
                ),
                name="pallet_state_consistent",
            ),
        ]
        indexes = [models.Index(fields=["status", "loaded_at"]), models.Index(fields=["unloaded_at"])]

    def __str__(self):
        return f"{self.pallet_number} ({self.status})"


class StockMovement(models.Model):
    """Append-only ledger of load/unload events. Pallet fields are copied so the record stays truthful."""

    class Type(models.TextChoices):
        LOAD = "load", "Load"
        UNLOAD = "unload", "Unload"

    movement_type = models.CharField(max_length=10, choices=Type.choices)
    pallet = models.ForeignKey(Pallet, on_delete=models.PROTECT, related_name="movements")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="movements")
    performed_by = models.ForeignKey("wms.User", on_delete=models.PROTECT, related_name="+")
    pallet_number = models.CharField(max_length=50)
    barcode = models.CharField(max_length=64)
    item_name = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField()
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class Shuttle(models.Model):

    class Status(models.TextChoices):
        IDLE = "idle", "Idle"
        MOVING = "moving", "Moving"
        CHARGING = "charging", "Charging"
        OFFLINE = "offline", "Offline"

    identifier = models.CharField(max_length=30, unique=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.IDLE)
    battery_percent = models.PositiveSmallIntegerField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(battery_percent__gte=0, battery_percent__lte=100), name="shuttle_battery_0_100"),
        ]


class OccupancySnapshot(models.Model):
    """Stored end-of-day occupancy for one date. Used for (seeded) sample history; in services.occupancy_history."""

    class Source(models.TextChoices):
        SEEDED = "seeded", "Seeded sample"
        COMPUTED = "computed", "Computed"

    date = models.DateField(unique=True)
    occupied_count = models.PositiveSmallIntegerField()
    free_count = models.PositiveSmallIntegerField()
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.SEEDED)

    class Meta:
        ordering = ["date"]

"""Business rules. All stock changes go through here so views stay thin and rules live in one place."""
import logging
from datetime import datetime, time, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status

from .constants import HISTORY_DAYS
from .exceptions import WarehouseError
from .models import Location, OccupancySnapshot, Pallet, StockMovement

log = logging.getLogger("wms")


def _get_location_locked(code):
    # select_for_update serialises concurrent operations on the same cell (a no-op on SQLite,
    # which serialises writers anyway). The partial unique indexes are the final backstop.
    try:
        return Location.objects.select_for_update().get(code=code)
    except Location.DoesNotExist:
        return None


@transaction.atomic
def load_pallet(*, user, pallet_number, barcode, item_name, quantity, destination):
    """Palletize at A1 and move to `destination` (completes immediately)."""
    location = _get_location_locked(destination)
    if location is None:
        raise WarehouseError("unknown_location", f"Location {destination} does not exist.",
                             status.HTTP_400_BAD_REQUEST, {"destination": [f"{destination} is not on the floor."]})
    if location.is_transfer_point:
        raise WarehouseError("transfer_point", "A1 is the transfer point and cannot store pallets.",
                             status.HTTP_400_BAD_REQUEST, {"destination": ["Choose a storage location."]})
    if Pallet.objects.filter(location=location, status=Pallet.Status.STORED).exists():
        raise WarehouseError("location_occupied", f"{destination} is already occupied. Pick a free location.",
                             fields={"destination": ["This location is occupied."]})

    stored = Pallet.objects.filter(status=Pallet.Status.STORED)
    fields = {}
    if stored.filter(pallet_number=pallet_number).exists():
        fields["pallet_number"] = ["A pallet with this number is already in the warehouse."]
    if stored.filter(barcode=barcode).exists():
        fields["barcode"] = ["A pallet with this barcode is already in the warehouse."]
    if fields:
        raise WarehouseError("duplicate_pallet", "That pallet is already in the warehouse.", fields=fields)

    try:
        with transaction.atomic():  # savepoint, aconstraint race can be reported cleanly
            pallet = Pallet.objects.create(
                pallet_number=pallet_number, barcode=barcode, item_name=item_name, quantity=quantity,
                location=location, loaded_by=user, status=Pallet.Status.STORED,
            )
    except IntegrityError:
        # Lost a race against another session (same cell, number or barcode).
        raise WarehouseError("conflict", "Another operation just changed the warehouse. Refresh and try again.")
    StockMovement.objects.create(
        movement_type=StockMovement.Type.LOAD, pallet=pallet, location=location, performed_by=user,
        pallet_number=pallet.pallet_number, barcode=pallet.barcode, item_name=pallet.item_name,
        quantity=pallet.quantity, created_at=pallet.loaded_at,
    )
    log.info("load pallet=%s location=%s user=%s", pallet.pallet_number, location.code, user.username)
    return pallet


@transaction.atomic
def unload_location(*, user, code):
    """Return the pallet at `code` to A1; it leaves warehouse stock (record kept as status=unloaded)."""
    location = _get_location_locked(code)
    if location is None:
        raise WarehouseError("unknown_location", f"Location {code} does not exist.", status.HTTP_404_NOT_FOUND)
    if location.is_transfer_point:
        raise WarehouseError("transfer_point", "A1 is the transfer point; there is nothing to unload from it.",
                             status.HTTP_400_BAD_REQUEST)
    pallet = Pallet.objects.select_for_update().filter(location=location, status=Pallet.Status.STORED).first()
    if pallet is None:
        raise WarehouseError("location_empty", f"{code} is already empty. Refresh the map.")
    now = timezone.now()
    pallet.status = Pallet.Status.UNLOADED
    pallet.location = None
    pallet.unloaded_at = now
    pallet.unloaded_by = user
    pallet.save(update_fields=["status", "location", "unloaded_at", "unloaded_by"])
    StockMovement.objects.create(
        movement_type=StockMovement.Type.UNLOAD, pallet=pallet, location=location, performed_by=user,
        pallet_number=pallet.pallet_number, barcode=pallet.barcode, item_name=pallet.item_name,
        quantity=pallet.quantity, created_at=now,
    )
    log.info("unload pallet=%s location=%s user=%s", pallet.pallet_number, location.code, user.username)
    return pallet, location


# --- Occupancy ---------------------------------------------------------------------------------------

def storage_capacity():
    return Location.objects.filter(is_transfer_point=False).count()


def current_occupied():
    return Pallet.objects.filter(status=Pallet.Status.STORED).count()


def _occupied_at_end_of_day(day):
    """Pallets in stock at the end of `day` (local time), derived from load/unload timestamps."""
    end = timezone.make_aware(datetime.combine(day + timedelta(days=1), time.min))
    return Pallet.objects.filter(loaded_at__lt=end).filter(Q(unloaded_at__isnull=True) | Q(unloaded_at__gte=end)).count()


def occupancy_history(days=HISTORY_DAYS):
    """One point per day for the last `days` days, oldest first.

    - today:         live count (the day is not finished).
    - earlier days:  the stored OccupancySnapshot if one exists (seeded sample history), otherwise the
                     end-of-day count derived from the pallet load/unload timestamps.
    """
    capacity = storage_capacity()
    today = timezone.localdate()
    dates = [today - timedelta(days=n) for n in range(days - 1, -1, -1)]
    snapshots = {s.date: s for s in OccupancySnapshot.objects.filter(date__in=dates)}
    points = []
    for day in dates:
        if day == today:
            occupied, source = current_occupied(), "live"
        elif day in snapshots:
            occupied, source = snapshots[day].occupied_count, snapshots[day].source
        else:
            occupied, source = _occupied_at_end_of_day(day), "derived"
        occupied = min(occupied, capacity)
        points.append({"date": day.isoformat(), "occupied": occupied, "free": capacity - occupied, "source": source})
    return points

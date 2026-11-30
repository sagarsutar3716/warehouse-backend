
from .constants import GRID_COLUMNS, GRID_ROWS, SHUTTLE_IDENTIFIER, TRANSFER_POINT


def ensure_reference_data(using="default"):
    from .models import Location, Shuttle

    for row in range(1, GRID_ROWS + 1):
        for column in GRID_COLUMNS:
            code = f"{column}{row}"
            Location.objects.using(using).get_or_create(
                code=code, defaults={"column": column, "row": row, "is_transfer_point": code == TRANSFER_POINT}
            )
    Shuttle.objects.using(using).get_or_create(
        identifier=SHUTTLE_IDENTIFIER, defaults={"status": Shuttle.Status.IDLE, "battery_percent": 87}
    )

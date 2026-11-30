from django.db import IntegrityError, transaction

from wms.models import Location, Pallet, StockMovement

from .base import ApiTestCase


class LoadTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.tech)

    def test_load_success_updates_map_and_ledger(self):
        res = self.load(number="plt-9", dest="b2") 
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.data["pallet"]["pallet_number"], "PLT-9")
        floor = self.client.get("/api/locations/").data
        b2 = next(l for l in floor["locations"] if l["code"] == "B2")
        self.assertEqual(b2["state"], "occupied")
        self.assertEqual(b2["pallet"]["item_name"], "Widgets")
        self.assertEqual(floor["summary"], {"total_storage": 24, "occupied": 1, "free": 23})
        self.assertEqual(StockMovement.objects.filter(movement_type="load").count(), 1)

    def test_floor_has_25_cells_with_a1_as_transfer_point(self):
        locs = self.client.get("/api/locations/").data["locations"]
        self.assertEqual(len(locs), 25)
        self.assertEqual([l["code"] for l in locs if l["state"] == "transfer_point"], ["A1"])

    def test_occupied_destination_rejected(self):
        self.load()
        res = self.load(number="PLT-2", barcode="BC-2", dest="B2")
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.data["code"], "location_occupied")
        self.assertEqual(Pallet.objects.count(), 1)

    def test_cannot_load_into_transfer_point(self):
        res = self.load(dest="A1")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data["code"], "transfer_point")

    def test_duplicate_pallet_number_and_barcode_rejected_with_field_errors(self):
        self.load()
        res = self.load(number="plt-1", barcode="BC-1", dest="C3")
        self.assertEqual(res.status_code, 409)
        self.assertEqual(set(res.data["fields"]), {"pallet_number", "barcode"})

    def test_validation_errors(self):
        for payload_change, field in [
            ({"qty": 0}, "quantity"), ({"qty": -3}, "quantity"), ({"qty": 1_000_001}, "quantity"),
            ({"dest": "F9"}, "destination"), ({"dest": "B9"}, "destination"),
            ({"number": "has space"}, "pallet_number"), ({"item": "   "}, "item_name"),
        ]:
            res = self.load(**payload_change)
            self.assertEqual(res.status_code, 400, payload_change)
            self.assertIn(field, res.data["fields"], payload_change)
        self.assertEqual(Pallet.objects.count(), 0)

    def test_quantity_must_be_an_integer(self):
        res = self.client.post("/api/pallets/load/", {"pallet_number": "P", "barcode": "B", "item_name": "x",
                                                      "quantity": "abc", "destination": "B2"}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_database_enforces_one_pallet_per_location(self):
        self.load()
        loc = Location.objects.get(code="B2")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Pallet.objects.create(pallet_number="X", barcode="Y", item_name="z", quantity=1,
                                  location=loc, loaded_by=self.tech)


class UnloadTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.tech)

    def test_unload_frees_location_and_keeps_history(self):
        self.load()
        res = self.client.post("/api/locations/B2/unload/")
        self.assertEqual(res.status_code, 200, res.content)
        pallet = Pallet.objects.get()
        self.assertEqual(pallet.status, "unloaded")
        self.assertIsNone(pallet.location)
        b2 = self.client.get("/api/locations/B2/").data
        self.assertEqual(b2["state"], "free")
        self.assertEqual([m.movement_type for m in StockMovement.objects.order_by("id")], ["load", "unload"])

    def test_unload_empty_location_rejected(self):
        res = self.client.post("/api/locations/C3/unload/")
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.data["code"], "location_empty")

    def test_unload_transfer_point_and_unknown_location(self):
        self.assertEqual(self.client.post("/api/locations/A1/unload/").status_code, 400)
        self.assertEqual(self.client.post("/api/locations/Z9/unload/").status_code, 404)

    def test_pallet_number_and_location_reusable_after_unload(self):
        self.load()
        self.client.post("/api/locations/B2/unload/")
        res = self.load()  # same number, barcode and cell
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(Pallet.objects.count(), 2)

    def test_double_unload_second_one_fails(self):
        self.load()
        self.assertEqual(self.client.post("/api/locations/B2/unload/").status_code, 200)
        self.assertEqual(self.client.post("/api/locations/B2/unload/").status_code, 409)

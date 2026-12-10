from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import shop, users


class HippoCustomizationTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(shop.router)
        app.include_router(users.router)
        app.dependency_overrides[shop.get_current_user] = lambda: SimpleNamespace(id="test-user")
        self.db = Mock()
        for module in (shop, users):
            replacement = patch.object(module, "supabase", self.db)
            replacement.start()
            self.addCleanup(replacement.stop)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_catalogs_filter_product_types_and_keep_sticker_response(self):
        base = self.db.table.return_value.select.return_value
        base.eq.return_value.execute.return_value.data = [{"item_id": 51}]
        catalog = base.eq.return_value.eq.return_value.order.return_value.execute.return_value
        item = {"id": 51, "name": "모자", "price": 10, "image_url": "/hat.png"}
        catalog.data = [{**item, "equip_slot": "hat"}]
        response = self.client.get("/api/v1/shop/items")
        self.assertEqual(response.json(), {
            "total": 1, "items": [{**item, "is_owned": True, "equip_slot": "hat"}]
        })
        base.eq.return_value.eq.assert_called_with("item_type", "customization")

        catalog.data = [{**item, "equip_slot": None}]
        response = self.client.get("/api/v1/shop/stickers")
        self.assertEqual(response.json(), {"total": 1, "stickers": [{**item, "is_owned": True}]})
        base.eq.return_value.eq.assert_called_with("item_type", "sticker")

    def test_customization_purchase_success_and_duplicate_conflict(self):
        result = self.db.rpc.return_value.execute.return_value
        purchase = {
            "item_id": 51, "name": "모자", "spent_coins": 10, "balance": 20,
            "is_owned": True, "message": "아이템 구매가 완료되었습니다."
        }
        result.data = {"status": "success", **purchase}
        path = "/api/v1/shop/items/51/purchase"
        response = self.client.post(path)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), purchase)
        self.db.rpc.assert_called_with(
            "purchase_shop_item", {"p_user_id": "test-user", "p_item_id": 51, "p_item_type": "customization"}
        )
        result.data = {"status": "already_owned"}
        self.assertEqual(self.client.post(path).status_code, 409)

    def test_equipment_requires_ownership_and_matching_slot(self):
        result = self.db.rpc.return_value.execute.return_value
        path = "/api/v1/users/me/equipped-items/hat"
        item = {"item_id": 51, "slot": "hat", "name": "모자", "image_url": "/hat.png"}
        for status, code in (("not_owned", 404), ("slot_mismatch", 409), ("success", 200)):
            with self.subTest(status=status):
                result.data = {"status": status, **item}
                response = self.client.put(path, json={"item_id": 51})
                self.assertEqual(response.status_code, code)
                if code == 200:
                    self.assertEqual(response.json(), item)
        self.db.rpc.assert_called_with(
            "equip_shop_item", {"p_user_id": "test-user", "p_slot": "hat", "p_item_id": 51}
        )
        self.assertEqual(self.client.put(path.replace("hat", "tail"), json={"item_id": 51}).status_code, 422)

    def test_equipped_list_and_repeatable_delete_are_scoped_to_user(self):
        table = self.db.table.return_value
        query = table.select.return_value
        query.eq.return_value.order.return_value.execute.return_value.data = [
            {"slot": "hat", "item_id": 51, "shop_items": {"name": "모자", "image_url": "/hat.png"}}
        ]
        route = "/api/v1/users/me/equipped-items"
        self.assertEqual(self.client.get(route).json(), {
            "total": 1, "items": [{"slot": "hat", "item_id": 51, "name": "모자", "image_url": "/hat.png"}]
        })
        query.eq.assert_called_with("user_id", "test-user")
        for _ in range(2):
            response = self.client.delete(route + "/hat")
            self.assertEqual(response.status_code, 204)
            self.assertEqual(response.content, b"")
        delete = table.delete.return_value
        delete.eq.assert_called_with("user_id", "test-user")
        delete.eq.return_value.eq.assert_called_with("slot", "hat")

    def test_outfit_is_supported_in_catalog_and_equipment_routes(self):
        base = self.db.table.return_value.select.return_value
        base.eq.return_value.execute.return_value.data = []
        item = {"id": 61, "name": "노란 티셔츠", "price": 15, "image_url": "/shirt.png"}
        catalog = base.eq.return_value.eq.return_value.order.return_value.execute.return_value
        catalog.data = [{**item, "equip_slot": "outfit"}]
        response = self.client.get("/api/v1/shop/items")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["items"][0]["equip_slot"], "outfit")

        result = self.db.rpc.return_value.execute.return_value
        result.data = {
            "status": "success", "item_id": 61, "slot": "outfit",
            "name": item["name"], "image_url": item["image_url"],
        }
        route = "/api/v1/users/me/equipped-items/outfit"
        response = self.client.put(route, json={"item_id": 61})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["slot"], "outfit")
        self.assertEqual(self.client.delete(route).status_code, 204)

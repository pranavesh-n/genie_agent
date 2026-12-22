from fastapi.testclient import TestClient


def _eval_headers(client: TestClient, *, diet="nonveg", allergens=None, city="Bengaluru"):
    tok = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": 500},
    ).json()["token"]
    return {"Authorization": f"Bearer {tok}"}


def test_cart_crud_conflict_and_isolation(client: TestClient, seeded_catalog):
    user_a = _eval_headers(client, diet="nonveg")
    user_b = _eval_headers(client, diet="nonveg")

    # Add item to User A cart
    add_resp = client.post(
        "/api/cart/items", headers=user_a, json={"dish_id": "D0001", "quantity": 2}
    )
    assert add_resp.status_code == 201
    cart_a = add_resp.json()
    assert cart_a["total_items"] == 2
    assert float(cart_a["total_amount"]) == 400.00
    item_id = cart_a["items"][0]["id"]

    # Update quantity
    patch_resp = client.patch(
        f"/api/cart/items/{item_id}", headers=user_a, json={"quantity": 3}
    )
    assert patch_resp.status_code == 200
    assert float(patch_resp.json()["total_amount"]) == 600.00

    # Cross-restaurant conflict (R002 dish when cart has R001)
    conflict = client.post(
        "/api/cart/items", headers=user_a, json={"dish_id": "D0007", "quantity": 1}
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "CART_RESTAURANT_CONFLICT"

    # User B cannot see or mutate User A's cart
    assert client.get("/api/cart", headers=user_b).json()["items"] == []
    assert (
        client.patch(f"/api/cart/items/{item_id}", headers=user_b, json={"quantity": 1}).status_code
        == 404
    )
    assert client.delete(f"/api/cart/items/{item_id}", headers=user_b).status_code == 404

    # Delete item & clear
    assert client.delete(f"/api/cart/items/{item_id}", headers=user_a).json()["items"] == []
    assert client.delete("/api/cart", headers=user_a).status_code == 200


def test_order_creation_isolation_and_idempotency(client: TestClient, seeded_catalog):
    user_a = _eval_headers(client, diet="nonveg")
    user_b = _eval_headers(client, diet="nonveg")

    client.post("/api/cart/items", headers=user_a, json={"dish_id": "D0001", "quantity": 2})

    # Place order (attempting to send bogus client price must be ignored by Pydantic/server)
    order_resp = client.post(
        "/api/orders",
        headers=user_a,
        json={"delivery_address": "10 Indiranagar, Bengaluru", "idempotency_key": "idem-1"},
    )
    assert order_resp.status_code == 201
    order = order_resp.json()
    assert order["status"] == "PLACED"
    assert float(order["total_amount"]) == 400.00
    assert order["items"][0]["dish_name_snapshot"] == "Mysore Masala Dosa"
    assert order["delivery_address_snapshot"] == "10 Indiranagar, Bengaluru"

    # Replaying with the same idempotency key returns the exact same order
    replay = client.post(
        "/api/orders",
        headers=user_a,
        json={"delivery_address": "10 Indiranagar, Bengaluru", "idempotency_key": "idem-1"},
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == order["id"]

    # Cart is now empty after conversion
    assert client.get("/api/cart", headers=user_a).json()["items"] == []

    # User B cannot read User A's order
    assert client.get(f"/api/orders/{order['id']}", headers=user_b).status_code == 404
    assert client.get("/api/orders", headers=user_b).json()["total"] == 0

    # User A can list and retrieve their own order
    assert client.get("/api/orders", headers=user_a).json()["total"] == 1
    assert client.get(f"/api/orders/{order['id']}", headers=user_a).status_code == 200


def test_closed_restaurant_rejected(client: TestClient, seeded_catalog):
    user = _eval_headers(client, diet="veg")
    resp = client.post("/api/cart/items", headers=user, json={"dish_id": "D0008", "quantity": 1})
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "RESTAURANT_CLOSED"

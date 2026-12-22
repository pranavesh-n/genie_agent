from fastapi.testclient import TestClient


def test_restaurant_listing_and_filters(client: TestClient, seeded_catalog):
    all_resp = client.get("/api/restaurants")
    assert all_resp.status_code == 200
    body = all_resp.json()
    assert body["total"] == 3
    assert len(body["items"]) == 3

    city_resp = client.get("/api/restaurants", params={"city": "bengaluru", "is_open": True})
    assert city_resp.status_code == 200
    assert [r["id"] for r in city_resp.json()["items"]] == ["R001"]

    cuisine_resp = client.get("/api/restaurants", params={"cuisine": "biryani"})
    assert [r["id"] for r in cuisine_resp.json()["items"]] == ["R002"]

    rating_resp = client.get("/api/restaurants", params={"min_rating": 4.5})
    assert [r["id"] for r in rating_resp.json()["items"]] == ["R001"]

    price_band_resp = client.get("/api/restaurants", params={"max_price_band": 1})
    assert [r["id"] for r in price_band_resp.json()["items"]] == ["R013"]

    veg_resp = client.get("/api/restaurants", params={"veg_only": True})
    assert veg_resp.json()["total"] == 3


def test_restaurant_menu_and_safety_annotations(client: TestClient, seeded_catalog):
    # Unauthenticated menu returns dishes without safety evaluation
    resp = client.get("/api/restaurants/R001/menu")
    assert resp.status_code == 200
    dishes = resp.json()
    assert len(dishes) == 6
    assert dishes[0]["safety"] is None

    # Authenticated menu annotates safe / unsafe / unknown per user profile
    tok = client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500},
    ).json()["token"]
    auth_resp = client.get(
        "/api/restaurants/R001/menu",
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert auth_resp.status_code == 200
    by_id = {d["id"]: d for d in auth_resp.json()}
    assert by_id["D0002"]["safety"]["status"] == "safe"      # Jain, no allergens
    assert by_id["D0001"]["safety"]["status"] == "unsafe"    # not Jain-friendly
    assert by_id["D0003"]["safety"]["status"] == "unsafe"    # contains peanut + not Jain
    assert by_id["D0006"]["safety"]["status"] == "unknown"   # unknown Jain & allergens

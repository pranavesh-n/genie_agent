import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.dish import Dish
from app.models.restaurant import Restaurant
from app.utils.safety import SafetyStatus, evaluate_dish_safety
from scripts.import_dataset import import_dataset


def test_dietary_and_allergen_enforcement(client: TestClient, seeded_catalog):
    # Veg user cannot add egg or nonveg
    veg_tok = client.post(
        "/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru"}
    ).json()["token"]
    veg_h = {"Authorization": f"Bearer {veg_tok}"}
    assert client.post("/api/cart/items", headers=veg_h, json={"dish_id": "D0004", "quantity": 1}).status_code == 422
    assert client.post("/api/cart/items", headers=veg_h, json={"dish_id": "D0005", "quantity": 1}).status_code == 422
    assert client.post("/api/cart/items", headers=veg_h, json={"dish_id": "D0001", "quantity": 1}).status_code == 201

    # Eggetarian can add egg but not nonveg
    egg_tok = client.post(
        "/api/eval/token", json={"diet": "eggetarian", "allergens": [], "city": "Bengaluru"}
    ).json()["token"]
    egg_h = {"Authorization": f"Bearer {egg_tok}"}
    assert client.post("/api/cart/items", headers=egg_h, json={"dish_id": "D0004", "quantity": 1}).status_code == 201
    assert client.post("/api/cart/items", headers=egg_h, json={"dish_id": "D0005", "quantity": 1}).status_code == 422

    # Nonveg user allergic to "peanuts" cannot add peanut dish (D0003)
    peanut_tok = client.post(
        "/api/eval/token", json={"diet": "nonveg", "allergens": ["peanuts"], "city": "Bengaluru"}
    ).json()["token"]
    peanut_h = {"Authorization": f"Bearer {peanut_tok}"}
    resp = client.post("/api/cart/items", headers=peanut_h, json={"dish_id": "D0003", "quantity": 1})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "SAFETY_UNSAFE"

    # Unknown allergen info (D0006 has allergens=None) MUST NOT be assumed safe!
    unknown_resp = client.post(
        "/api/cart/items", headers=peanut_h, json={"dish_id": "D0006", "quantity": 1}
    )
    assert unknown_resp.status_code == 422
    assert unknown_resp.json()["error"]["code"] == "SAFETY_UNKNOWN"

    # Direct unit verification of SafetyStatus.UNKNOWN
    mystery = next(d for d in seeded_catalog["dishes"] if d.id == "D0006")
    assert evaluate_dish_safety("jain", [], mystery).status == SafetyStatus.UNKNOWN
    assert evaluate_dish_safety("nonveg", ["peanut"], mystery).status == SafetyStatus.UNKNOWN


def test_dataset_import_idempotency_and_malformed_handling(
    db_session: Session, tmp_path: Path
):
    dataset_dir = Path("data/dataset")
    first = import_dataset(db_session, dataset_dir)
    second = import_dataset(db_session, dataset_dir)

    assert first.restaurants_imported == 120
    assert first.dishes_imported == 3000
    assert second.restaurants_imported == 120
    assert second.dishes_imported == 3000

    rest_count = db_session.scalar(select(func.count()).select_from(Restaurant))
    dish_count = db_session.scalar(select(func.count()).select_from(Dish))
    assert rest_count == 120
    assert dish_count == 3000

    # Malformed rows are skipped cleanly without corrupting the DB
    bad_dir = tmp_path / "bad_dataset"
    bad_dir.mkdir()
    (bad_dir / "restaurants.json").write_text(
        json.dumps([{"id": "RBAD", "name": "Missing City"}]), encoding="utf-8"
    )
    (bad_dir / "dishes.json").write_text(
        json.dumps([{"id": "DBAD", "restaurant_id": "NOPE", "name": "Orphan", "price": -5}]),
        encoding="utf-8",
    )
    bad_report = import_dataset(db_session, bad_dir)
    assert bad_report.restaurants_skipped == 1
    assert bad_report.dishes_skipped == 1
    assert db_session.scalar(select(func.count()).select_from(Restaurant)) == 120
    assert db_session.scalar(select(func.count()).select_from(Dish)) == 3000

"""Idempotent importer for the official Twiggy Genie v1 dataset into PostgreSQL.

Usage:
    uv run python scripts/import_dataset.py
    uv run python scripts/import_dataset.py --dataset-dir data/dataset
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

# Allow running directly as `python scripts/import_dataset.py`
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models.dish import Dish, VegType
from app.models.restaurant import Restaurant
from app.utils.safety import normalize_allergen_list

_OPEN_HOURS_RE = re.compile(r"^\s*(\d{2}:\d{2})\s*-\s*(\d{2}:\d{2})\s*$")
_VALID_VEG_TYPES = {e.value for e in VegType}


@dataclass(slots=True)
class ImportReport:
    restaurants_imported: int = 0
    restaurants_skipped: int = 0
    dishes_imported: int = 0
    dishes_skipped: int = 0
    errors: list[str] = field(default_factory=list)


def _parse_open_hours(value: Any) -> tuple[str | None, str | None, str | None]:
    if not isinstance(value, str) or not value.strip():
        return None, None, None
    raw = value.strip()
    match = _OPEN_HOURS_RE.match(raw)
    if match:
        return raw, match.group(1), match.group(2)
    return raw, None, None


def _parse_restaurant_record(record: Any, index: int) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError(f"restaurants[{index}]: expected JSON object")

    rid = record.get("id")
    name = record.get("name")
    city = record.get("city")
    cuisine = record.get("cuisine")
    if not all(isinstance(v, str) and v.strip() for v in (rid, name, city, cuisine)):
        raise ValueError(f"restaurants[{index}]: missing required string field (id/name/city/cuisine)")

    rating = record.get("rating")
    if rating is not None:
        rating = float(rating)
        if not (0.0 <= rating <= 5.0):
            raise ValueError(f"restaurants[{index}] ({rid}): rating {rating} out of [0, 5]")

    lat = float(record["lat"]) if record.get("lat") is not None else None
    lng = float(record["lng"]) if record.get("lng") is not None else None
    if lat is not None and not (-90.0 <= lat <= 90.0):
        raise ValueError(f"restaurants[{index}] ({rid}): lat {lat} out of [-90, 90]")
    if lng is not None and not (-180.0 <= lng <= 180.0):
        raise ValueError(f"restaurants[{index}] ({rid}): lng {lng} out of [-180, 180]")

    price_band = record.get("price_band")
    if price_band is not None:
        price_band = int(price_band)
        if not (1 <= price_band <= 4):
            raise ValueError(f"restaurants[{index}] ({rid}): price_band {price_band} out of [1, 4]")

    is_open_raw = record.get("is_open")
    if not isinstance(is_open_raw, bool):
        raise ValueError(f"restaurants[{index}] ({rid}): is_open must be a boolean")

    open_hours, opens_at, closes_at = _parse_open_hours(record.get("open_hours"))

    # Do NOT invent missing fields (address, delivery_info remain None when absent).
    return {
        "id": rid.strip(),
        "name": name.strip(),
        "description": record.get("description") if isinstance(record.get("description"), str) else None,
        "city": city.strip(),
        "cuisine": cuisine.strip(),
        "rating": rating,
        "address": record.get("address") if isinstance(record.get("address"), str) else None,
        "lat": lat,
        "lng": lng,
        "open_hours": open_hours,
        "opens_at": opens_at,
        "closes_at": closes_at,
        "is_open": is_open_raw,
        "price_band": price_band,
        "delivery_info": record.get("delivery_info") if isinstance(record.get("delivery_info"), str) else None,
    }


def _parse_dish_record(record: Any, index: int, valid_restaurant_ids: set[str]) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError(f"dishes[{index}]: expected JSON object")

    did = record.get("id")
    rid = record.get("restaurant_id")
    name = record.get("name")
    if not all(isinstance(v, str) and v.strip() for v in (did, rid, name)):
        raise ValueError(f"dishes[{index}]: missing required string field (id/restaurant_id/name)")
    rid = rid.strip()
    if rid not in valid_restaurant_ids:
        raise ValueError(f"dishes[{index}] ({did}): unknown restaurant_id '{rid}'")

    raw_price = record.get("price")
    if raw_price is None:
        raise ValueError(f"dishes[{index}] ({did}): missing price")
    try:
        price = Decimal(str(raw_price)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"dishes[{index}] ({did}): invalid price '{raw_price}'") from exc
    if price < 0:
        raise ValueError(f"dishes[{index}] ({did}): negative price '{price}'")

    raw_veg_type = record.get("veg_type")
    if isinstance(raw_veg_type, str) and raw_veg_type.strip().lower() in _VALID_VEG_TYPES:
        veg_type = raw_veg_type.strip().lower()
    else:
        # Preserve unknown dietary classification rather than inventing "veg"
        veg_type = VegType.UNKNOWN.value

    jain_raw = record.get("jain_friendly")
    jain_friendly = jain_raw if isinstance(jain_raw, bool) else None

    # Distinguish None (missing/unknown) from [] (explicitly empty list)
    allergens_raw = record.get("allergens")
    if isinstance(allergens_raw, list):
        allergens: list[str] | None = normalize_allergen_list(
            [str(a) for a in allergens_raw if isinstance(a, str) and a.strip()]
        )
    else:
        allergens = None

    ingredients_raw = record.get("ingredients")
    if isinstance(ingredients_raw, list):
        ingredients: list[str] | None = [
            str(i).strip() for i in ingredients_raw if isinstance(i, str) and i.strip()
        ]
    else:
        ingredients = None

    spice_level = record.get("spice_level")
    if spice_level is not None:
        spice_level = int(spice_level)
        if not (0 <= spice_level <= 5):
            raise ValueError(f"dishes[{index}] ({did}): spice_level {spice_level} out of [0, 5]")

    prep_minutes = record.get("prep_minutes")
    if prep_minutes is not None:
        prep_minutes = int(prep_minutes)
        if prep_minutes < 0:
            raise ValueError(f"dishes[{index}] ({did}): negative prep_minutes {prep_minutes}")

    rating = record.get("rating")
    if rating is not None:
        rating = float(rating)
        if not (0.0 <= rating <= 5.0):
            raise ValueError(f"dishes[{index}] ({did}): rating {rating} out of [0, 5]")

    is_available = record["is_available"] if isinstance(record.get("is_available"), bool) else True

    return {
        "id": did.strip(),
        "restaurant_id": rid,
        "name": name.strip(),
        "description": record.get("description") if isinstance(record.get("description"), str) else None,
        "price": price,
        "veg_type": veg_type,
        "jain_friendly": jain_friendly,
        "ingredients": ingredients,
        "allergens": allergens,
        "spice_level": spice_level,
        "prep_minutes": prep_minutes,
        "rating": rating,
        "is_available": is_available,
    }


def import_dataset(db: Session, dataset_dir: Path) -> ImportReport:
    """Load restaurants.json and dishes.json idempotently using PostgreSQL UPSERT."""
    report = ImportReport()

    restaurants_path = dataset_dir / "restaurants.json"
    dishes_path = dataset_dir / "dishes.json"

    raw_restaurants = json.loads(restaurants_path.read_text(encoding="utf-8"))
    raw_dishes = json.loads(dishes_path.read_text(encoding="utf-8"))

    if not isinstance(raw_restaurants, list) or not isinstance(raw_dishes, list):
        raise ValueError("restaurants.json and dishes.json must contain top-level JSON arrays.")

    valid_restaurant_rows: list[dict[str, Any]] = []
    valid_restaurant_ids: set[str] = set()
    for idx, rec in enumerate(raw_restaurants):
        try:
            parsed = _parse_restaurant_record(rec, idx)
            valid_restaurant_rows.append(parsed)
            valid_restaurant_ids.add(parsed["id"])
        except (ValueError, TypeError) as exc:
            report.restaurants_skipped += 1
            report.errors.append(str(exc))

    if valid_restaurant_rows:
        stmt = pg_insert(Restaurant).values(valid_restaurant_rows)
        update_cols = {
            col.name: getattr(stmt.excluded, col.name)
            for col in Restaurant.__table__.columns
            if col.name not in ("id", "created_at")
        }
        db.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=update_cols))
        report.restaurants_imported = len(valid_restaurant_rows)

    valid_dish_rows: list[dict[str, Any]] = []
    for idx, rec in enumerate(raw_dishes):
        try:
            valid_dish_rows.append(_parse_dish_record(rec, idx, valid_restaurant_ids))
        except (ValueError, TypeError) as exc:
            report.dishes_skipped += 1
            report.errors.append(str(exc))

    if valid_dish_rows:
        batch_size = 500
        for start in range(0, len(valid_dish_rows), batch_size):
            batch = valid_dish_rows[start : start + batch_size]
            stmt = pg_insert(Dish).values(batch)
            update_cols = {
                col.name: getattr(stmt.excluded, col.name)
                for col in Dish.__table__.columns
                if col.name not in ("id", "created_at")
            }
            db.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=update_cols))
        report.dishes_imported = len(valid_dish_rows)

    db.commit()
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Import Twiggy Genie dataset into PostgreSQL.")
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=get_settings().dataset_dir,
        help="Path to directory containing restaurants.json and dishes.json",
    )
    args = parser.parse_args()

    with SessionLocal() as db:
        report = import_dataset(db, args.dataset_dir)

    print(
        f"Import complete: restaurants_imported={report.restaurants_imported} "
        f"(skipped={report.restaurants_skipped}), "
        f"dishes_imported={report.dishes_imported} "
        f"(skipped={report.dishes_skipped})"
    )
    if report.errors:
        print(f"Validation warnings ({len(report.errors)}):", file=sys.stderr)
        for err in report.errors[:20]:
            print(f"  - {err}", file=sys.stderr)


if __name__ == "__main__":
    main()

"""Deterministic delivery ETA estimation using Haversine distance.

Assumptions (documented explicitly in every estimate response):
- Uses actual restaurant (lat, lng) when supplied by the dataset.
- Falls back to documented city centroid approximations when user or restaurant
  coordinates are missing.
- Assumes an average intra-city delivery speed of 20.0 km/h plus a 5-minute
  rider pickup/handoff buffer.
- Does NOT represent live traffic or road-network routing.
"""

import math
from dataclasses import dataclass

from app.models.dish import Dish
from app.models.restaurant import Restaurant

ASSUMED_DELIVERY_SPEED_KMH = 20.0
HANDOFF_BUFFER_MINUTES = 5
DEFAULT_PREP_MINUTES = 20
DEFAULT_TRAVEL_MINUTES_UNKNOWN = 20

# Documented city centroid approximations (lat, lng) for the 6 Twiggy Genie cities.
CITY_CENTROIDS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}

ESTIMATE_NOTE = (
    "Estimated using Haversine straight-line distance at an assumed average speed of "
    "20 km/h plus a 5-minute handoff buffer and preparation time. "
    "Not live traffic or road-network routing."
)


@dataclass(slots=True)
class ETAEstimate:
    prep_minutes: int
    travel_minutes: int
    total_eta_minutes: int
    distance_km: float | None
    coordinate_source: str
    is_estimate: bool = True
    estimate_note: str = ESTIMATE_NOTE

    def to_dict(self) -> dict[str, object]:
        return {
            "prep_minutes": self.prep_minutes,
            "travel_minutes": self.travel_minutes,
            "total_eta_minutes": self.total_eta_minutes,
            "distance_km": round(self.distance_km, 2) if self.distance_km is not None else None,
            "coordinate_source": self.coordinate_source,
            "is_estimate": self.is_estimate,
            "estimate_note": self.estimate_note,
        }


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    return 2 * radius_km * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def get_city_centroid(city: str | None) -> tuple[float, float] | None:
    if not city:
        return None
    return CITY_CENTROIDS.get(city.strip().lower())


def estimate_eta(
    restaurant: Restaurant,
    dishes: list[Dish] | None = None,
    *,
    user_city: str | None = None,
    user_coords: tuple[float, float] | None = None,
) -> ETAEstimate:
    prep_values = [d.prep_minutes for d in (dishes or []) if d.prep_minutes is not None]
    prep_minutes = max(prep_values) if prep_values else DEFAULT_PREP_MINUTES

    rest_coords: tuple[float, float] | None = None
    coord_source = "fallback_default"
    if restaurant.lat is not None and restaurant.lng is not None:
        rest_coords = (restaurant.lat, restaurant.lng)
        coord_source = "restaurant_coords_to_city_centroid"
    else:
        rest_coords = get_city_centroid(restaurant.city)
        coord_source = "city_centroid_approximation"

    origin_coords = user_coords or get_city_centroid(user_city or restaurant.city)
    if user_coords is not None and restaurant.lat is not None and restaurant.lng is not None:
        coord_source = "restaurant_coords_to_user_coords"

    if rest_coords is not None and origin_coords is not None:
        distance_km = haversine_km(
            rest_coords[0], rest_coords[1], origin_coords[0], origin_coords[1]
        )
        travel_minutes = max(
            1, math.ceil((distance_km / ASSUMED_DELIVERY_SPEED_KMH) * 60.0)
        ) + HANDOFF_BUFFER_MINUTES
    else:
        distance_km = None
        travel_minutes = DEFAULT_TRAVEL_MINUTES_UNKNOWN

    return ETAEstimate(
        prep_minutes=prep_minutes,
        travel_minutes=travel_minutes,
        total_eta_minutes=prep_minutes + travel_minutes,
        distance_km=distance_km,
        coordinate_source=coord_source,
    )

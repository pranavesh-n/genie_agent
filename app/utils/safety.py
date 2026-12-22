from dataclasses import dataclass, field
from enum import StrEnum

from app.models.dish import Dish, VegType
from app.models.user import DietPreference


class SafetyStatus(StrEnum):
    SAFE = "safe"
    UNSAFE = "unsafe"
    UNKNOWN = "unknown"


# Normalize common plural/synonym forms so eval profiles like ["peanuts"] match dataset "peanut".
_ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "nut": "tree_nut",
    "nuts": "tree_nut",
    "egg": "egg",
    "eggs": "egg",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "soy": "soy",
    "soya": "soy",
    "shellfish": "shellfish",
    "shrimp": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
}


def normalize_allergen(value: str) -> str:
    cleaned = value.strip().lower().replace("-", "_").replace(" ", "_")
    return _ALLERGEN_ALIASES.get(cleaned, cleaned)


def normalize_allergen_list(values: list[str] | None) -> list[str]:
    if not values:
        return []
    seen: set[str] = set()
    normalized: list[str] = []
    for item in values:
        token = normalize_allergen(item)
        if token and token not in seen:
            seen.add(token)
            normalized.append(token)
    return normalized


@dataclass(slots=True)
class SafetyResult:
    status: SafetyStatus
    reasons: list[str] = field(default_factory=list)

    @property
    def is_allowed(self) -> bool:
        return self.status == SafetyStatus.SAFE


def evaluate_dish_safety(
    user_diet: str,
    user_allergens: list[str] | None,
    dish: Dish,
) -> SafetyResult:
    """Evaluate dish safety strictly against user diet and allergens.

    Rules:
    - Confirmed violations -> SafetyStatus.UNSAFE
    - Missing/unknown diet, Jain flag, or allergen data -> SafetyStatus.UNKNOWN
      (never assumed safe!)
    - Explicitly safe across all checks -> SafetyStatus.SAFE
    """
    unsafe_reasons: list[str] = []
    unknown_reasons: list[str] = []

    diet = user_diet.strip().lower()
    veg_type = (dish.veg_type or VegType.UNKNOWN.value).strip().lower()

    # 1. Dietary classification checks
    if veg_type == VegType.UNKNOWN.value:
        unknown_reasons.append(f"Dish '{dish.name}' has unknown dietary classification.")
    elif diet == DietPreference.JAIN.value:
        if veg_type != VegType.VEG.value:
            unsafe_reasons.append(
                f"Dish '{dish.name}' is '{veg_type}', which conflicts with a Jain diet."
            )
        elif dish.jain_friendly is False:
            unsafe_reasons.append(f"Dish '{dish.name}' is not Jain-friendly.")
        elif dish.jain_friendly is None:
            unknown_reasons.append(f"Dish '{dish.name}' has unknown Jain compatibility.")
    elif diet == DietPreference.VEG.value:
        if veg_type != VegType.VEG.value:
            unsafe_reasons.append(
                f"Dish '{dish.name}' is '{veg_type}', which conflicts with a vegetarian diet."
            )
    elif diet == DietPreference.EGGETARIAN.value:
        if veg_type not in (VegType.VEG.value, VegType.EGG.value):
            unsafe_reasons.append(
                f"Dish '{dish.name}' is '{veg_type}', which conflicts with an eggetarian diet."
            )
    elif diet == DietPreference.NONVEG.value:
        pass
    else:
        unknown_reasons.append(f"Unrecognized user dietary preference '{user_diet}'.")

    # 2. Allergen checks
    normalized_user_allergens = set(normalize_allergen_list(user_allergens))
    if normalized_user_allergens:
        if dish.allergens is None:
            unknown_reasons.append(
                f"Dish '{dish.name}' has missing/unknown allergen information."
            )
        else:
            dish_allergens = set(normalize_allergen_list(dish.allergens))
            conflicts = sorted(normalized_user_allergens & dish_allergens)
            if conflicts:
                unsafe_reasons.append(
                    f"Dish '{dish.name}' contains restricted allergen(s): {', '.join(conflicts)}."
                )

    if unsafe_reasons:
        return SafetyResult(status=SafetyStatus.UNSAFE, reasons=unsafe_reasons + unknown_reasons)
    if unknown_reasons:
        return SafetyResult(status=SafetyStatus.UNKNOWN, reasons=unknown_reasons)
    return SafetyResult(status=SafetyStatus.SAFE, reasons=[])

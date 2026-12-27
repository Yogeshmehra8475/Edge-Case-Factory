"""Deterministic coupon model and safe, data-only test-suite evaluation."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any


MODEL_RULES = [
    "SAVE10 gives 10% off when the subtotal is at least $50; the discount is capped at $20.",
    "Coupon codes are case-insensitive after surrounding whitespace is removed.",
    "Unknown or blank coupon codes give no discount.",
    "The subtotal cannot be negative; percentage discounts round half up to cents.",
]

REQUIREMENTS = [
    {"id": "R1", "label": "SAVE10 percentage discount"},
    {"id": "R2", "label": "$50 minimum boundary"},
    {"id": "R3", "label": "$20 discount cap"},
    {"id": "R4", "label": "Unknown coupon is rejected"},
    {"id": "R5", "label": "Zero subtotal is safe"},
]

_REQUIREMENT_IDS = {item["id"] for item in REQUIREMENTS}
MAX_CASES = 30
MAX_SUBTOTAL_CENTS = 10_000_000


class CaseValidationError(ValueError):
    def __init__(
        self, message: str, category: str, fields: tuple[str, ...] = ()
    ) -> None:
        super().__init__(message)
        self.category = category
        self.fields = fields


def _coupon(value: str) -> str:
    return value.strip().upper()


def evaluate_order(subtotal_cents: int, coupon: str) -> dict[str, Any]:
    """Run the built-in coupon model for one order."""
    if isinstance(subtotal_cents, bool) or not isinstance(subtotal_cents, int):
        raise ValueError("subtotal_cents must be an integer number of cents")
    if not 0 <= subtotal_cents <= MAX_SUBTOTAL_CENTS:
        raise ValueError("subtotal_cents must be between 0 and 10000000")
    if not isinstance(coupon, str) or len(coupon) > 40:
        raise ValueError("coupon must be a string of at most 40 characters")

    normalized = _coupon(coupon)
    eligible = normalized == "SAVE10" and subtotal_cents >= 5000
    discount = min((subtotal_cents * 10 + 50) // 100, 2000) if eligible else 0
    return {
        "subtotal_cents": subtotal_cents,
        "coupon": coupon,
        "discount_cents": discount,
        "total_cents": subtotal_cents - discount,
        "message": (
            "10% discount applied"
            if discount
            else "Minimum spend is $50.00"
            if normalized == "SAVE10" and subtotal_cents < 5000
            else "Coupon not recognized"
            if normalized
            else "Enter a coupon code"
        ),
    }


def reference_order(subtotal_cents: int, coupon: str) -> dict[str, Any]:
    """Independently calculate the expected result from the documented rules."""
    if isinstance(subtotal_cents, bool) or not isinstance(subtotal_cents, int):
        raise ValueError("subtotal_cents must be an integer number of cents")
    if not 0 <= subtotal_cents <= MAX_SUBTOTAL_CENTS:
        raise ValueError("subtotal_cents must be between 0 and 10000000")
    if not isinstance(coupon, str) or len(coupon) > 40:
        raise ValueError("coupon must be a string of at most 40 characters")

    normalized = coupon.strip().upper()
    if normalized == "SAVE10" and subtotal_cents >= 5000:
        rounded_discount = int(
            (Decimal(subtotal_cents) * Decimal("0.10")).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        discount = min(rounded_discount, 2000)
        message = "10% discount applied"
    elif normalized == "SAVE10":
        discount = 0
        message = "Minimum spend is $50.00"
    elif normalized:
        discount = 0
        message = "Coupon not recognized"
    else:
        discount = 0
        message = "Enter a coupon code"
    return {
        "subtotal_cents": subtotal_cents,
        "coupon": coupon,
        "discount_cents": discount,
        "total_cents": subtotal_cents - discount,
        "message": message,
    }


def demo_cases() -> list[dict[str, Any]]:
    """Return deterministic example cases; they are suggestions, not measurements."""
    return [
        {
            "id": "demo-1",
            "title": "Just below the minimum",
            "journey": "A shopper enters SAVE10 with a $49.99 basket.",
            "requirement_id": "R2",
            "subtotal_cents": 4999,
            "coupon": "SAVE10",
        },
        {
            "id": "demo-2",
            "title": "Exactly at the minimum",
            "journey": "A shopper reaches $50.00 and applies SAVE10.",
            "requirement_id": "R2",
            "subtotal_cents": 5000,
            "coupon": "SAVE10",
        },
        {
            "id": "demo-3",
            "title": "Discount without a cap",
            "journey": "A $199.99 basket gets the full ten-percent discount.",
            "requirement_id": "R1",
            "subtotal_cents": 19999,
            "coupon": "SAVE10",
        },
        {
            "id": "demo-4",
            "title": "At the discount cap",
            "journey": "A $250.00 basket reaches the $20 discount ceiling.",
            "requirement_id": "R3",
            "subtotal_cents": 25000,
            "coupon": "SAVE10",
        },
        {
            "id": "demo-5",
            "title": "Above the discount cap",
            "journey": "A $500 basket stays capped at $20 off.",
            "requirement_id": "R3",
            "subtotal_cents": 50000,
            "coupon": "SAVE10",
        },
        {
            "id": "demo-6",
            "title": "Case and whitespace normalization",
            "journey": "A shopper pastes a lowercase code with extra spaces.",
            "requirement_id": "R1",
            "subtotal_cents": 10000,
            "coupon": " save10 ",
        },
        {
            "id": "demo-7",
            "title": "Unknown promotion",
            "journey": "A shopper tries an expired, unrecognized code.",
            "requirement_id": "R4",
            "subtotal_cents": 10000,
            "coupon": "EXPIRED",
        },
        {
            "id": "demo-8",
            "title": "Empty basket",
            "journey": "A shopper enters a valid code before adding items.",
            "requirement_id": "R5",
            "subtotal_cents": 0,
            "coupon": "SAVE10",
        },
    ]


def validate_cases(value: Any) -> list[dict[str, Any]]:
    """Validate generated JSON strictly; return only inert test-case data."""
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_CASES:
        raise CaseValidationError(
            f"cases must be a list of 1 to {MAX_CASES} items",
            "case_count",
            ("cases",),
        )
    cases = []
    seen_ids = set()
    required_keys = {
        "id",
        "title",
        "journey",
        "requirement_id",
        "subtotal_cents",
        "coupon",
    }
    for index, item in enumerate(value, start=1):
        if not isinstance(item, dict):
            raise CaseValidationError(
                f"case {index} must contain exactly the required fields",
                "case_object",
            )
        if set(item) != required_keys:
            missing_fields = tuple(sorted(required_keys.difference(item)))
            raise CaseValidationError(
                f"case {index} must contain exactly the required fields",
                "field_set",
                missing_fields,
            )
        text_fields = ("id", "title", "journey", "requirement_id")
        invalid_text_types = tuple(
            key for key in (*text_fields, "coupon") if not isinstance(item[key], str)
        )
        if invalid_text_types:
            raise CaseValidationError(
                f"case {index} contains a missing or invalid text field",
                "text_type",
                invalid_text_types,
            )
        empty_text_fields = tuple(
            key for key in text_fields if not item[key].strip()
        )
        if empty_text_fields:
            raise CaseValidationError(
                f"case {index} contains a missing or invalid text field",
                "text_empty",
                empty_text_fields,
            )
        text_limits = {"id": 40, "title": 100, "journey": 400}
        too_long_fields = tuple(
            key for key, limit in text_limits.items() if len(item[key]) > limit
        )
        if too_long_fields:
            raise CaseValidationError(
                f"case {index} has a text field that is too long",
                "text_length",
                too_long_fields,
            )
        if item["id"] in seen_ids:
            raise CaseValidationError(
                "case ids must be unique", "duplicate_id", ("id",)
            )
        seen_ids.add(item["id"])
        if item["requirement_id"] not in _REQUIREMENT_IDS:
            raise CaseValidationError(
                f"case {index} references an unknown requirement",
                "requirement_id",
                ("requirement_id",),
            )
        if (
            isinstance(item["subtotal_cents"], bool)
            or not isinstance(item["subtotal_cents"], int)
            or not 0 <= item["subtotal_cents"] <= MAX_SUBTOTAL_CENTS
        ):
            raise CaseValidationError(
                f"case {index} subtotal_cents is out of range",
                "subtotal_cents",
                ("subtotal_cents",),
            )
        if len(item["coupon"]) > 40:
            raise CaseValidationError(
                f"case {index} coupon is too long",
                "coupon_length",
                ("coupon",),
            )
        cases.append(dict(item))
    return cases


def _run_mutant(name: str, subtotal: int, coupon: str) -> dict[str, Any]:
    normalized = _coupon(coupon)
    known = normalized == "SAVE10"
    if name == "minimum_is_exclusive":
        eligible = known and subtotal > 5000
    elif name == "discount_is_uncapped":
        eligible = known and subtotal >= 5000
    elif name == "coupon_is_case_sensitive":
        eligible = coupon.strip() == "SAVE10" and subtotal >= 5000
    elif name == "unknown_codes_get_discount":
        eligible = subtotal >= 5000
    elif name == "minimum_is_ignored":
        eligible = known
    else:
        raise ValueError("unknown toy mutant")

    discount = (subtotal * 10 + 50) // 100 if eligible else 0
    if name != "discount_is_uncapped":
        discount = min(discount, 2000)
    discount = min(discount, subtotal)
    return {"discount_cents": discount, "total_cents": subtotal - discount}


MUTANTS = [
    {"id": "minimum_is_exclusive", "label": "Minimum uses > instead of ≥"},
    {"id": "discount_is_uncapped", "label": "Maximum discount cap removed"},
    {"id": "coupon_is_case_sensitive", "label": "Coupon matching is case-sensitive"},
    {"id": "unknown_codes_get_discount", "label": "Unknown codes receive a discount"},
    {"id": "minimum_is_ignored", "label": "Minimum spend check removed"},
]


def evaluate_suite(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Measure model outcomes, requirement probes, and toy-mutant detections."""
    validated = validate_cases(cases)
    results = []
    for case in validated:
        expected = reference_order(case["subtotal_cents"], case["coupon"])
        actual = evaluate_order(case["subtotal_cents"], case["coupon"])
        mutant_results = []
        for mutant in MUTANTS:
            output = _run_mutant(
                mutant["id"], case["subtotal_cents"], case["coupon"]
            )
            killed = (
                output["discount_cents"] != expected["discount_cents"]
                or output["total_cents"] != expected["total_cents"]
            )
            mutant_results.append(
                {"mutant_id": mutant["id"], "killed": killed, **output}
            )
        results.append(
            {
                **case,
                "expected": expected,
                "actual": actual,
                "passed": expected == actual,
                "mutants": mutant_results,
            }
        )

    amounts = {case["subtotal_cents"] for case in validated}
    requirements = [
        {
            **item,
            "covered": (
                any(
                    _coupon(case["coupon"]) == "SAVE10"
                    and case["subtotal_cents"] >= 5000
                    for case in validated
                )
                if item["id"] == "R1"
                else (4999 in amounts and 5000 in amounts)
                if item["id"] == "R2"
                else any(
                    _coupon(case["coupon"]) == "SAVE10"
                    and case["subtotal_cents"] >= 25000
                    for case in validated
                )
                if item["id"] == "R3"
                else any(
                    _coupon(case["coupon"])
                    and _coupon(case["coupon"]) != "SAVE10"
                    for case in validated
                )
                if item["id"] == "R4"
                else 0 in amounts
            ),
        }
        for item in REQUIREMENTS
    ]
    killed_mutants = [
        {
            **mutant,
            "killed": any(
                result["mutants"][index]["killed"] for result in results
            ),
        }
        for index, mutant in enumerate(MUTANTS)
    ]
    killed_count = sum(mutant["killed"] for mutant in killed_mutants)
    return {
        "cases": results,
        "requirements": requirements,
        "coverage_percent": round(
            100 * sum(item["covered"] for item in requirements) / len(requirements)
        ),
        "mutants": killed_mutants,
        "mutant_score_percent": round(100 * killed_count / len(MUTANTS)),
        "mutants_killed": killed_count,
        "mutants_total": len(MUTANTS),
    }

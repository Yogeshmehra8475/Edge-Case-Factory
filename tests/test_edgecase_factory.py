import ast
import unittest
from unittest.mock import patch

from app import export_tests
from edgecase_factory import (
    demo_cases,
    evaluate_order,
    evaluate_suite,
    reference_order,
    validate_cases,
)


class CouponModelTests(unittest.TestCase):
    def test_minimum_boundary_and_discount_cap(self):
        self.assertEqual(evaluate_order(4999, "SAVE10")["discount_cents"], 0)
        self.assertEqual(evaluate_order(5000, "SAVE10")["discount_cents"], 500)
        capped = evaluate_order(25000, "SAVE10")
        self.assertEqual((capped["discount_cents"], capped["total_cents"]), (2000, 23000))
        self.assertEqual(evaluate_order(50000, "SAVE10")["discount_cents"], 2000)

    def test_coupon_normalization_unknown_codes_and_rounding(self):
        self.assertEqual(evaluate_order(10000, " save10 ")["discount_cents"], 1000)
        self.assertEqual(evaluate_order(10000, "EXPIRED")["discount_cents"], 0)
        self.assertEqual(evaluate_order(0, "SAVE10")["total_cents"], 0)
        self.assertEqual(evaluate_order(5005, "SAVE10")["discount_cents"], 501)
        self.assertEqual(reference_order(5005, "SAVE10")["discount_cents"], 501)

    def test_rejects_invalid_subtotals_and_coupon_values(self):
        for subtotal in (-1, 10_000_001, True, 1.5):
            with self.subTest(subtotal=subtotal), self.assertRaises(ValueError):
                evaluate_order(subtotal, "SAVE10")
        with self.assertRaises(ValueError):
            evaluate_order(10000, "X" * 41)


class SuiteEvaluationTests(unittest.TestCase):
    def test_offline_suite_covers_all_probes_and_kills_all_toy_mutants(self):
        result = evaluate_suite(demo_cases())
        self.assertEqual(result["coverage_percent"], 100)
        self.assertEqual(result["mutant_score_percent"], 100)
        self.assertTrue(all(case["passed"] for case in result["cases"]))
        self.assertTrue(all(item["covered"] for item in result["requirements"]))
        self.assertTrue(all(item["killed"] for item in result["mutants"]))

    def test_coverage_comes_from_inputs_not_generated_requirement_labels(self):
        cases = [{**case, "requirement_id": "R1"} for case in demo_cases()]
        result = evaluate_suite(cases)
        self.assertEqual(result["coverage_percent"], 100)

    def test_actual_is_compared_to_independent_reference_expectation(self):
        def faulty_model(subtotal, coupon):
            result = evaluate_order(subtotal, coupon)
            return {**result, "total_cents": result["total_cents"] + 1}

        with patch("edgecase_factory.evaluate_order", side_effect=faulty_model):
            result = evaluate_suite([demo_cases()[1]])
        self.assertFalse(result["cases"][0]["passed"])
        self.assertEqual(result["cases"][0]["expected"]["total_cents"], 4500)
        self.assertEqual(result["cases"][0]["actual"]["total_cents"], 4501)

    def test_structured_case_validation_rejects_extra_fields_and_unknown_rules(self):
        case = demo_cases()[0]
        with self.assertRaises(ValueError):
            validate_cases([{**case, "python": "arbitrary code"}])
        with self.assertRaises(ValueError):
            validate_cases([{**case, "requirement_id": "R999"}])
        with self.assertRaises(ValueError):
            validate_cases([{**case, "subtotal_cents": True}])

    def test_structured_case_validation_allows_blank_coupon_codes(self):
        case = {**demo_cases()[0], "coupon": ""}
        self.assertEqual(validate_cases([case])[0]["coupon"], "")

    def test_export_is_reviewable_python_and_escapes_generated_text(self):
        case = {
            **demo_cases()[0],
            "title": 'Quote " and newline\nstill data',
            "coupon": 'SAVE10"; not code',
        }
        source = export_tests([case])
        ast.parse(source)
        self.assertIn("GeneratedCouponCases", source)
        self.assertIn("Quote \\\" and newline\\nstill data", source)
        self.assertNotIn('"; not code\n', source)


if __name__ == "__main__":
    unittest.main()

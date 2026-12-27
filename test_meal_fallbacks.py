import unittest

from main import apply_extra_fallbacks, build_prompt


class MealFallbacksTest(unittest.TestCase):
    def test_explicit_zero_is_kept(self):
        r = apply_extra_fallbacks({
            "name": "Coca-Cola 0,5 l", "calories": 210, "carbs": 53,
            "sugar": 53, "fat": 0, "fiber": 0, "salt": 0, "saturated_fat": 0,
        })
        self.assertEqual(r["fiber"], 0)
        self.assertEqual(r["salt"], 0)
        self.assertNotIn("Oszacowano", r["note"])

    def test_missing_values_are_estimated_and_named(self):
        r = apply_extra_fallbacks({
            "name": "Makaron z sosem", "calories": 700, "protein": 25,
            "carbs": 90, "fat": 25, "note": "Talerz makaronu.",
        })
        self.assertGreater(r["fiber"], 0)
        self.assertGreater(r["salt"], 0)
        self.assertGreater(r["saturated_fat"], 0)
        self.assertIn("Talerz makaronu.", r["note"])
        self.assertIn("błonnik", r["note"])
        self.assertIn("sól", r["note"])

    def test_portion_grams_and_extra_fields_pass_through(self):
        r = apply_extra_fallbacks({
            "name": "Owsianka", "calories": 400, "portion_grams": 350,
            "ingredients": [{"name": "Płatki owsiane", "grams": 60}],
            "fiber": 8, "salt": 0.1, "saturated_fat": 2,
        })
        self.assertEqual(r["portion_grams"], 350)
        self.assertEqual(r["ingredients"][0]["grams"], 60)

    def test_prompt_asks_for_weight_and_allows_ingredients(self):
        p = build_prompt("")
        self.assertIn("portion_grams", p)
        self.assertNotIn("Nie zwracaj listy ingredients.", p)


if __name__ == "__main__":
    unittest.main()

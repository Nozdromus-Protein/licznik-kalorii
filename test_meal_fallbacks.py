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


class RecipeCompletenessTest(unittest.TestCase):
    def test_flags_missing_ingredients(self):
        import main
        raw = {
            "calories": 1320,
            "ingredient_details": [
                {"name": "mąka", "amount_grams": 200, "calories_per_100g": 350},
                {"name": "jaja", "amount_grams": 110, "calories_per_100g": 143},
                {"name": "mleko", "amount_grams": 150, "calories_per_100g": 50},
            ],
        }
        self.assertIn("niekompletna", main.recipe_completeness_problem(raw))

    def test_accepts_consistent_recipe(self):
        import main
        raw = {
            "calories": 940,
            "ingredient_details": [
                {"name": "mąka", "amount_grams": 200, "calories_per_100g": 350},
                {"name": "jaja", "amount_grams": 110, "calories_per_100g": 143},
                {"name": "mleko", "amount_grams": 150, "calories_per_100g": 50},
            ],
        }
        self.assertIsNone(main.recipe_completeness_problem(raw))

    def test_retry_uses_corrected_answer(self):
        import main
        bad = {"calories": 1320, "ingredients": ["a"], "ingredient_details": [
            {"name": "mąka", "amount_grams": 200, "calories_per_100g": 350}]}
        good = {"calories": 700, "ingredients": ["a", "b"], "ingredient_details": [
            {"name": "mąka", "amount_grams": 200, "calories_per_100g": 350}]}
        prompts = []
        def call(prompt):
            prompts.append(prompt)
            return bad if len(prompts) == 1 else good
        self.assertIs(main.with_completeness_retry(call, "P"), good)
        self.assertIn("POPRAWKA", prompts[1])


if __name__ == "__main__":
    unittest.main()


class OptionalParamsTest(unittest.TestCase):
    def test_retries_without_optional_params_when_rejected(self):
        from main import create_with_optional_params
        calls = []

        def create(**kwargs):
            calls.append(kwargs)
            if "text" in kwargs:
                raise ValueError("Unsupported parameter: 'text.format'")
            return "ok"

        request = {
            "model": "m",
            "text": {"format": {"type": "json_object"}},
            "input": [{"content": [{"type": "input_image", "detail": "high"}]}],
        }
        self.assertEqual(create_with_optional_params(create, request, ("text", "detail")), "ok")
        self.assertNotIn("text", calls[1])
        self.assertNotIn("detail", calls[1]["input"][0]["content"][0])

    def test_other_errors_are_not_swallowed(self):
        from main import create_with_optional_params

        def create(**kwargs):
            raise RuntimeError("429 rate limit")

        with self.assertRaises(RuntimeError):
            create_with_optional_params(create, {"model": "m"}, ("text",))

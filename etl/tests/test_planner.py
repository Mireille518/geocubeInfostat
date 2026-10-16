import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from planner import plan_category_batches, plan_pk_range_batches, to_sql_predicate


def matches(value: float, bounds: dict) -> bool:
    if "eq" in bounds and value != bounds["eq"]:
        return False
    if "gte" in bounds and not (value >= bounds["gte"]):
        return False
    if "gt" in bounds and not (value > bounds["gt"]):
        return False
    if "lte" in bounds and not (value <= bounds["lte"]):
        return False
    return True


def covering_values(min_value: float, max_value: float, step: float = 0.5):
    v = min_value
    out = []
    while v <= max_value + 1e-9:
        out.append(round(v, 6))
        v += step
    return out


class TestPkRangeBatches(unittest.TestCase):
    def test_single_value_range(self):
        batches = plan_pk_range_batches("id", 5, 5)
        self.assertEqual(len(batches), 1)
        self.assertTrue(matches(5, batches[0].bounds))

    def test_no_histogram_even_split_is_disjoint_and_covering(self):
        batches = plan_pk_range_batches("id", 0, 100, histogram_bounds=None, target_batches=4)
        self.assertEqual(len(batches), 4)
        for value in covering_values(0, 100, step=1):
            matching = [b for b in batches if matches(value, b.bounds)]
            self.assertEqual(
                len(matching), 1, f"value {value} matched {len(matching)} batches"
            )

    def test_histogram_bounds_used_when_inside_range(self):
        batches = plan_pk_range_batches(
            "id", 0, 100, histogram_bounds=[0, 10, 50, 90, 100, 500]
        )
        # 0 and 100 (== min/max) and 500 (out of range) must be excluded,
        # leaving boundaries [0, 10, 50, 90, 100] -> 4 batches.
        self.assertEqual(len(batches), 4)
        for value in covering_values(0, 100, step=1):
            matching = [b for b in batches if matches(value, b.bounds)]
            self.assertEqual(len(matching), 1)

    def test_rejects_min_greater_than_max(self):
        with self.assertRaises(ValueError):
            plan_pk_range_batches("id", 10, 5)

    def test_first_batch_includes_min_others_exclude_lower_bound(self):
        batches = plan_pk_range_batches("id", 0, 30, histogram_bounds=[10, 20])
        self.assertIn("gte", batches[0].bounds)
        self.assertEqual(batches[0].bounds["gte"], 0)
        for b in batches[1:]:
            self.assertIn("gt", b.bounds)
            self.assertNotIn("gte", b.bounds)


class TestCategoryBatches(unittest.TestCase):
    def test_small_categories_one_batch_each(self):
        counts = {2020: 100, 2021: 200, 2022: 50}
        batches = plan_category_batches("id_par_annee", counts, target_batch_rows=1000)
        self.assertEqual(len(batches), 3)
        categories = {b.bounds["eq"] for b in batches}
        self.assertEqual(categories, set(counts))

    def test_large_category_is_subdivided(self):
        counts = {2020: 100, 2021: 5_000_000}
        batches = plan_category_batches(
            "id_par_annee",
            counts,
            target_batch_rows=1_000_000,
            sub_column="id_val_ug",
            sub_min_max={2021: (0, 10_000_000)},
        )
        batches_2020 = [b for b in batches if b.bounds.get("eq") == 2020]
        batches_2021 = [b for b in batches if b.bounds.get("eq") == 2021]
        self.assertEqual(len(batches_2020), 1)
        self.assertEqual(batches_2020[0].strategy, "time_or_category_range")
        # 5,000,000 rows / 1,000,000 target -> 5 sub-batches
        self.assertEqual(len(batches_2021), 5)
        for b in batches_2021:
            self.assertEqual(b.strategy, "composite_key_range")
            self.assertIn("sub", b.bounds)

    def test_large_category_without_sub_min_max_raises(self):
        counts = {2021: 5_000_000}
        with self.assertRaises(ValueError):
            plan_category_batches(
                "id_par_annee", counts, target_batch_rows=1_000_000, sub_column="id_val_ug"
            )

    def test_batch_indices_are_unique_and_sequential(self):
        counts = {2020: 100, 2021: 5_000_000, 2022: 50}
        batches = plan_category_batches(
            "id_par_annee",
            counts,
            target_batch_rows=1_000_000,
            sub_column="id_val_ug",
            sub_min_max={2021: (0, 3_000_000)},
        )
        indices = [b.batch_index for b in batches]
        self.assertEqual(indices, list(range(len(batches))))


class TestSqlPredicate(unittest.TestCase):
    def test_simple_range(self):
        pred = to_sql_predicate({"column": "id", "gt": 10, "lte": 20})
        self.assertIn("id > %(gt)s", pred)
        self.assertIn("id <= %(lte)s", pred)

    def test_nested_sub_predicate(self):
        pred = to_sql_predicate(
            {
                "column": "id_par_annee",
                "eq": 2021,
                "sub": {"column": "id_val_ug", "gt": 0, "lte": 100},
            }
        )
        self.assertIn("id_par_annee = %(eq)s", pred)
        self.assertIn("id_val_ug > %(gt)s", pred)
        self.assertIn("id_val_ug <= %(lte)s", pred)


if __name__ == "__main__":
    unittest.main()

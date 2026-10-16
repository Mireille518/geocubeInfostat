import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from checkpoint import Registry


class TestRegistryBatchLifecycle(unittest.TestCase):
    def setUp(self):
        self.registry = Registry(":memory:")

    def tearDown(self):
        self.registry.close()

    def test_add_and_list_batches(self):
        run_id = self.registry.create_run("public", "valeurs_vinit_com")
        batch_ids = self.registry.add_batches(
            run_id,
            "public",
            "valeurs_vinit_com",
            [
                (0, "time_or_category_range", {"column": "id_par_annee", "eq": 2020}),
                (1, "time_or_category_range", {"column": "id_par_annee", "eq": 2021}),
            ],
        )
        self.assertEqual(len(batch_ids), 2)
        batches = self.registry.list_batches("public", "valeurs_vinit_com")
        self.assertEqual(len(batches), 2)
        self.assertTrue(all(b.status == "planned" for b in batches))
        self.assertEqual(batches[0].bounds["eq"], 2020)

    def test_status_transitions_and_filtering(self):
        run_id = self.registry.create_run("public", "t")
        [batch_id] = self.registry.add_batches(
            run_id, "public", "t", [(0, "pk_range", {"column": "id", "gte": 0, "lte": 10})]
        )
        self.registry.update_batch_status(batch_id, "extracting", set_started=True)
        self.registry.update_batch_status(
            batch_id, "staged", rows_extracted=1000, rows_loaded=1000
        )
        batch = self.registry.get_batch(batch_id)
        self.assertEqual(batch.status, "staged")
        self.assertEqual(batch.rows_extracted, 1000)
        self.assertIsNotNone(batch.started_at)

        planned = self.registry.list_batches("public", "t", status="planned")
        self.assertEqual(planned, [])
        staged = self.registry.list_batches("public", "t", status="staged")
        self.assertEqual(len(staged), 1)

    def test_rejects_unknown_status(self):
        run_id = self.registry.create_run("public", "t")
        [batch_id] = self.registry.add_batches(
            run_id, "public", "t", [(0, "pk_range", {"column": "id"})]
        )
        with self.assertRaises(ValueError):
            self.registry.update_batch_status(batch_id, "bogus_status")

    def test_record_attempt_increments_and_stores_error(self):
        run_id = self.registry.create_run("public", "t")
        [batch_id] = self.registry.add_batches(
            run_id, "public", "t", [(0, "pk_range", {"column": "id"})]
        )
        attempts = self.registry.record_attempt(batch_id, error="network timeout")
        self.assertEqual(attempts, 1)
        attempts = self.registry.record_attempt(batch_id, error="network timeout again")
        self.assertEqual(attempts, 2)
        batch = self.registry.get_batch(batch_id)
        self.assertEqual(batch.last_error, "network timeout again")

    def test_validations_recorded_and_listed(self):
        run_id = self.registry.create_run("public", "t")
        [batch_id] = self.registry.add_batches(
            run_id, "public", "t", [(0, "pk_range", {"column": "id"})]
        )
        self.registry.record_validation(batch_id, "row_count", 1000, 1000, True)
        self.registry.record_validation(batch_id, "sum_valeur", 42.0, 41.9, False)
        results = self.registry.validations_for_batch(batch_id)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["check_name"], "row_count")
        self.assertEqual(bool(results[1]["passed"]), False)

    def test_batches_persist_across_connections_on_disk(self):
        import tempfile
        import os

        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "nested", "registry.db")
            reg1 = Registry(db_path)
            run_id = reg1.create_run("public", "t")
            reg1.add_batches(run_id, "public", "t", [(0, "pk_range", {"column": "id"})])
            reg1.close()

            reg2 = Registry(db_path)
            batches = reg2.list_batches("public", "t")
            self.assertEqual(len(batches), 1)
            reg2.close()


class TestSourceAndMigrationTableConfig(unittest.TestCase):
    def setUp(self):
        self.registry = Registry(":memory:")

    def tearDown(self):
        self.registry.close()

    def test_upsert_source_table_is_idempotent(self):
        self.registry.upsert_source_table(
            "public", "valeurs_vinit_com", row_estimate=1_653_000_000, category="fact"
        )
        self.registry.upsert_source_table(
            "public", "valeurs_vinit_com", row_estimate=1_653_000_001, category="fact"
        )
        row = self.registry._conn.execute(
            "SELECT COUNT(*) AS n FROM source_tables"
        ).fetchone()
        self.assertEqual(row["n"], 1)

    def test_migration_table_disabled_by_default(self):
        self.registry.upsert_migration_table(
            "public",
            "valeurs_vinit_com",
            target_database="geo",
            target_table="vinit_com",
            split_strategy="composite_key_range",
        )
        row = self.registry._conn.execute(
            "SELECT enabled FROM migration_tables"
        ).fetchone()
        self.assertEqual(row["enabled"], 0)


if __name__ == "__main__":
    unittest.main()

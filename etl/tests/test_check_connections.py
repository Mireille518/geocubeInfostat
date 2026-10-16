import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from check_connections import (
    REQUIRED_PG_VARS,
    ChConfig,
    MissingConfigError,
    PgConfig,
    load_ch_config,
    load_pg_config,
    main,
)

PG_VARS = {
    "GEOCUBE_PG_HOST": "pg.example.org",
    "GEOCUBE_PG_PORT": "5432",
    "GEOCUBE_PG_DB": "geocube",
    "GEOCUBE_PG_USER": "readonly_user",
    "GEOCUBE_PG_PASSWORD": "super-secret-value",
}


class TestLoadPgConfig(unittest.TestCase):
    def test_success_reads_all_fields(self):
        with mock.patch.dict("os.environ", PG_VARS, clear=True):
            config = load_pg_config()
        self.assertEqual(config, PgConfig("pg.example.org", 5432, "geocube", "readonly_user", "super-secret-value"))

    def test_missing_single_var_raises_with_name_only(self):
        env = dict(PG_VARS)
        del env["GEOCUBE_PG_HOST"]
        with mock.patch.dict("os.environ", env, clear=True):
            with self.assertRaises(MissingConfigError) as ctx:
                load_pg_config()
        message = str(ctx.exception)
        self.assertIn("GEOCUBE_PG_HOST", message)
        self.assertNotIn("super-secret-value", message)

    def test_missing_password_message_never_contains_other_secrets(self):
        env = dict(PG_VARS)
        del env["GEOCUBE_PG_PASSWORD"]
        with mock.patch.dict("os.environ", env, clear=True):
            with self.assertRaises(MissingConfigError) as ctx:
                load_pg_config()
        message = str(ctx.exception)
        self.assertIn("GEOCUBE_PG_PASSWORD", message)
        self.assertNotIn("readonly_user", message)

    def test_missing_multiple_vars_lists_all_names(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(MissingConfigError) as ctx:
                load_pg_config()
        message = str(ctx.exception)
        for name in REQUIRED_PG_VARS:
            self.assertIn(name, message)

    def test_default_port_applied_when_absent(self):
        env = dict(PG_VARS)
        del env["GEOCUBE_PG_PORT"]
        with mock.patch.dict("os.environ", env, clear=True):
            config = load_pg_config()
        self.assertEqual(config.port, 5432)


class TestLoadChConfig(unittest.TestCase):
    def test_defaults_when_nothing_set(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            config = load_ch_config()
        self.assertEqual(
            config, ChConfig("localhost", 8123, "default", "", "geo")
        )

    def test_overrides_from_environment(self):
        env = {
            "GEOCUBE_CH_HOST": "ch.example.org",
            "GEOCUBE_CH_PORT": "9440",
            "GEOCUBE_CH_USER": "etl_user",
            "GEOCUBE_CH_PASSWORD": "another-secret",
            "GEOCUBE_CH_DB": "staging",
        }
        with mock.patch.dict("os.environ", env, clear=True):
            config = load_ch_config()
        self.assertEqual(
            config,
            ChConfig("ch.example.org", 9440, "etl_user", "another-secret", "staging"),
        )


class TestMain(unittest.TestCase):
    """`main()` appelle `load_dotenv()`, qui lirait le vrai `.env` du dépôt
    (avec de vraies valeurs) si on ne le neutralisait pas ici : ces tests
    patchent systématiquement `check_connections.load_dotenv` pour rester
    isolés de l'environnement réel, en plus de patcher les connexions.
    """

    def test_returns_0_when_both_checks_pass(self):
        with mock.patch.dict("os.environ", PG_VARS, clear=True), mock.patch(
            "check_connections.load_dotenv"
        ), mock.patch(
            "check_connections.check_postgres", return_value=(True, "PostgreSQL : connexion en lecture seule OK (base geocube)")
        ), mock.patch(
            "check_connections.check_clickhouse", return_value=(True, "ClickHouse : connexion OK (base geo)")
        ):
            self.assertEqual(main(), 0)

    def test_returns_1_when_postgres_check_fails(self):
        with mock.patch.dict("os.environ", PG_VARS, clear=True), mock.patch(
            "check_connections.load_dotenv"
        ), mock.patch(
            "check_connections.check_postgres", return_value=(False, "PostgreSQL : échec de connexion (OperationalError)")
        ), mock.patch(
            "check_connections.check_clickhouse", return_value=(True, "ClickHouse : connexion OK (base geo)")
        ):
            self.assertEqual(main(), 1)

    def test_returns_1_when_pg_config_missing_without_calling_check_postgres(self):
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch(
            "check_connections.load_dotenv"
        ), mock.patch(
            "check_connections.check_postgres"
        ) as mocked_check, mock.patch(
            "check_connections.check_clickhouse", return_value=(True, "ClickHouse : connexion OK (base geo)")
        ):
            self.assertEqual(main(), 1)
            mocked_check.assert_not_called()

    def test_returns_1_when_clickhouse_check_fails(self):
        with mock.patch.dict("os.environ", PG_VARS, clear=True), mock.patch(
            "check_connections.load_dotenv"
        ), mock.patch(
            "check_connections.check_postgres", return_value=(True, "PostgreSQL : connexion en lecture seule OK (base geocube)")
        ), mock.patch(
            "check_connections.check_clickhouse", return_value=(False, "ClickHouse : échec de connexion (DatabaseError)")
        ):
            self.assertEqual(main(), 1)


class TestNoSecretsInOutput(unittest.TestCase):
    """Simule des échecs de connexion dont le message d'exception contiendrait
    le mot de passe (comme le ferait un vrai driver qui log sa DSN) et vérifie
    que check_postgres/check_clickhouse ne le répercutent jamais : aucune
    connexion réseau réelle n'est faite ici, `connect`/`get_client` sont
    simulés.
    """

    def test_check_postgres_failure_message_never_contains_password(self):
        from check_connections import check_postgres

        config = PgConfig("pg.example.org", 5432, "geocube", "readonly_user", "super-secret-value")
        leaking_exc = RuntimeError(
            f"could not connect to host={config.host} password=super-secret-value"
        )
        with mock.patch("psycopg.connect", side_effect=leaking_exc):
            ok, message = check_postgres(config)
        self.assertFalse(ok)
        self.assertNotIn("super-secret-value", message)
        self.assertNotIn(config.host, message)

    def test_check_clickhouse_failure_message_never_contains_password(self):
        from check_connections import check_clickhouse

        config = ChConfig("ch.example.org", 8123, "default", "another-secret", "geo")
        leaking_exc = RuntimeError(
            f"could not connect to host={config.host} password=another-secret"
        )
        with mock.patch("clickhouse_connect.get_client", side_effect=leaking_exc):
            ok, message = check_clickhouse(config)
        self.assertFalse(ok)
        self.assertNotIn("another-secret", message)
        self.assertNotIn(config.host, message)


if __name__ == "__main__":
    unittest.main()

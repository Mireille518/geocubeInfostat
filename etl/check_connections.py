"""Contrôle de connexion en lecture seule, PostgreSQL et ClickHouse.

Usage (depuis la racine du dépôt) :
    .venv/bin/python3 etl/check_connections.py

Ne crée aucune table, ne modifie aucune donnée, n'extrait aucune ligne
métier. Chaque base reçoit uniquement `SELECT 1`. Aucun mot de passe,
secret ou chaîne de connexion complète n'est jamais affiché — seuls les
noms des variables d'environnement manquantes et le nom de la base ciblée
apparaissent dans les messages.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

from dotenv import load_dotenv

REQUIRED_PG_VARS = (
    "GEOCUBE_PG_HOST",
    "GEOCUBE_PG_DB",
    "GEOCUBE_PG_USER",
    "GEOCUBE_PG_PASSWORD",
)


class MissingConfigError(RuntimeError):
    """Variable(s) d'environnement requise(s) absente(s).

    Le message ne contient jamais que le NOM des variables manquantes,
    jamais une valeur.
    """


@dataclass
class PgConfig:
    host: str
    port: int
    dbname: str
    user: str
    password: str


@dataclass
class ChConfig:
    host: str
    port: int
    username: str
    password: str
    database: str


def load_pg_config() -> PgConfig:
    missing = [name for name in REQUIRED_PG_VARS if not os.getenv(name)]
    if missing:
        raise MissingConfigError(
            "variables PostgreSQL manquantes dans .env : " + ", ".join(missing)
        )
    return PgConfig(
        host=os.environ["GEOCUBE_PG_HOST"],
        port=int(os.getenv("GEOCUBE_PG_PORT", "5432")),
        dbname=os.environ["GEOCUBE_PG_DB"],
        user=os.environ["GEOCUBE_PG_USER"],
        password=os.environ["GEOCUBE_PG_PASSWORD"],
    )


def load_ch_config() -> ChConfig:
    # Tous les paramètres ClickHouse ont une valeur par défaut raisonnable
    # pour une instance locale ; rien n'est obligatoire dans .env.
    return ChConfig(
        host=os.getenv("GEOCUBE_CH_HOST", "localhost"),
        port=int(os.getenv("GEOCUBE_CH_PORT", "8123")),
        username=os.getenv("GEOCUBE_CH_USER", "default"),
        password=os.getenv("GEOCUBE_CH_PASSWORD", ""),
        database=os.getenv("GEOCUBE_CH_DB", "geo"),
    )


def check_postgres(config: PgConfig) -> tuple[bool, str]:
    import psycopg

    try:
        with psycopg.connect(
            host=config.host,
            port=config.port,
            dbname=config.dbname,
            user=config.user,
            password=config.password,
            connect_timeout=10,
            options="-c default_transaction_read_only=on",
        ) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                (result,) = cur.fetchone()
        if result != 1:
            return False, f"PostgreSQL : réponse inattendue à SELECT 1 ({result!r})"
        return True, f"PostgreSQL : connexion en lecture seule OK (base {config.dbname})"
    except Exception as exc:
        return False, f"PostgreSQL : échec de connexion ({type(exc).__name__})"


def check_clickhouse(config: ChConfig) -> tuple[bool, str]:
    import clickhouse_connect

    client = None
    try:
        client = clickhouse_connect.get_client(
            host=config.host,
            port=config.port,
            username=config.username,
            password=config.password,
            database=config.database,
            connect_timeout=10,
        )
        result = client.query("SELECT 1").result_rows[0][0]
        if result != 1:
            return False, f"ClickHouse : réponse inattendue à SELECT 1 ({result!r})"
        return True, f"ClickHouse : connexion OK (base {config.database})"
    except Exception as exc:
        return False, f"ClickHouse : échec de connexion ({type(exc).__name__})"
    finally:
        if client is not None:
            client.close()


def main() -> int:
    load_dotenv()
    all_ok = True

    try:
        pg_config = load_pg_config()
    except MissingConfigError as exc:
        print(f"PostgreSQL : configuration incomplète ({exc})")
        all_ok = False
    else:
        pg_ok, pg_message = check_postgres(pg_config)
        print(pg_message)
        all_ok = all_ok and pg_ok

    ch_config = load_ch_config()
    ch_ok, ch_message = check_clickhouse(ch_config)
    print(ch_message)
    all_ok = all_ok and ch_ok

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())

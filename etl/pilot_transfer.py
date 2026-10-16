import os
import sys

import clickhouse_connect
import psycopg
from dotenv import load_dotenv

load_dotenv()

BATCH_SIZE = 10_000
TARGET_TABLE = "geo.vinit_iris"

COLUMNS = [
    "id_variables",
    "id_par_annee",
    "id_val_type_ug",
    "id_val_ug",
    "valeur",
    "id_type_annee",
]


def main():
    print("1. Connexion à PostgreSQL...")

    with psycopg.connect(
        host=os.environ["GEOCUBE_PG_HOST"],
        port=int(os.getenv("GEOCUBE_PG_PORT", "5432")),
        dbname=os.environ["GEOCUBE_PG_DB"],
        user=os.environ["GEOCUBE_PG_USER"],
        password=os.environ["GEOCUBE_PG_PASSWORD"],
        connect_timeout=10,
        options="-c default_transaction_read_only=on",
    ) as pg_conn:

        with pg_conn.cursor() as pg_cur:
            pg_cur.execute("""
                SELECT
                    id_variables,
                    id_par_annee,
                    id_val_type_ug,
                    id_val_ug,
                    valeur,
                    id_type_annee
                FROM public.valeurs_vinit_iris
                ORDER BY
                    id_variables,
                    id_par_annee,
                    id_val_ug
                LIMIT %s
            """, (BATCH_SIZE,))

            rows = pg_cur.fetchall()

    print(f"   {len(rows)} lignes extraites.")

    if not rows:
        print("Aucune ligne à transférer.")
        return

    print("2. Connexion à ClickHouse...")

    client = clickhouse_connect.get_client(
        host=os.getenv("GEOCUBE_CH_HOST", "localhost"),
        port=int(os.getenv("GEOCUBE_CH_PORT", "8123")),
        username=os.getenv("GEOCUBE_CH_USER", "default"),
        password=os.getenv("GEOCUBE_CH_PASSWORD", ""),
        database=os.getenv("GEOCUBE_CH_DB", "geo"),
        connect_timeout=10,
    )

    try:
        existing = client.query(
            f"SELECT count() FROM {TARGET_TABLE}"
        ).result_rows[0][0]

        if existing != 0:
            print(
                f"Arrêt : la table contient déjà {existing} lignes. "
                "Aucune insertion effectuée."
            )
            sys.exit(1)

        print("3. Insertion dans ClickHouse...")

        client.insert(
            TARGET_TABLE,
            rows,
            column_names=COLUMNS,
        )

        print("4. Vérification du transfert...")

        count_after = client.query(
            f"SELECT count() FROM {TARGET_TABLE}"
        ).result_rows[0][0]

        print(f"   Lignes extraites : {len(rows)}")
        print(f"   Lignes dans ClickHouse : {count_after}")

        if count_after != len(rows):
            print("ATTENTION : le nombre de lignes ne correspond pas.")
            sys.exit(1)

        print("Transfert pilote terminé avec succès.")

    finally:
        client.close()


if __name__ == "__main__":
    main()

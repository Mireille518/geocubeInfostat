"""Découpage d'une table source en lots disjoints et reproductibles.

Règles strictes (voir docs/architecture.md §3.2) :
- jamais de LIMIT/OFFSET pour couvrir une table complète ;
- jamais de ctid comme borne (non stable entre reprises) ;
- les bornes sont des valeurs exactes de colonnes, figées une fois planifiées ;
- l'union des lots doit couvrir exactement l'intervalle des données, sans trou
  ni chevauchement.

Ce module est pur (aucune I/O). Les valeurs d'entrée (min/max réels, bornes
d'histogramme pg_stats, décomptes par catégorie) sont fournies par
l'appelant (catalog.py), qui seul interroge PostgreSQL.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BatchPlan:
    """Un lot planifié, pas encore persisté dans le registre."""

    batch_index: int
    strategy: str
    bounds: dict[str, Any]
    estimated_rows: int | None = None


def _dedup_sorted(values: list[float]) -> list[float]:
    out: list[float] = []
    for v in sorted(values):
        if not out or v != out[-1]:
            out.append(v)
    return out


def plan_pk_range_batches(
    column: str,
    min_value: float,
    max_value: float,
    histogram_bounds: list[float] | None = None,
    *,
    target_batches: int | None = None,
) -> list[BatchPlan]:
    """Découpe l'intervalle [min_value, max_value] en lots disjoints sur `column`.

    Convention : le lot i couvre `(column > lo_i) AND (column <= hi_i)`,
    sauf le premier lot qui couvre `column >= min_value` (borne inférieure
    incluse pour ne pas perdre la valeur minimale).

    `histogram_bounds` (ex. `pg_stats.histogram_bounds`) donne des bornes
    internes approximativement équi-réparties en nombre de lignes ; si absent
    ou insuffisant, un découpage par largeur égale est utilisé à la place
    (toujours disjoint et couvrant, mais pas nécessairement équilibré en
    nombre de lignes).

    Si l'intervalle est vide (min == max), un seul lot est renvoyé.
    """
    if min_value > max_value:
        raise ValueError("min_value doit être <= max_value")

    if min_value == max_value:
        return [
            BatchPlan(
                batch_index=0,
                strategy="pk_range",
                bounds={"column": column, "gte": min_value, "lte": max_value},
            )
        ]

    inner_bounds = [
        b for b in (histogram_bounds or []) if min_value < b < max_value
    ]
    inner_bounds = _dedup_sorted(inner_bounds)

    if not inner_bounds:
        n = target_batches or 1
        if n <= 1:
            inner_bounds = []
        else:
            width = (max_value - min_value) / n
            inner_bounds = [min_value + width * i for i in range(1, n)]

    boundaries = [min_value, *inner_bounds, max_value]

    batches: list[BatchPlan] = []
    for i in range(len(boundaries) - 1):
        lo = boundaries[i]
        hi = boundaries[i + 1]
        bounds: dict[str, Any] = {"column": column, "lte": hi}
        if i == 0:
            bounds["gte"] = lo
        else:
            bounds["gt"] = lo
        batches.append(BatchPlan(batch_index=i, strategy="pk_range", bounds=bounds))
    return batches


def plan_category_batches(
    column: str,
    category_counts: dict[Any, int],
    target_batch_rows: int,
    *,
    sub_column: str | None = None,
    sub_histogram_bounds: dict[Any, list[float]] | None = None,
    sub_min_max: dict[Any, tuple[float, float]] | None = None,
) -> list[BatchPlan]:
    """Un lot par valeur de catégorie, sauf les catégories trop volumineuses
    qui sont subdivisées par plage sur `sub_column` (ex. id_val_ug pour
    valeurs_vinit_com, découpé par id_par_annee).

    `category_counts` doit couvrir l'intégralité des valeurs présentes dans
    la source pour cette colonne, sinon la couverture ne sera pas complète.
    """
    sub_histogram_bounds = sub_histogram_bounds or {}
    sub_min_max = sub_min_max or {}

    batches: list[BatchPlan] = []
    batch_index = 0
    for category in sorted(category_counts, key=lambda c: (str(type(c)), c)):
        count = category_counts[category]
        if count <= target_batch_rows or sub_column is None:
            batches.append(
                BatchPlan(
                    batch_index=batch_index,
                    strategy="time_or_category_range",
                    bounds={"column": column, "eq": category},
                    estimated_rows=count,
                )
            )
            batch_index += 1
            continue

        if category not in sub_min_max:
            raise ValueError(
                f"catégorie volumineuse {category!r} sans min/max fourni pour {sub_column}"
            )
        lo, hi = sub_min_max[category]
        target_sub_batches = max(1, -(-count // target_batch_rows))  # ceil div
        sub_batches = plan_pk_range_batches(
            sub_column,
            lo,
            hi,
            sub_histogram_bounds.get(category),
            target_batches=target_sub_batches,
        )
        for sub in sub_batches:
            combined_bounds = {"column": column, "eq": category, "sub": sub.bounds}
            batches.append(
                BatchPlan(
                    batch_index=batch_index,
                    strategy="composite_key_range",
                    bounds=combined_bounds,
                )
            )
            batch_index += 1
    return batches


def to_sql_predicate(bounds: dict[str, Any]) -> str:
    """Traduit les bornes d'un lot en prédicat SQL pour l'extraction.

    Fonction utilitaire pour `extractor.py`. N'exécute rien elle-même.

    Note : les noms de paramètres (%(gt)s, %(lte)s, ...) ne sont pas
    préfixés par niveau d'imbrication ; `extractor.py` devra renommer les
    clés si un prédicat imbriqué venait à réutiliser le même nom d'opérateur
    que son parent (non applicable actuellement : seule la combinaison
    catégorie `eq` + plage `gt/lte` est produite par planner.py).
    """
    column = bounds["column"]
    parts = []
    if "eq" in bounds:
        parts.append(f"{column} = %(eq)s")
    if "gte" in bounds:
        parts.append(f"{column} >= %(gte)s")
    if "gt" in bounds:
        parts.append(f"{column} > %(gt)s")
    if "lte" in bounds:
        parts.append(f"{column} <= %(lte)s")
    predicate = " AND ".join(parts) if parts else "TRUE"
    if "sub" in bounds:
        predicate += " AND " + to_sql_predicate(bounds["sub"])
    return predicate

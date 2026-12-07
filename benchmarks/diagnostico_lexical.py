"""Read-only lexical experiments against the isolated, API-seeded benchmark."""
import argparse
from math import ceil
import os
from urllib.parse import urlsplit

from sqlalchemy import create_engine, text

from ano_ficticio import fixture, TOP_K

TOKENS = text("""
    SELECT CAST(plainto_tsquery('simple', :query) AS text),
           CAST(plainto_tsquery('portuguese', :query) AS text),
           tsvector_to_array(to_tsvector('portuguese', :query))
""".replace("::text", " ::text"))

EXACT = text("""
    WITH scored AS (
        SELECT sources[1] AS source, status, recorded_at, id,
               ts_rank_cd(to_tsvector(CAST(:config AS regconfig), content),
                          plainto_tsquery(CAST(:config AS regconfig), :query)) AS score
        FROM memories
        WHERE tenant=:tenant AND namespace=:namespace AND (:history OR status='active')
    )
    SELECT source, status FROM scored WHERE score>0
    ORDER BY score DESC, recorded_at DESC, id
""")

RELAXED = text("""
    WITH docs AS (
        SELECT sources[1] AS source, status, recorded_at, id,
               tsvector_to_array(to_tsvector('portuguese', content)) AS terms
        FROM memories
        WHERE tenant=:tenant AND namespace=:namespace AND (:history OR status='active')
    ), scored AS (
        SELECT source, status, recorded_at, id,
               (SELECT count(*) FROM unnest(CAST(:terms AS text[])) AS term
                WHERE term=ANY(docs.terms)) AS score
        FROM docs
    )
    SELECT source, status FROM scored WHERE score>=:minimum
    ORDER BY score DESC, recorded_at DESC, id
""")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("namespace")
    parser.add_argument("--tenant", default="review-a")
    args = parser.parse_args()
    url = os.environ["DATABASE_URL"]
    if urlsplit(url).hostname not in {"localhost", "127.0.0.1", "::1"}:
        parser.error("Use an isolated local fixture database.")
    cases = fixture("perguntas.json") + fixture("perguntas-expansao.json")
    modes = ("simple-and", "pt-and", "pt-or", "pt-guard")
    totals = {mode: [0, 0, 0, 0, 0, 0] for mode in modes}
    with create_engine(url).connect() as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        count = db.scalar(
            text("SELECT count(*) FROM memories WHERE tenant=:tenant AND namespace=:namespace"),
            vars(args),
        )
        assert count == 311, count
        for case in cases:
            params = dict(vars(args), query=case["query"], history=case["history"])
            simple, pt, terms = db.execute(TOKENS, params).one()
            print(f'{case["id"]} simple={simple} pt={pt}')
            expected = set(case["sources"])
            for mode in modes:
                if mode.endswith("-and"):
                    config = "simple" if mode == "simple-and" else "portuguese"
                    rows = db.execute(EXACT, dict(params, config=config)).all()
                else:
                    minimum = 1 if mode == "pt-or" or len(terms) == 1 else max(2, ceil(len(terms) * 0.4))
                    rows = db.execute(RELAXED, dict(params, terms=terms, minimum=minimum)).all()
                top = rows[:TOP_K]
                found = {row.source for row in top}
                ranks = {row.source: i for i, row in enumerate(rows, 1) if row.source in expected}
                stale = sum(row.status == "superseded" for row in top)
                count = totals[mode]
                count[0] += bool(expected) and expected <= found
                count[1] += not expected and not top
                count[2] += len(found & expected)
                count[3] += len(top)
                count[4] += stale
                count[5] += bool(expected) and bool(expected & found)
                print(f"  {mode}: candidatos={len(rows)} top={[row.source for row in top]}"
                      f" posições={ranks} substituídos={stale}")
    for mode, (complete, negatives, exact, returned, stale, any_hit) in totals.items():
        print(f"{mode}: completo={complete}/14 algum={any_hit}/14 vazios={negatives}/3 "
              f"fontes-do-gabarito={exact}/{returned} substituídos-no-top={stale}")


if __name__ == "__main__":
    main()

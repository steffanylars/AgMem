"""Semantic recall returns the right seeded incident, and respects country."""

from __future__ import annotations

from app.memory.retrieval import recall


def test_recall_finds_landslide_incident():
    hits = recall("derrumbe en la ruta hacia Quetzaltenango, ¿hay desvío?", country="GT", k=5)
    assert hits, "expected recall hits"
    joined = " ".join(h.fact.lower() for h in hits)
    # the CA-1 / Chimaltenango landslide fact should surface
    assert "chimaltenango" in joined or "derrumbe" in joined


def test_recall_is_country_scoped():
    hits = recall("corte de ruta por piquete", country="AR", k=5)
    assert hits
    assert all(h.country == "AR" for h in hits)


def test_scores_are_ordered():
    hits = recall("aduana demora inspección", country="GT", k=5)
    scores = [h.score for h in hits]
    assert scores == sorted(scores, reverse=True)

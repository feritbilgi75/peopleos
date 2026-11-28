"""Module 2 CV screening: pure, explainable scoring (MODULE2_PLAN.md section 3.1)."""

from __future__ import annotations

import dataclasses
import inspect

from app.modules.talent.recruiting import screening
from app.modules.talent.recruiting.screening import KeywordTerm, SkillTerm, screen

PY = SkillTerm("python", "Python", ("django", "fastapi"), weight=3, required=True)
SQL = SkillTerm("sql", "SQL", ("postgres",), weight=1)
CV = "I build services in Python with Postgres. Led a team of five engineers."


def test_score_is_weighted_share_of_matched_terms() -> None:
    # Python (3) and SQL via the "postgres" synonym (1) match; the keyword (4) does not.
    r = screen(CV, [PY, SQL], [KeywordTerm("kubernetes", 4)])
    assert r.matched_weight == 4
    assert r.total_weight == 8
    assert r.score == 50.0


def test_score_rounds_half_up_to_one_decimal() -> None:
    # 1 of 3 equal terms is 33.3; 2 of 3 is 66.7.
    terms = [KeywordTerm(t, 1) for t in ("alpha", "beta", "gamma")]
    assert screen("alpha", [], terms).score == 33.3
    assert screen("alpha beta", [], terms).score == 66.7


def test_synonym_counts_as_match() -> None:
    r = screen("Wrote FastAPI endpoints.", [PY], [])
    assert r.score == 100.0
    assert r.terms[0].matched_on == "fastapi"


def test_whole_word_match_only() -> None:
    # "Pythonic" and "sqlite" must not match "Python" and "SQL".
    r = screen("Pythonic style, sqlite files.", [PY, SQL], [])
    assert r.score == 0.0
    assert not any(t.matched for t in r.terms)


def test_match_works_for_terms_with_symbols() -> None:
    r = screen(
        "Five years of C++ and node.js.", [], [KeywordTerm("C++", 2), KeywordTerm("node.js", 2)]
    )
    assert r.score == 100.0


def test_missing_required_skill_is_flagged_not_rejected() -> None:
    r = screen("Only SQL here.", [PY, SQL], [])
    assert r.missing_required == ("Python",)
    # The score is still a plain share of weight. Nothing is rejected or zeroed.
    assert r.score == 25.0


def test_explanation_lists_every_term_with_snippet() -> None:
    r = screen(CV, [PY, SQL], [KeywordTerm("kubernetes", 4)])
    assert [t.label for t in r.terms] == ["Python", "SQL", "kubernetes"]
    matched = [t for t in r.terms if t.matched]
    assert all(t.snippets and t.weight > 0 for t in matched)
    assert "Python" in matched[0].snippets[0]
    unmatched = r.terms[2]
    assert not unmatched.matched
    assert unmatched.snippets == ()


def test_snippets_are_short_and_at_most_two() -> None:
    text = ("x " * 80) + "python " + ("y " * 80) + "python " + ("z " * 80) + "python"
    r = screen(text, [SkillTerm("python", "Python", (), 1)], [])
    snippets = r.terms[0].snippets
    assert len(snippets) == 2
    assert all(len(s) <= 40 * 2 + len("python") + 2 for s in snippets)


def test_empty_cv_scores_zero() -> None:
    for blank in ("", "   \n"):
        r = screen(blank, [PY, SQL], [])
        assert r.score == 0.0
        assert r.note == "No text to screen."
        assert not any(t.matched for t in r.terms)
        assert all(t.snippets == () for t in r.terms)


def test_no_terms_is_not_a_division_by_zero() -> None:
    r = screen(CV, [], [])
    assert r.score == 0.0
    assert r.note is not None


def test_screening_signature_has_no_identity_fields() -> None:
    """Only CV text and the requisition terms can reach the score."""
    assert list(inspect.signature(screen).parameters) == ["cv_text", "skills", "keywords"]
    # ``SkillTerm.name`` is the skill's name, not a person's, so plain "name" is allowed.
    banned = {
        "display_name",
        "first_name",
        "last_name",
        "candidate",
        "candidate_id",
        "employee_id",
        "email",
        "phone",
        "source",
        "age",
        "birth_date",
        "gender",
        "nationality",
        "home_city",
    }
    for cls in (SkillTerm, KeywordTerm, screening.TermResult, screening.ScreeningResult):
        fields = {f.name for f in dataclasses.fields(cls)}
        assert not (fields & banned), f"{cls.__name__} has a personal field: {fields & banned}"


def test_score_is_deterministic() -> None:
    first = screen(CV, [PY, SQL], [KeywordTerm("team", 2)])
    for _ in range(5):
        assert screen(CV, [PY, SQL], [KeywordTerm("team", 2)]) == first
    assert first.rules_version == screening.RULES_VERSION

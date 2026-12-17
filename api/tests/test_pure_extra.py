from app.services import pure as p


def test_plan_sections_respects_actual_count():
    s = p.plan_sections(10, "en", 3)
    assert len(s) == 3 and abs(sum(x["minutes"] for x in s) - 10) < 0.1

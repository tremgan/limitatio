"""The list structure a Limitatio is written in, recovered deterministically."""

from limitatio_compile.structure import Clause, Group, clauses, connective_of, parse


def test_a_colon_opens_a_list_and_the_enumerators_are_its_items():
    tree = parse([
        "aHUS-Diagnose bestätigt durch:",
        "I. ADAMTS13-Aktivitätslevel > 5 %",
        "II. Negativ für Shiga-Toxin bildende E. coli",
    ])
    assert len(tree) == 1
    assert isinstance(tree[0], Group)
    assert [c.text for c in tree[0].children] == [
        "ADAMTS13-Aktivitätslevel > 5 %",
        "Negativ für Shiga-Toxin bildende E. coli",
    ]


def test_the_introduction_decides_whether_items_are_alternatives():
    """The scope lives in the heading. A model shown only "Neurologische
    Komplikation" cannot know it is one of four alternatives, which is why
    asking it to group them could never have worked."""
    assert connective_of("Einer oder mehrere der folgenden Organschäden:") == "any"
    assert connective_of("Folgende Kriterien müssen kumulativ erfüllt sein:") == "all"
    assert connective_of("Folgende Befunde charakterisieren das aHUS:") == "all"


def test_cumulative_is_the_default():
    """Reading alternatives as cumulative over-constrains and refuses; reading
    cumulative as alternatives under-constrains and approves. Only the second
    is dangerous."""
    assert connective_of("Es gelten folgende Vergütungskriterien:") == "all"


def test_a_standalone_connective_is_an_operator_not_a_condition():
    """207 segments in one publication are nothing but "UND". Handing them to
    an extractor produced conditions whose entire evidence was the word "and"."""
    tree = parse(["Klassische Trias:", "I. Thrombozytopenie", "UND", "Weitere:", "I. Hämolyse"])
    assert all(not isinstance(n, Clause) or n.text.lower() != "und" for n in tree)
    assert "UND" not in clauses(tree)


def test_oder_between_groups_makes_the_group_a_disjunction():
    tree = parse(["Kriterien:", "- A", "oder", "- B"])
    assert tree[0].connective == "any"


def test_a_heading_is_scope_and_a_clause_at_once():
    """It governs the list below it and can state a condition itself.

    "Zur Behandlung von postmenopausalen Frauen mit metastasiertem Brustkrebs:"
    names the disease the whole list is about. Treating an introduction as mere
    scaffolding lost six annotated conditions, four of them diagnoses -- the
    same mistake as routing away a duty sentence that also states a threshold.

    The cost is that a heading like "aHUS-Diagnose bestätigt durch:" is offered
    for extraction again, and once produced a lab_value with analyte aHUS. That
    is what the span guards are for; losing a real diagnosis is not recoverable
    at all.
    """
    tree = parse(["Zur Behandlung bei metastasiertem Brustkrebs:", "- in Kombination mit Fulvestrant"])
    assert clauses(tree) == [
        "Zur Behandlung bei metastasiertem Brustkrebs:",
        "in Kombination mit Fulvestrant",
    ]
    assert tree[0].intro.endswith(":"), "it is still the group's scope"


def test_prose_closes_an_open_list():
    tree = parse(["Kriterien:", "- A", "Die Behandlung bedarf einer Bewilligung.", "- B"])
    assert len(tree) == 3
    assert isinstance(tree[1], Clause)


def test_an_empty_group_is_dropped():
    assert parse(["Folgende Kriterien:"]) == []

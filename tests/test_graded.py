"""`severity` has a closed value space, and the guard that enforces it.

The kind is where the model puts whatever the schema has no room for, so the
cases that matter are the ones that look like a severity and are not one.
"""

from limitatio_compile.compiler.guards import graded
from limitatio_core.schema import Diagnosis, Severity


def levels(conds):
    return [c.level for c in conds if c.kind == "severity"]


def test_a_published_grade_survives():
    conds = [Severity(span="NYHA III und IV", level="NYHA III-IV"),
             Severity(span="Stadien III-IV", level="Stadium III-IV"),
             Severity(span="mittelschwerer bis schwerer", level="mittelschwer bis schwer")]
    assert levels(graded(conds)) == ["NYHA III-IV", "Stadium III-IV", "mittelschwer bis schwer"]


def test_a_disease_wearing_the_severity_kind_is_dropped():
    """What taking `diagnosis` out of the clause pass actually produced: the
    disease displaced into the only free-text kind left."""
    conds = [Severity(span="multiplem Myelom", level="multiplem Myelom"),
             Severity(span="HR-positiv", level="HR-positiv"),
             Severity(span="metastasiert", level="metastasiert"),
             Severity(span="rezidiviert oder refraktär", level="rezidiviert oder refraktär")]
    assert graded(conds) == []


def test_every_other_kind_is_untouched():
    conds = [Diagnosis(span="Epilepsie", any_of=["Epilepsie"])]
    assert graded(conds) == conds

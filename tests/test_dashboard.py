"""The chart definitions follow Superset's rules. Pure: needs no Superset."""

import json

from solarskies import dashboard


def _sql_expressions(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "sqlExpression" and isinstance(v, str):
                yield v
            else:
                yield from _sql_expressions(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _sql_expressions(v)


def test_no_subqueries_in_custom_sql():
    """Superset refuses a chart whose custom SQL holds a sub-query ("cannot contain sub-queries")."""
    for chart in dashboard.CHARTS:
        for sql in _sql_expressions(chart["params"]):
            assert "select" not in sql.lower(), (chart["name"], sql)


def test_charts_use_known_datasets():
    names = [c["name"] for c in dashboard.CHARTS]
    assert len(names) == len(set(names))
    assert all(c["dataset"] in dashboard.DATASETS for c in dashboard.CHARTS)
    json.dumps([c["params"] for c in dashboard.CHARTS])          # params must be JSON for the API

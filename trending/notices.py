"""What the QC disposition page says about trend alerts: a notice, never a blocker. Whether an
out-of-trend result holds a lot's release is the laboratory's decision, taken by the person who
signs the disposition knowing it."""

from .series import lot_alerts


def disposition_notices(lot):
    notices = []
    for point, chart, evaluation in lot_alerts(lot):
        state = (
            f"under evaluation in {evaluation.identifier}, not concluded"
            if evaluation
            else "not evaluated"
        )
        notices.append(
            f"{point.test.label} {chart.test_code} ({point.text} {chart.unit}) raised an "
            f"out-of-trend alert on {chart.identifier}, {state}. This does not block the "
            "disposition."
        )
    return notices


def study_trends(study):
    """(section, alerts) for a stability study's page: the trend charts that follow its protocol
    code and container closure, and the open alerts of its own results as (point, chart)."""
    from django.urls import reverse

    from laboratory.ui import cell, section, status

    from .models import Chart
    from .series import all_series

    charts = Chart.objects.filter(
        kind=Chart.Kind.STABILITY,
        protocol_code=study.protocol.code,
        container_closure=study.container_closure,
    ).select_related("material")
    rows, alerts = [], []
    for series in all_series(charts):
        chart = series.chart
        mine = [point for point in series.open_alerts if point.study.pk == study.pk]
        alerts += [(point, chart) for point in mine]
        if mine:
            state = status(f"{len(mine)} open alert{'' if len(mine) == 1 else 's'}", "danger")
        elif series.current is None:
            state = status("No approved rules", "neutral")
        else:
            state = status("No open alert", "success")
        rows.append(
            [
                cell(
                    chart.identifier,
                    reverse("trending:chart_detail", args=[chart.pk]),
                    sub=chart.name,
                ),
                chart.condition,
                chart.test_code,
                state,
            ]
        )
    return (
        section(
            "Trend charts",
            [
                ("Chart", False),
                ("Storage condition", False),
                ("Test", False),
                ("This study", False),
            ],
            rows,
            "No trend chart follows the studies of this protocol in this container closure yet.",
            note="Charts of the results of every study of this protocol in this container "
            "closure; the state counts this study's open alerts.",
        ),
        alerts,
    )


def alerts_text(alerts):
    """The open alerts of a study or a pull in words, for its notice."""
    return (
        "; ".join(
            f"{point.test.label} {chart.test_code} at {point.pull.timepoint.label} "
            f"({point.text} {chart.unit}) on {chart.identifier}"
            for point, chart in alerts
        )
        + ". Quality evaluates them; a stability result changes no lot's record."
    )

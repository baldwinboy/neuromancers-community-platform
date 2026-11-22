# Performance baseline (OPT-1)

Measurement-only. No production code is optimized in this story. Captured after
OPT-2..4 and BLD-5..7 on `staging`.

## Query counts

Use `django.test.utils.CaptureQueriesContext` or `pytest-django`'s
`django_assert_num_queries` against the test database with a representative
fixture set:

```bash
uv run pytest neuromancers_network/core/tests/test_query_budget.py -q
```

| Path | Queries (before OPT-7) | Notes |
|------|----------------------:|-------|
| `/` | _TBD_ | homepage |
| `StandardPage` | _TBD_ | representative Wagtail page |
| `/dashboard/` | _TBD_ | member dashboard |

## RSS / load

```bash
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}'
cat /sys/fs/cgroup/memory.peak  # inside container
```

| Service | Idle RSS | Post-load RSS | Load |
|---------|---------:|-------------:|------|
| gunicorn | _TBD_ | _TBD_ | _TBD_ |
| celery worker | _TBD_ | _TBD_ | _TBD_ |

Representative load: `k6 run` or `locust` against `/`, a `StandardPage`,
`/dashboard/`, and `/meetings/` for 60s at 20 VUs. Record p50/p95/p99.

## PERF-SENSITIVE paths

- `neuromancers_network/meetings/selectors.py` (`published_meetings`, `review_stats`)
- `neuromancers_network/peers/selectors.py` (`approved_peers`)
- `neuromancers_network/analytics/metrics.py` (`platform_metrics`, `series_for_metric`)
- `neuromancers_network/core/views/calendar.py` (`CalendarFeedView`)
- `neuromancers_network/taxonomy/selectors.py` (`language_choices`, `country_choices`, `tag_choices`)
- `neuromancers_network/moderation/export.py` (`_build_zip`)
- `neuromancers_network/analytics/services.py` (`sync_analytics_ledgers`)
- `neuromancers_network/inbox/events.py` (`persist_notifications`)

## Reproduction handover

Run on staging with the production compose stack; paste `docker stats`,
`memory.peak`, query counts, and p95 back into this document before marking
OPT-1 done. OPT-11 index work is blocked on the `EXPLAIN (ANALYZE, BUFFERS)`
output recorded here.

# Performance baseline

Measurement-only. Captured after the localization, session and query-budget
work on `staging`.

## Query counts

Use `django.test.utils.CaptureQueriesContext` or `pytest-django`'s
`django_assert_num_queries` against the test database with a representative
fixture set:

```bash
uv run pytest neuromancers_network/core/tests/test_query_budget.py -q
```

| Path | Queries | Notes |
|------|--------:|-------|
| `/` | measured by focused tests | homepage |
| `StandardPage` | measured by focused tests | representative Wagtail page |
| `/dashboard/` | measured by focused tests | member dashboard |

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

## Runtime JIT CSS

`JITCSSMiddleware` compiles through the Go sidecar and stores the result in the
configured cache. Compiles are serialized per content-addressed token with
`cache.add`; the Go sidecar separately caps concurrent Tailwind processes.

Verification:

```bash
curl -sS http://localhost:6060/healthz
```

Expected `200 ok`. A cold page load should queue one compile and subsequent
loads should fetch the cached artifact.

## Index evidence

Run the read-only candidate planner before and after a migration on the same
database:

```bash
uv run manage.py explain_index_candidates --candidate provider_rooms --analyze
```

Record the plans here and keep only indexes that change the plan or materially
reduce the measured cost.

| Index | Before | After | Decision |
|---|---|---|---|
| `meeting_provider_room_idx` | _pending staging handover_ | _pending staging handover_ | Candidate: unindexed provider-room point lookup |
| `request_provider_room_idx` | _pending staging handover_ | _pending staging handover_ | Candidate: unindexed provider-room point lookup |

Booking/request list, review aggregate and session-count candidates are printed
by the same command. Add them only if the plans justify the write cost.

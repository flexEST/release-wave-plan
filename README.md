# Release Wave Plan

Check that a multi-service rollout fits its deployment capacity before anyone
deploys. Given release dependencies and capacity pools, this tool outputs an
ordered wave plan and explains which releases cannot run. It reads local JSON
and prints JSON; it does not contact deployment systems or change any files.

## Try the storefront rollout

Python 3.10 or newer; no dependencies to install.

```sh
python release_wave_plan.py examples/storefront.json
python release_wave_plan.py examples/storefront.json --failed expand-order-schema
python -m unittest discover -s tests -v
```

The normal example schedules eight releases in five waves. The database pool
has one slot, so the schema and index changes cannot share a wave. If the
order schema expansion fails, the checkout API, checkout web, and traffic
switch are blocked. Search and the status page still have a valid plan.

## Manifest

```json
{
  "max_parallel": 2,
  "pools": {"database": 1, "canary": 2},
  "releases": [
    {"id": "expand-schema", "pool": "database", "slots": 1, "needs": []},
    {"id": "payments-canary", "pool": "canary", "slots": 2, "needs": ["expand-schema"]}
  ]
}
```

- Each release uses a positive number of slots in exactly one named pool. Pool
  capacities and the global release count apply separately in every wave.
- A release's prerequisites must be scheduled in earlier waves. Cycles and
  references to undeclared releases are invalid.
- Repeat `--failed ID` to model several prior failures. The `failed` map identifies
  manually marked failures and releases that exceed their pool's capacity. The
  `blocked` map lists the root causes that prevent each downstream release from
  running, including multiple causes when applicable.
- Exit codes: `0` for a complete plan; `1` for an incomplete plan (JSON still
  emitted); `2` for invalid input (diagnostic to stderr).

## Scheduling tradeoffs

The planner gives ready releases with longer downstream dependency chains
first choice of slots, then breaks ties by release ID. It skips ready releases
that don't fit the current wave and tries them again later. The plan is
deterministic, not guaranteed to minimize wave count or elapsed time. Waves
are barriers, not time estimates. There is no retry execution, checkpoint
tracking, calendar scheduling, or multi-pool resource reservation.

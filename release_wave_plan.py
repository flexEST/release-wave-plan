"""Plan release waves from a local JSON manifest. Does not deploy anything."""
import argparse
from collections import Counter
from pathlib import Path
import json
import sys


def positive(value):
    return type(value) is int and value > 0


def topo(nodes):
    pending = set(nodes)
    result = []
    while pending:
        ready = sorted(n for n in pending if not pending.intersection(nodes[n]['needs']))
        if not ready:
            raise ValueError("cycle prevents scheduling: " + ", ".join(sorted(pending)))
        pending.difference_update(ready)
        result.extend(ready)
    return result


def parse(manifest):
    if not isinstance(manifest, dict):
        raise ValueError("manifest must be a JSON object")
    limit, pools, jobs = (manifest.get(k) for k in ('max_parallel', 'pools', 'releases'))
    if not positive(limit):
        raise ValueError("max_parallel must be a positive integer")
    if not isinstance(pools, dict) or not all(p and positive(c) for p, c in pools.items()):
        raise ValueError("pools must map names to positive integer capacities")
    if not isinstance(jobs, list) or not jobs:
        raise ValueError("releases must be a nonempty list")
    nodes = {}
    for job in jobs:
        if not isinstance(job, dict):
            raise ValueError("each release must be a JSON object")
        name, pool, weight, needs = (job.get(k) for k in ('id', 'pool', 'slots', 'needs'))
        if not isinstance(name, str) or not name.strip() or name in nodes:
            raise ValueError(f"invalid or duplicate release id: {name!r}")
        if not isinstance(pool, str) or pool not in pools or not positive(weight):
            raise ValueError(f"{name}: specify a known pool and positive integer slots")
        if not isinstance(needs, list) or not all(isinstance(n, str) for n in needs):
            raise ValueError(f"{name}: needs must be an array of release IDs")
        if len(needs) != len(set(needs)):
            raise ValueError(f"{name}: duplicate dependency")
        nodes[name] = job
    for name, job in nodes.items():
        missing = set(job['needs']) - nodes.keys()
        if missing:
            raise ValueError(f"{name}: unknown dependencies: {', '.join(sorted(missing))}")
    return limit, pools, nodes


def plan(manifest, failures=()):
    limit, pools, nodes = parse(manifest)
    order = topo(nodes)
    failures = set(failures)
    missing = failures - nodes.keys()
    if missing:
        raise ValueError("unknown failed releases: " + ", ".join(sorted(missing)))
    roots, obstacles = {}, {}
    for name in order:
        job = nodes[name]
        direct = {name} if name in failures else set()
        if job['slots'] > pools[job['pool']]:
            direct.add(name)
        if direct:
            reasons = []
            if name in failures:
                reasons.append("marked_failed")
            if job['slots'] > pools[job['pool']]:
                reasons.append("exceeds_pool_capacity")
            obstacles[name] = reasons
        inherited = set().union(*(roots.get(n, ()) for n in job['needs']))
        if direct or inherited:
            roots[name] = direct | inherited

    # Prioritize the longest remaining dependency chain; stable IDs break ties.
    depth = {name: 1 for name in nodes if name not in roots}
    for name in reversed(order):
        if name in depth:
            for dependency in nodes[name]['needs']:
                depth[dependency] = max(depth[dependency], depth[name] + 1)
    wait, done, waves = set(nodes) - roots.keys(), set(), []
    while wait:
        candidates = sorted((n for n in wait if set(nodes[n]['needs']) <= done),
                            key=lambda n: (-depth[n], n))
        chosen, use = [], Counter()
        for name in candidates:
            job = nodes[name]
            p, cost = job['pool'], job['slots']
            if len(chosen) == limit:
                break
            if use[p] + cost <= pools[p]:
                chosen.append(name)
                use[p] += cost
        if not chosen:
            raise RuntimeError("internal error: validated graph made no progress")
        waves.append({'wave': len(waves) + 1, 'releases': chosen, 'pool_slots': dict(use)})
        done.update(chosen)
        wait.difference_update(chosen)
    blocked = {name: sorted(roots[name]) for name in sorted(roots) if name not in obstacles}
    return {
        'status': 'incomplete' if obstacles else 'complete',
        'waves': waves,
        'failed': dict(sorted(obstacles.items())),
        'blocked': blocked,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--failed', action='append', default=[], metavar='ID',
                        help='model an already failed release; repeat for multiple failures')
    args = parser.parse_args(argv)
    try:
        result = plan(json.loads(args.manifest.read_text(encoding='utf-8')), args.failed)
    except (ValueError, OSError) as error:
        print(f"release-wave-plan: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(result['status'] == 'incomplete')


if __name__ == '__main__':
    sys.exit(main())

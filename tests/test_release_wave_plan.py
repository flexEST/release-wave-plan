import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

from release_wave_plan import plan

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "storefront.json"


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads(EXAMPLE.read_text())

    def test_dependency_and_capacity_invariants(self):
        result = plan(self.config)
        by_name = {j['id']: j for j in self.config['releases']}
        seen = set()
        for wave in result['waves']:
            names = wave['releases']
            self.assertLessEqual(len(names), self.config['max_parallel'])
            self.assertFalse(seen.intersection(names))
            for name in names:
                self.assertLessEqual(set(by_name[name]['needs']), seen)
            for pool, cap in self.config['pools'].items():
                use = sum(by_name[n]['slots'] for n in names if by_name[n]['pool'] == pool)
                self.assertEqual(use, wave['pool_slots'].get(pool, 0))
                self.assertLessEqual(use, cap)
            seen.update(names)
        self.assertEqual(seen, set(by_name))
        self.assertEqual(result['status'], 'complete')

    def test_stable_when_manifest_reordered(self):
        alternate = copy.deepcopy(self.config)
        alternate['releases'].reverse()
        self.assertEqual(plan(self.config), plan(alternate))

    def test_failed_root_blocks_transitively_but_not_independent_chain(self):
        result = plan(self.config, ['expand-order-schema'])
        self.assertEqual(result['failed'], {'expand-order-schema': ['marked_failed']})
        self.assertEqual(result['blocked'], {
            name: ['expand-order-schema'] for name in [
                'checkout-api', 'checkout-web', 'switch-checkout-traffic']
        })
        self.assertIn('catalog-web', {n for w in result['waves'] for n in w['releases']})

    def test_impossible_capacity_and_multiple_root_causes(self):
        self.config['pools']['canary'] = 1
        self.config['releases'][-1]['needs'].append('catalog-web')
        result = plan(self.config, ['expand-search-index'])
        self.assertEqual(result['failed']['checkout-api'], ['exceeds_pool_capacity'])
        self.assertEqual(result['blocked']['switch-checkout-traffic'],
                         ['checkout-api', 'expand-search-index'])

    def test_cycle_rejected_with_context(self):
        self.config['releases'][0]['needs'] = ['checkout-web']
        with self.assertRaisesRegex(ValueError, 'cycle.*expand-order-schema'):
            plan(self.config)

    def test_unknown_dependency_rejected(self):
        self.config['releases'][0]['needs'] = ['not-here']
        with self.assertRaisesRegex(ValueError, 'unknown dependencies: not-here'):
            plan(self.config)

    def test_bool_is_not_capacity(self):
        self.config['max_parallel'] = True
        with self.assertRaisesRegex(ValueError, 'positive integer'):
            plan(self.config)

    def test_cli_exit_status_and_json(self):
        for extra, code, status in [
            ([], 0, 'complete'),
            (['--failed', 'expand-order-schema'], 1, 'incomplete'),
            (['--failed', 'not-here'], 2, None),
        ]:
            with self.subTest(extra=extra):
                cmd = [sys.executable, str(ROOT / 'release_wave_plan.py'), str(EXAMPLE), *extra]
                result = subprocess.run(cmd, check=False, text=True, capture_output=True)
                self.assertEqual(result.returncode, code)
                if status is None:
                    self.assertIn('unknown failed releases', result.stderr)
                else:
                    self.assertEqual(json.loads(result.stdout)['status'], status)

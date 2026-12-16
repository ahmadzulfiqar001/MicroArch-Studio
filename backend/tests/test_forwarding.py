import unittest
from backend.engine.config import Config
from backend.engine.isa import parse
from backend.engine.simulator import Simulator
from backend.engine.workloads import WORKLOADS


class ForwardingTests(unittest.TestCase):
    def simulate(self, source, **options):
        cpu = Simulator(parse(source), Config(forwarding=True, **options))
        snapshots = []
        while not cpu.finished:
            snapshots.append(cpu.step())
        self.assertEqual(cpu.validate()['status'], 'passed')
        return cpu, snapshots

    def test_demo_forwards_before_retirement(self):
        source = WORKLOADS['forwarding']['source']
        cpu, _ = self.simulate(source)
        baseline = Simulator(parse(source)); baseline.run()
        load = next(e for e in cpu.history if e.instruction.op == 'LOAD')
        store = next(e for e in cpu.history if e.id == load.forwarded_from)
        self.assertLess(load.stages['issue'], store.stages['commit'])
        self.assertEqual(cpu.registers[5], 42)
        self.assertLess(cpu.cycle, baseline.cycle)

    def test_youngest_matching_store(self):
        source = 'ADDI R1,R0,42\nADDI R2,R0,2\nDIV R3,R1,R2\nDIV R4,R3,R2\nSTORE R1,0(R0)\nSTORE R2,0(R0)\nLOAD R5,0(R0)\nHALT'
        cpu, _ = self.simulate(source)
        load = next(e for e in cpu.history if e.instruction.op == 'LOAD')
        stores = [e for e in cpu.history if e.instruction.op == 'STORE']
        self.assertEqual(load.forwarded_from, stores[-1].id)
        self.assertEqual(cpu.registers[5], 2)

    def test_nonmatching_address(self):
        source = WORKLOADS['forwarding']['source'].replace('LOAD R5,0(R0)', 'LOAD R5,4(R0)')
        cpu, _ = self.simulate(source)
        self.assertEqual(cpu.registers[5], 0)
        self.assertEqual(cpu.metrics()['forwarded_loads'], 0)

    def test_unknown_store_address_blocks_load(self):
        source = 'ADDI R1,R0,8\nADDI R2,R0,2\nDIV R3,R1,R2\nSTORE R1,0(R3)\nLOAD R5,4(R0)\nHALT'
        cpu, states = self.simulate(source)
        self.assertTrue(any('address unresolved' in e['wait_reason'] for s in states for e in s['rob']))
        self.assertEqual(cpu.registers[5], 8)

    def test_unready_store_data(self):
        cpu, _ = self.simulate('ADDI R1,R0,8\nADDI R2,R0,2\nDIV R3,R1,R2\nSTORE R3,0(R0)\nLOAD R5,0(R0)\nHALT')
        self.assertEqual(cpu.registers[5], 4)

    def test_wrong_path_forwarding_is_squashed(self):
        source = 'ADDI R1,R0,42\nADDI R2,R0,2\nDIV R3,R1,R2\nDIV R4,R3,R2\nBEQ R4,R4,safe\nSTORE R1,0(R0)\nLOAD R5,0(R0)\nsafe: HALT'
        cpu, _ = self.simulate(source, width=4)
        self.assertTrue(any(e.forwarded_from is not None and e.status == 'squash' for e in cpu.history))
        self.assertEqual(cpu.memory, {})
        self.assertEqual(cpu.registers[5], 0)
        self.assertEqual(cpu.metrics()['forwarded_loads'], 0)

    def test_precise_fault_preserved(self):
        cpu, _ = self.simulate('ADDI R1,R0,9\nDIV R2,R1,R0\nSTORE R1,0(R0)\nLOAD R3,0(R0)\nHALT')
        self.assertEqual(cpu.memory, {})
        self.assertEqual(cpu.registers[3], 0)
        self.assertEqual(cpu.fault, 'Division by zero.')

    def test_all_workloads_forwarding(self):
        for name, workload in WORKLOADS.items():
            for mode in ('in-order', 'out-of-order'):
                for width in (1, 2, 4, 8):
                    with self.subTest(name=name, mode=mode, width=width):
                        cpu = Simulator(parse(workload['source']), Config(forwarding=True, mode=mode, width=width), workload.get('memory'))
                        cpu.run()
                        self.assertEqual(cpu.validate()['status'], 'passed')

    def test_waiting_reasons_and_in_order_block(self):
        _, states = self.simulate(WORKLOADS['mixed']['source'], mode='in-order')
        reasons = [e['wait_reason'] for s in states for e in s['rob']]
        self.assertTrue(any(r.startswith('RAW dependency: waiting for #') for r in reasons))
        self.assertTrue(any(r.startswith('In-order scheduling:') for r in reasons))
        cpu = Simulator(parse(WORKLOADS['mixed']['source']), Config(rob_size=2))
        states = []
        while not cpu.finished: states.append(cpu.step())
        self.assertTrue(any(e['wait_reason'] == 'ROB full' for s in states for e in s['decode_queue']))

    def test_forwarding_type_validation(self):
        with self.assertRaises(ValueError): Config(forwarding='yes')

    def test_comparison_sessions_are_independent(self):
        from backend.app.service import Service
        service = Service()
        source = WORKLOADS['mixed']['source']
        left = service.request('POST', '/api/sessions', {'source': source, 'config': {'mode': 'in-order'}})
        right = service.request('POST', '/api/sessions', {'source': source})
        service.request('POST', f"/api/sessions/{left['session']}/step", {})
        self.assertEqual(service.request('GET', f"/api/sessions/{right['session']}")['cycle'], 0)
        results = [service.request('POST', f"/api/sessions/{p['session']}/run", {}) for p in (left, right)]
        self.assertTrue(all(r['validation']['status'] == 'passed' for r in results))
        self.assertLess(results[1]['cycle'], results[0]['cycle'])
        self.assertEqual(results[1]['registers'], results[0]['registers'])

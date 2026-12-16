import random
import unittest

from backend.engine.analysis import compare
from backend.engine.config import Config
from backend.engine.isa import ProgramError, parse
from backend.engine.predictor import Predictor
from backend.engine.reference import interpret
from backend.engine.simulator import Simulator
from backend.engine.workloads import WORKLOADS


class EngineTests(unittest.TestCase):
    def check_program(self, source, config=None, memory=None):
        cpu = Simulator(parse(source), config, memory)
        cpu.run()
        self.assertEqual(cpu.validate()["status"], "passed")
        committed = [e.id for e in cpu.history if "commit" in e.stages]
        self.assertEqual(committed, sorted(set(committed)))
        self.assertFalse(any("commit" in e.stages and "squash" in e.stages for e in cpu.history))
        return cpu

    def test_all_workloads_and_modes(self):
        for name, workload in WORKLOADS.items():
            for mode in ("in-order", "out-of-order"):
                for width in (1, 2, 4, 8):
                    for policy in ("not-taken", "one-bit", "two-bit"):
                        with self.subTest(workload=name, mode=mode, width=width, policy=policy):
                            self.check_program(workload["source"], Config(mode=mode, width=width, predictor=policy), workload.get("memory"))

    def test_seeded_random_differential(self):
        for seed in range(60):
            rng = random.Random(seed)
            lines = [f"ADDI R{i}, R0, {rng.randint(-100, 100)}" for i in range(1, 9)]
            for _ in range(45):
                op = rng.choice(["ADD", "SUB", "MUL", "AND", "OR", "XOR", "SLL", "SRL", "SLT"])
                lines.append(f"{op} R{rng.randrange(9)}, R{rng.randrange(9)}, R{rng.randrange(9)}")
            self.check_program("\n".join(lines) + "\nHALT", Config(width=rng.choice([1, 2, 4]), physical_registers=rng.choice([33, 36, 64]), rob_size=rng.choice([2, 8, 32]), rs_size=rng.choice([1, 4, 16])))

    def test_wrong_path_fault_and_store(self):
        cpu = self.check_program(WORKLOADS["recovery"]["source"])
        self.assertIsNone(cpu.fault)
        self.assertEqual(cpu.memory, {})
        self.assertGreater(cpu.squashed, 0)

    def test_precise_fault(self):
        cpu = self.check_program("ADDI R1,R0,9\nDIV R2,R1,R0\nADDI R1,R0,99\nSTORE R1,0(R0)\nHALT")
        self.assertEqual(cpu.registers[1], 9)
        self.assertEqual(cpu.memory, {})
        self.assertEqual(cpu.fault, "Division by zero.")

    def test_overlapping_branches_and_register_reclamation(self):
        source = "ADDI R1,R0,12\nADDI R2,R0,2\nDIV R3,R1,R2\nBEQ R3,R3,outer\nBEQ R0,R0,wrong\nADDI R5,R0,8\nwrong: STORE R1,0(R0)\nouter: ADDI R6,R0,42\nHALT"
        for physical in (33, 34, 40, 64):
            self.check_program(source, Config(width=4, physical_registers=physical))

    def test_overflow_shift_division_and_zero(self):
        cpu = self.check_program("ADDI R1,R0,2147483647\nADDI R1,R1,1\nADDI R2,R0,-3\nDIV R3,R1,R2\nSRL R4,R1,R2\nSLL R5,R2,R2\nADDI R0,R0,9\nHALT")
        self.assertEqual(cpu.registers[1], -2147483648)
        self.assertEqual(cpu.registers[3], 715827882)
        self.assertEqual(cpu.registers[4], 4)
        self.assertEqual(cpu.registers[0], 0)

    def test_memory_fault_and_default_zero(self):
        self.assertEqual(self.check_program("LOAD R1,0(R0)\nHALT").registers[1], 0)
        self.assertIsNotNone(self.check_program("LOAD R1,2(R0)\nHALT").fault)

    def test_predictor_saturation(self):
        predictor = Predictor("two-bit")
        self.assertFalse(predictor.predict(0))
        for _ in range(10): predictor.update(0, True)
        self.assertEqual(predictor.table[0], 3)
        predictor.update(0, False)
        self.assertTrue(predictor.predict(0))
        for _ in range(10): predictor.update(0, False)
        self.assertEqual(predictor.table[0], 0)

    def test_parser_errors(self):
        for source in ("", "ADD R32,R0,R0", "ADDI R1,R0,no", "BEQ R0,R0,missing", "x: NOP\nx: HALT", "BOGUS", "LOAD R1,0", "HALT R1"):
            with self.subTest(source=source), self.assertRaises(ProgramError): parse(source)

    def test_config_errors(self):
        for values in ({"width": 3}, {"width": True}, {"physical_registers": 32}, {"mode": "fake"}, {"rs_size": 0}):
            with self.assertRaises(ValueError): Config(**values)

    def test_deterministic_cycles(self):
        program = parse(WORKLOADS["loop"]["source"])
        first, second = Simulator(program), Simulator(program)
        while not first.finished:
            self.assertEqual(first.step(), second.step())

    def test_limits(self):
        cpu = Simulator(parse("again: JUMP again"))
        with self.assertRaises(ProgramError): cpu.run(20)
        with self.assertRaises(ProgramError): interpret(cpu.program, limit=20)

    def test_ooo_bypasses_dependency(self):
        rows = compare(WORKLOADS["mixed"]["source"], configs=[Config(mode="in-order"), Config(mode="out-of-order")])
        self.assertLess(rows[1]["metrics"]["cycles"], rows[0]["metrics"]["cycles"])

    def test_fixed_latency_and_width(self):
        cpu = self.check_program("ADDI R1,R0,2\nMUL R2,R1,R1\nHALT", Config(width=1))
        multiply = cpu.history[1]
        self.assertEqual(multiply.stages["writeback"] - multiply.stages["issue"], 3)
        for cycle in range(cpu.cycle + 1):
            self.assertLessEqual(sum(e.stages.get("issue") == cycle for e in cpu.history), 1)


if __name__ == "__main__":
    unittest.main()

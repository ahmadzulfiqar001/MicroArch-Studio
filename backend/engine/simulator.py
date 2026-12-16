"""Deterministic, non-pipelined execution units and precise retirement."""

from collections import Counter
from dataclasses import asdict, dataclass, field

from .config import Config
from .isa import BRANCHES, LATENCIES, Instruction, ProgramError, address, branch_taken, calculate, unit
from .predictor import Predictor
from .reference import interpret


@dataclass
class Entry:
    id: int
    instruction: Instruction
    predicted_pc: int
    sources: list[int] = field(default_factory=list)
    destination: int | None = None
    old_destination: int | None = None
    status: str = "fetch"
    remaining: int = 0
    value: int = 0
    address: int | None = None
    fault: str | None = None
    taken: bool | None = None
    wait_reason: str = ""
    forwarded_from: int | None = None
    forwarded_value: int | None = None
    stages: dict[str, int] = field(default_factory=dict)


class Simulator:
    def __init__(self, program: list[Instruction], config: Config | None = None, memory: dict[int, int] | None = None):
        self.program, self.config = program, config or Config()
        self.initial_memory = dict(memory or {})
        for location, value in self.initial_memory.items():
            address(location)
            if type(value) is not int or not -(2**31) <= value < 2**31:
                raise ValueError("Memory values must be signed 32-bit integers.")
        self.memory = dict(self.initial_memory)
        self.registers = [0] * 32
        self.physical = [0] * self.config.physical_registers
        self.ready = [True] * self.config.physical_registers
        self.rat = list(range(32))
        self.committed_rat = list(range(32))
        self.free = list(range(32, self.config.physical_registers))
        self.predictor = Predictor(self.config.predictor)
        self.fetch_queue: list[Entry] = []
        self.decode_queue: list[Entry] = []
        self.rob: list[Entry] = []
        self.history: list[Entry] = []
        self.events: list[dict] = []
        self.stalls: Counter = Counter()
        self.utilization: Counter = Counter()
        self.cycle = self.pc = self.retired = 0
        self.branches = self.mispredictions = self.squashed = 0
        self.rob_sum = self.rob_max = self.rs_sum = 0
        self.fetch_stopped = self.finished = False
        self.fault: str | None = None

    def event(self, entry: Entry, stage: str):
        entry.status = stage
        entry.stages[stage] = self.cycle
        self.events.append({"cycle": self.cycle, "id": entry.id, "pc": entry.instruction.pc, "stage": stage})

    def step(self) -> dict:
        if self.finished:
            return self.snapshot()
        if self.cycle >= 10000:
            raise ProgramError("Simulation reached the 10000-cycle limit.")
        self.cycle += 1
        self.events = []
        for entry in self.rob + self.decode_queue + self.fetch_queue:
            entry.wait_reason = ""
        self.commit()
        if not self.finished:
            recovered = self.execute()
            self.issue()
            if not recovered:
                self.dispatch()
                self.decode()
                self.fetch()
            if not self.rob and not self.fetch_queue and not self.decode_queue and self.pc >= len(self.program):
                self.finished = True
        self.rob_sum += len(self.rob)
        self.rob_max = max(self.rob_max, len(self.rob))
        self.rs_sum += sum(e.status == "dispatch" for e in self.rob)
        self.check_invariants()
        return self.snapshot()

    def fetch(self):
        for _ in range(self.config.width):
            if self.fetch_stopped or not 0 <= self.pc < len(self.program) or len(self.fetch_queue) >= self.config.width * 2:
                break
            ins = self.program[self.pc]
            predicted = ins.target if ins.op == "JUMP" or (ins.op in BRANCHES and self.predictor.predict(ins.pc)) else self.pc + 1
            entry = Entry(len(self.history) + 1, ins, predicted)
            self.history.append(entry)
            self.fetch_queue.append(entry)
            self.event(entry, "fetch")
            self.pc = predicted
            if ins.op == "HALT":
                self.fetch_stopped = True

    def decode(self):
        for _ in range(self.config.width):
            if not self.fetch_queue or len(self.decode_queue) >= self.config.width * 2:
                break
            entry = self.fetch_queue.pop(0)
            self.decode_queue.append(entry)
            self.event(entry, "decode")

    def dispatch(self):
        for _ in range(self.config.width):
            if not self.decode_queue:
                break
            entry = self.decode_queue[0]
            if len(self.rob) >= self.config.rob_size:
                for waiting in self.decode_queue:
                    waiting.wait_reason = "ROB full"
                self.stalls["ROB full"] += 1
                break
            if sum(e.status == "dispatch" for e in self.rob) >= self.config.rs_size:
                for waiting in self.decode_queue:
                    waiting.wait_reason = "Reservation stations full"
                self.stalls["Reservation stations full"] += 1
                break
            dest = entry.instruction.dest
            if dest and not self.free:
                for waiting in self.decode_queue:
                    waiting.wait_reason = "Physical registers full"
                self.stalls["Physical registers full"] += 1
                break
            entry.sources = [self.rat[r] for r in entry.instruction.sources]
            if dest:
                entry.old_destination = self.rat[dest]
                entry.destination = self.free.pop(0)
                self.rat[dest] = entry.destination
                self.ready[entry.destination] = False
            self.decode_queue.pop(0)
            self.rob.append(entry)
            self.event(entry, "dispatch")

    def memory_dependency(self, entry, older):
        memory = [e for e in older if e.instruction.op in {"LOAD", "STORE"}]
        if not self.config.forwarding:
            return ("Memory ordering: older memory operation must retire", None) if memory else ("", None)
        stores = [e for e in memory if e.instruction.op == "STORE"]
        for store in stores:
            if store.address is None:
                return (f"Older store #{store.id}: address unresolved", None)
            if store.fault:
                return (f"Older store #{store.id}: pending fault", None)
        if entry.instruction.op == "STORE":
            return "", None
        location = self.physical[entry.sources[0]] + entry.instruction.immediate
        matching = [e for e in stores if e.address == location]
        return "", matching[-1] if matching else None

    def issue(self):
        busy = Counter(unit(e.instruction.op) for e in self.rob if e.status == "execute")
        issued = 0
        blocked = None
        for index, entry in enumerate(self.rob):
            if entry.status != "dispatch":
                continue
            if blocked is not None:
                entry.wait_reason = f"In-order scheduling: waiting behind #{blocked}"
                continue
            if issued >= self.config.width:
                entry.wait_reason = "Issue width used for this cycle"
                continue
            reason, forwarding_store = "", None
            kind = unit(entry.instruction.op)
            missing = [p for p in entry.sources if not self.ready[p]]
            if missing:
                producers = [f"#{e.id} (P{e.destination})" for e in self.rob if e.destination in missing]
                reason = "RAW dependency: waiting for " + ", ".join(producers)
            elif entry.instruction.op in {"LOAD", "STORE"}:
                reason, forwarding_store = self.memory_dependency(entry, self.rob[:index])
            if not reason and busy[kind] >= self.config.units[kind]:
                reason = f"Execution unit busy: {kind}"
            if reason:
                entry.wait_reason = reason
                self.stalls[reason.split(":")[0] if not reason.startswith("Older store") else "Memory ordering"] += 1
                if self.config.mode == "in-order":
                    blocked = entry.id
                continue
            if forwarding_store is not None:
                entry.forwarded_from = forwarding_store.id
                entry.forwarded_value = forwarding_store.value
            self.event(entry, "issue")
            self.event(entry, "execute")
            entry.remaining = LATENCIES.get(entry.instruction.op, 1)
            busy[kind] += 1
            issued += 1

    def execute(self) -> bool:
        recovered = False
        # Older branches resolve first, so a squashed younger result cannot escape.
        for entry in list(self.rob):
            if entry not in self.rob or entry.status != "execute":
                continue
            self.utilization[unit(entry.instruction.op)] += 1
            entry.remaining -= 1
            if entry.remaining:
                continue
            ins = entry.instruction
            values = [self.physical[p] for p in entry.sources]
            try:
                if ins.op == "LOAD":
                    entry.address = address(values[0] + ins.immediate)
                    entry.value = entry.forwarded_value if entry.forwarded_from is not None else self.memory.get(entry.address, 0)
                elif ins.op == "STORE":
                    entry.address = address(values[1] + ins.immediate)
                    entry.value = values[0]
                elif ins.op in BRANCHES | {"JUMP"}:
                    entry.taken = branch_taken(ins.op, values)
                    actual = ins.target if entry.taken else ins.pc + 1
                    if actual != entry.predicted_pc:
                        self.recover(entry, actual)
                        recovered = True
                else:
                    entry.value = calculate(ins.op, values, ins.immediate)
            except ProgramError as exc:
                entry.fault = str(exc)
            if entry.destination is not None:
                self.physical[entry.destination] = entry.value
                self.ready[entry.destination] = True
            self.event(entry, "writeback")
        return recovered

    def recover(self, branch: Entry, pc: int):
        position = self.rob.index(branch)
        younger = self.rob[position + 1:] + self.decode_queue + self.fetch_queue
        for entry in younger:
            self.event(entry, "squash")
        self.squashed += len(younger)
        self.rob = self.rob[:position + 1]
        self.fetch_queue, self.decode_queue = [], []
        self.rebuild_mappings()
        self.pc, self.fetch_stopped = pc, False

    def rebuild_mappings(self):
        # Start at the current committed state, including commits since prediction.
        self.rat = list(self.committed_rat)
        used = set(self.committed_rat)
        for entry in self.rob:
            used.update(entry.sources)
            if entry.destination is not None:
                self.rat[entry.instruction.dest] = entry.destination
                used.add(entry.destination)
            if entry.old_destination is not None:
                used.add(entry.old_destination)
        self.free = [p for p in range(self.config.physical_registers) if p not in used]
        for p in self.free:
            self.ready[p] = True

    def commit(self):
        for _ in range(self.config.width):
            if not self.rob or self.rob[0].status != "writeback":
                break
            entry = self.rob[0]
            ins = entry.instruction
            if entry.fault:
                self.fault, self.finished = entry.fault, True
                self.event(entry, "fault")
                self.clear_younger(entry)
                break
            self.rob.pop(0)
            if entry.destination is not None:
                self.registers[ins.dest] = entry.value
                self.committed_rat[ins.dest] = entry.destination
                self.free.append(entry.old_destination)
            if ins.op == "STORE":
                self.memory[entry.address] = entry.value
            if ins.op in BRANCHES:
                self.branches += 1
                actual = ins.target if entry.taken else ins.pc + 1
                self.mispredictions += int(actual != entry.predicted_pc)
                self.predictor.update(ins.pc, entry.taken)
            self.retired += 1
            self.event(entry, "commit")
            if ins.op == "HALT":
                self.finished = True
                self.clear_younger(entry)
                break

    def clear_younger(self, terminal: Entry):
        for entry in self.rob + self.decode_queue + self.fetch_queue:
            if entry is not terminal:
                self.event(entry, "squash")
                self.squashed += 1
        self.rob, self.decode_queue, self.fetch_queue = [], [], []
        self.rebuild_mappings()

    def check_invariants(self):
        assert self.registers[0] == self.physical[0] == 0
        assert len(self.free) == len(set(self.free))
        assert not set(self.free).intersection(self.rat + self.committed_rat)
        assert len(self.rob) <= self.config.rob_size
        assert sum(e.status == "dispatch" for e in self.rob) <= self.config.rs_size
        busy = Counter(unit(e.instruction.op) for e in self.rob if e.status == "execute")
        assert all(n <= self.config.units[kind] for kind, n in busy.items())
        for entry in self.rob:
            assert not set(entry.sources).intersection(self.free)
            assert not ("squash" in entry.stages or "commit" in entry.stages)

    def run(self, limit: int = 10000) -> dict:
        for _ in range(limit):
            if self.finished: break
            self.step()
        if not self.finished:
            raise ProgramError(f"Simulation did not finish within {limit} additional cycles.")
        return self.snapshot()

    def validate(self) -> dict:
        if not self.finished:
            return {"status": "pending", "message": "Finish the simulation to compare architectural state."}
        reference = interpret(self.program, self.initial_memory)
        passed = self.registers == reference["registers"] and self.memory == reference["memory"] and self.fault == reference["fault"] and self.retired == reference["retired"]
        return {"status": "passed" if passed else "failed", "reference": reference}

    def metrics(self) -> dict:
        return {"cycles": self.cycle, "retired": self.retired, "ipc": self.retired / self.cycle if self.cycle else 0,
                "cpi": self.cycle / self.retired if self.retired else 0, "stalls": dict(self.stalls),
                "average_rob": self.rob_sum / self.cycle if self.cycle else 0, "max_rob": self.rob_max,
                "average_rs": self.rs_sum / self.cycle if self.cycle else 0,
                "branches": self.branches, "mispredictions": self.mispredictions,
                "prediction_accuracy": (self.branches - self.mispredictions) / self.branches if self.branches else None,
                "squashed": self.squashed,
                "forwarded_loads": sum(e.forwarded_from is not None and e.status == "commit" for e in self.history),
                "unit_utilization": {k: self.utilization[k] / (self.cycle * n) if self.cycle else 0 for k, n in self.config.units.items()}}

    def snapshot(self) -> dict:
        def row(e):
            return {"id": e.id, "pc": e.instruction.pc, "text": e.instruction.text, "op": e.instruction.op,
                    "status": e.status, "wait_reason": e.wait_reason or ("Waiting for next issue cycle" if e.status == "dispatch" else "Waiting for older instructions to retire" if e.status == "writeback" and self.rob and self.rob[0] is not e else ""),
                    "forwarded_from": e.forwarded_from, "sources": e.sources, "destination": e.destination,
                    "remaining": e.remaining, "value": e.value, "address": e.address, "fault": e.fault,
                    "predicted_pc": e.predicted_pc, "stages": dict(e.stages)}
        return {"cycle": self.cycle, "pc": self.pc, "finished": self.finished, "fault": self.fault,
                "config": asdict(self.config), "registers": list(self.registers), "memory": dict(self.memory),
                "rat": list(self.rat), "committed_rat": list(self.committed_rat), "free": list(self.free),
                "physical": [{"id": i, "value": v, "ready": self.ready[i]} for i, v in enumerate(self.physical)],
                "rob": [row(e) for e in self.rob], "fetch_queue": [row(e) for e in self.fetch_queue],
                "decode_queue": [row(e) for e in self.decode_queue],
                "reservation_stations": [row(e) for e in self.rob if e.status == "dispatch"],
                "execution_units": [row(e) for e in self.rob if e.status == "execute"],
                "lsq": [row(e) for e in self.rob if e.instruction.op in {"LOAD", "STORE"}],
                "predictor": dict(self.predictor.table), "metrics": self.metrics(),
                "events": list(self.events), "timeline": [row(e) for e in self.history[-500:]],
                "timeline_truncated": len(self.history) > 500}

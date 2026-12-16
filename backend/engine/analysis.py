from dataclasses import asdict

from .config import Config
from .isa import parse
from .simulator import Simulator


def dependencies(program):
    edges = []
    for i, first in enumerate(program):
        for second in program[i + 1:]:
            if first.dest and first.dest in second.sources:
                edges.append({"from": first.pc, "to": second.pc, "type": "RAW", "register": first.dest})
            if second.dest and second.dest in first.sources:
                edges.append({"from": first.pc, "to": second.pc, "type": "WAR", "register": second.dest})
            if first.dest and first.dest == second.dest:
                edges.append({"from": first.pc, "to": second.pc, "type": "WAW", "register": first.dest})
    return edges


def compare(source: str, memory=None, configs=None):
    program = parse(source)
    configs = configs or [Config(mode=mode, width=width) for mode in ("in-order", "out-of-order") for width in (1, 2, 4)]
    rows = []
    for config in configs:
        cpu = Simulator(program, config, memory)
        cpu.run()
        rows.append({"config": asdict(config), "metrics": cpu.metrics(), "validation": cpu.validate()["status"]})
    baseline = rows[0]["metrics"]["cycles"]
    for row in rows:
        row["speedup"] = baseline / row["metrics"]["cycles"]
    return rows

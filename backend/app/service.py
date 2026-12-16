"""Transport-independent application service used by the local HTTP server."""

from collections import OrderedDict
from dataclasses import asdict
from uuid import uuid4

from backend.engine.analysis import compare, dependencies
from backend.engine.config import Config
from backend.engine.isa import parse
from backend.engine.simulator import Simulator
from backend.engine.workloads import WORKLOADS


class Service:
    def __init__(self):
        self.sessions: OrderedDict[str, Simulator] = OrderedDict()

    def inputs(self, payload):
        if not isinstance(payload, dict):
            raise ValueError("Request must be a JSON object.")
        source = payload.get("source", "")
        if not isinstance(source, str) or len(source) > 100000:
            raise ValueError("Source must be text of at most 100000 characters.")
        raw_memory = payload.get("memory", {})
        if not isinstance(raw_memory, dict):
            raise ValueError("Initial memory must be an address-to-value JSON object.")
        memory = {int(k): v for k, v in raw_memory.items()}
        raw_config = payload.get("config", {})
        if not isinstance(raw_config, dict):
            raise ValueError("Config must be an object.")
        try:
            config = Config(**raw_config)
        except TypeError as exc:
            raise ValueError("Unknown or invalid configuration field.") from exc
        return source, memory, config

    def request(self, method, path, payload=None):
        if method == "GET" and path == "/api/health":
            return {"status": "ok", "model": "MicroArch Studio 0.1"}
        if method == "GET" and path == "/api/workloads":
            return WORKLOADS
        if method == "POST" and path in {"/api/sessions", "/api/compare", "/api/parse"}:
            source, memory, config = self.inputs(payload)
            program = parse(source)
            if path == "/api/parse":
                return {"instructions": [asdict(i) for i in program], "dependencies": dependencies(program)}
            if path == "/api/compare":
                # Hold all other resources fixed for the width/scheduling comparison.
                configs = [Config(**(asdict(config) | {"mode": mode, "width": width})) for mode in ("in-order", "out-of-order") for width in (1, 2, 4)]
                sweep = payload.get("sweep", "modes")
                if sweep == "alu":
                    configs = [Config(**(asdict(config) | {"units": config.units | {"alu": n}})) for n in (1, 2, 4, 8)]
                elif sweep == "predictor":
                    configs = [Config(**(asdict(config) | {"predictor": policy})) for policy in ("not-taken", "one-bit", "two-bit")]
                elif sweep != "modes":
                    raise ValueError("Unknown experiment sweep.")
                return {"results": compare(source, memory, configs)}
            cpu = Simulator(program, config, memory)
            cpu.source = source
            session = uuid4().hex
            self.sessions[session] = cpu
            while len(self.sessions) > 16:
                self.sessions.popitem(last=False)
            return {"session": session, "state": cpu.snapshot()}
        parts = path.strip("/").split("/")
        if len(parts) >= 3 and parts[:2] == ["api", "sessions"]:
            session = parts[2]
            if session not in self.sessions:
                raise KeyError("Session expired. Reset the simulation.")
            cpu = self.sessions[session]
            self.sessions.move_to_end(session)
            if method == "DELETE" and len(parts) == 3:
                del self.sessions[session]
                return {"deleted": True}
            action = parts[3] if len(parts) == 4 else "state"
            if method == "GET" and action == "state": return cpu.snapshot()
            if method == "POST" and action == "step": return cpu.step()
            if method == "POST" and action == "run":
                state = cpu.run()
                return state | {"validation": cpu.validate()}
            if method == "GET" and action == "validate": return cpu.validate()
            if method == "GET" and action == "export":
                return {"model": "MicroArch Studio 0.1", "source": cpu.source,
                        "program": [asdict(i) for i in cpu.program], "initial_memory": cpu.initial_memory,
                        "state": cpu.snapshot(), "validation": cpu.validate()}
        raise KeyError("Endpoint not found.")

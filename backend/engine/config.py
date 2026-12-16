from dataclasses import dataclass, field


@dataclass
class Config:
    mode: str = "out-of-order"
    width: int = 2
    rob_size: int = 32
    rs_size: int = 16
    physical_registers: int = 64
    forwarding: bool = False
    predictor: str = "two-bit"
    units: dict[str, int] = field(default_factory=lambda: {"alu": 2, "multiply": 1, "divide": 1, "memory": 1, "branch": 1})

    def __post_init__(self):
        if type(self.forwarding) is not bool:
            raise ValueError("Forwarding must be true or false.")
        if self.mode not in {"in-order", "out-of-order"}:
            raise ValueError("Mode must be in-order or out-of-order.")
        if type(self.width) is not int or self.width not in {1, 2, 4, 8}:
            raise ValueError("Width must be 1, 2, 4 or 8.")
        if self.predictor not in {"not-taken", "one-bit", "two-bit"}:
            raise ValueError("Unknown predictor.")
        for name, value, low, high in [("ROB", self.rob_size, 2, 128), ("RS", self.rs_size, 1, 128), ("physical registers", self.physical_registers, 33, 256)]:
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{name} must be an integer from {low} to {high}.")
        if set(self.units) != {"alu", "multiply", "divide", "memory", "branch"}:
            raise ValueError("Specify all five execution-unit types.")
        if any(type(n) is not int or not 1 <= n <= 8 for n in self.units.values()):
            raise ValueError("Each execution-unit count must be 1..8.")

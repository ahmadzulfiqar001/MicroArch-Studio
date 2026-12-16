class Predictor:
    def __init__(self, policy: str):
        self.policy = policy
        self.table: dict[int, int] = {}

    def predict(self, pc: int) -> bool:
        if self.policy == "not-taken": return False
        value = self.table.get(pc, 1 if self.policy == "two-bit" else 0)
        return value >= (2 if self.policy == "two-bit" else 1)

    def update(self, pc: int, taken: bool):
        if self.policy == "one-bit": self.table[pc] = int(taken)
        if self.policy == "two-bit":
            self.table[pc] = min(3, max(0, self.table.get(pc, 1) + (1 if taken else -1)))

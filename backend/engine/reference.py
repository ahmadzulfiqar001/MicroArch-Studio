"""Sequential oracle with independent arithmetic and control flow."""

from .isa import Instruction, ProgramError, address, signed


def interpret(program: list[Instruction], memory: dict[int, int] | None = None, limit: int = 10000) -> dict:
    registers, data = [0] * 32, dict(memory or {})
    pc, retired, fault = 0, 0, None
    while 0 <= pc < len(program):
        if retired >= limit:
            raise ProgramError("Reference instruction limit exceeded; possible infinite loop.")
        ins = program[pc]
        op, next_pc, value = ins.op, pc + 1, 0
        operands = [registers[r] for r in ins.sources]
        a = operands[0] if operands else 0
        b = operands[1] if len(operands) > 1 else ins.immediate
        try:
            match op:
                case "ADD" | "ADDI": value = a + b
                case "SUB": value = a - b
                case "MUL": value = a * b
                case "DIV":
                    if b == 0: raise ProgramError("Division by zero.")
                    value = abs(a) // abs(b)
                    if (a < 0) != (b < 0): value = -value
                case "AND": value = a & b
                case "OR": value = a | b
                case "XOR": value = a ^ b
                case "SLL": value = a << (b % 32)
                case "SRL": value = (a % 2**32) >> (b % 32)
                case "SLT": value = int(a < b)
                case "LOAD": value = data.get(address(a + ins.immediate), 0)
                case "STORE": data[address(b + ins.immediate)] = a
                case "BEQ" | "BNE" | "BLT" | "BGE":
                    taken = (op == "BEQ" and a == b) or (op == "BNE" and a != b) or (op == "BLT" and a < b) or (op == "BGE" and a >= b)
                    if taken: next_pc = ins.target
                case "JUMP": next_pc = ins.target
                case "HALT":
                    retired += 1
                    break
        except ProgramError as exc:
            fault = str(exc)
            break
        if ins.dest:
            registers[ins.dest] = signed(value)
        retired += 1
        pc = next_pc
    return {"registers": registers, "memory": data, "retired": retired, "fault": fault}

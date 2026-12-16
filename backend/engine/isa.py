"""Small educational ISA; deliberately not a full RISC-V implementation."""

import re
from dataclasses import dataclass


class ProgramError(ValueError):
    pass


@dataclass(frozen=True)
class Instruction:
    pc: int
    op: str
    dest: int | None = None
    sources: tuple[int, ...] = ()
    immediate: int = 0
    target: int = 0
    text: str = ""
    line: int = 0


ARITHMETIC = {"ADD", "SUB", "MUL", "DIV", "AND", "OR", "XOR", "SLL", "SRL", "SLT"}
BRANCHES = {"BEQ", "BNE", "BLT", "BGE"}
LATENCIES = {"MUL": 3, "DIV": 8, "LOAD": 3, "STORE": 2}


def signed(value: int) -> int:
    return ((value + 2**31) % 2**32) - 2**31


def register(token: str) -> int:
    if not re.fullmatch(r"[Rr](?:[0-9]|[12][0-9]|3[01])", token):
        raise ProgramError(f"Invalid register '{token}'; use R0 to R31.")
    return int(token[1:])


def parse(source: str) -> list[Instruction]:
    labels, lines = {}, []
    for number, raw in enumerate(source.splitlines(), 1):
        text = re.split(r"#|;|//", raw)[0].strip()
        if not text:
            continue
        if ":" in text:
            label, text = text.split(":", 1)
            label, text = label.strip(), text.strip()
            if not re.fullmatch(r"[A-Za-z_]\w*", label) or label in labels:
                raise ProgramError(f"Line {number}: invalid or duplicate label '{label}'.")
            labels[label] = len(lines)
        if text:
            lines.append((number, text))
    if not lines:
        raise ProgramError("Enter at least one instruction.")
    if len(lines) > 2000:
        raise ProgramError("Program is limited to 2000 static instructions.")
    program = []
    for pc, (number, text) in enumerate(lines):
        parts = text.replace(",", " ").split()
        op, args = parts[0].upper(), parts[1:]
        dest, sources, immediate, target = None, (), 0, 0
        try:
            expected = 3 if op in ARITHMETIC | BRANCHES | {"ADDI"} else 2 if op in {"LOAD", "STORE"} else 1 if op == "JUMP" else 0
            if len(args) != expected:
                raise ProgramError(f"{op} expects {expected} operands.")
            if op in ARITHMETIC:
                dest, sources = register(args[0]), (register(args[1]), register(args[2]))
            elif op == "ADDI":
                dest, sources, immediate = register(args[0]), (register(args[1]),), int(args[2], 0)
            elif op in {"LOAD", "STORE"}:
                match = re.fullmatch(r"(-?(?:0[xX][0-9a-fA-F]+|\d+))\(([Rr]\d+)\)", args[1])
                if not match:
                    raise ProgramError("Memory syntax: LOAD R1, 0(R2) / STORE R1, 0(R2).")
                immediate, base = int(match[1], 0), register(match[2])
                if op == "LOAD":
                    dest, sources = register(args[0]), (base,)
                else:
                    sources = (register(args[0]), base)
            elif op in BRANCHES | {"JUMP"}:
                label = args[-1]
                if label not in labels:
                    raise ProgramError(f"Unknown label '{label}'.")
                target = labels[label]
                sources = tuple(register(x) for x in args[:2]) if op in BRANCHES else ()
            elif op not in {"NOP", "HALT"}:
                raise ProgramError(f"Unknown instruction '{op}'.")
        except (ValueError, IndexError) as exc:
            raise ProgramError(f"Line {number}: {exc}") from exc
        program.append(Instruction(pc, op, dest, sources, immediate, target, text, number))
    return program


def address(value: int) -> int:
    if value < 0 or value >= 4096 or value % 4:
        raise ProgramError(f"Memory address {value} must be aligned to 4 within 0..4092.")
    return value


def calculate(op: str, values: list[int], immediate: int = 0) -> int:
    a = values[0] if values else 0
    b = values[1] if len(values) > 1 else immediate
    if op in {"ADD", "ADDI"}: result = a + b
    elif op == "SUB": result = a - b
    elif op == "MUL": result = a * b
    elif op == "DIV":
        if b == 0:
            raise ProgramError("Division by zero.")
        result = (abs(a) // abs(b)) * (-1 if (a < 0) != (b < 0) else 1)
    elif op == "AND": result = a & b
    elif op == "OR": result = a | b
    elif op == "XOR": result = a ^ b
    elif op == "SLL": result = a << (b & 31)
    elif op == "SRL": result = (a & 0xFFFFFFFF) >> (b & 31)
    elif op == "SLT": result = int(a < b)
    else: result = 0
    return signed(result)


def branch_taken(op: str, values: list[int]) -> bool:
    if op == "JUMP": return True
    a, b = values
    return {"BEQ": a == b, "BNE": a != b, "BLT": a < b, "BGE": a >= b}[op]


def unit(op: str) -> str:
    if op in {"LOAD", "STORE"}: return "memory"
    if op in BRANCHES | {"JUMP"}: return "branch"
    if op == "MUL": return "multiply"
    if op == "DIV": return "divide"
    return "alu"

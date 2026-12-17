def line_cents(unit_cents: int, qty: int) -> int:
    return unit_cents * qty


def subtotal(lines: list[tuple[int, int]]) -> int:
    return sum(line_cents(unit, qty) for unit, qty in lines)


def discount(sub: int) -> int:
    if sub >= 10000:
        return (sub * 10) // 100
    return 0


def tax(amount: int) -> int:
    return (amount * 8 + 50) // 100


def total(sub: int, disc: int, tax_cents: int) -> int:
    return sub - disc + tax_cents

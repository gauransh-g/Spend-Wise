"""Group balances, computed in integer paise so splits always add up exactly."""


def to_minor(amount: float) -> int:
    return round(amount * 100)


def equal_split(amount: float, member_ids: list[str]) -> dict[str, float]:
    """₹100 between 3 → 33.34 + 33.33 + 33.33; leftover paise go to the first members."""
    share, leftover = divmod(to_minor(amount), len(member_ids))
    return {m: (share + (1 if i < leftover else 0)) / 100 for i, m in enumerate(member_ids)}


def net_balances(expenses: list[dict], settlements: list[dict], member_ids: list[str]) -> dict[str, int]:
    """Paise per member: positive = is owed money, negative = owes money."""
    net = dict.fromkeys(member_ids, 0)
    for e in expenses:
        net[e["paid_by"]] += to_minor(e["amount"])
        for member_id, owed in e["splits"].items():
            net[member_id] -= to_minor(owed)
    for s in settlements:
        net[s["payer_id"]] += to_minor(s["amount"])
        net[s["payee_id"]] -= to_minor(s["amount"])
    return net


def simplify_debts(net: dict[str, int]) -> list[tuple[str, str, float]]:
    """Greedily match the largest debtor with the largest creditor.

    Every payment clears at least one person, so n people need at most n-1 payments.
    Returns (payer, payee, amount) tuples.
    """
    debtors = sorted(([m, -v] for m, v in net.items() if v < 0), key=lambda x: -x[1])
    creditors = sorted(([m, v] for m, v in net.items() if v > 0), key=lambda x: -x[1])
    payments, i, j = [], 0, 0
    while i < len(debtors) and j < len(creditors):
        pay = min(debtors[i][1], creditors[j][1])
        payments.append((debtors[i][0], creditors[j][0], pay / 100))
        debtors[i][1] -= pay
        creditors[j][1] -= pay
        i += debtors[i][1] == 0
        j += creditors[j][1] == 0
    return payments

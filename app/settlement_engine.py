from app.currency_utils import format_paise, parse_paise


def balances_for(expenses, members):
    raw = _balances_paise(expenses, members)
    return {member: round(amount / 100, 2) for member, amount in raw.items()}


def _balances_paise(expenses, members):
    balances = {member: 0 for member in members}
    for expense in expenses:
        total_paise = parse_paise(expense["amount"])
        participants = expense["participants"] or list(members)
        count = len(participants)
        balances[expense["payer"]] += total_paise
        if total_paise % 100 == 0:
            base_rupees, leftover = divmod(total_paise // 100, count)
            for idx, person in enumerate(participants):
                balances[person] -= (base_rupees + (1 if idx < leftover else 0)) * 100
        else:
            base_paise, leftover = divmod(total_paise, count)
            for idx, person in enumerate(participants):
                balances[person] -= base_paise + (1 if idx < leftover else 0)
    return balances


def settle(expenses, members):
    balances = _balances_paise(expenses, members)
    debtors = sorted((-amount, name) for name, amount in balances.items() if amount < 0)
    creditors = sorted((amount, name) for name, amount in balances.items() if amount > 0)
    transfers = []
    i = 0
    j = 0
    while i < len(debtors) and j < len(creditors):
        owed, debtor = debtors[i]
        due, creditor = creditors[j]
        paid = min(owed, due)
        transfers.append({"from": debtor, "to": creditor, "amount": format_paise(paid)})
        owed -= paid
        due -= paid
        debtors[i] = (owed, debtor)
        creditors[j] = (due, creditor)
        if owed == 0:
            i += 1
        if due == 0:
            j += 1
    return transfers

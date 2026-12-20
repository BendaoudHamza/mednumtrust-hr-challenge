"""Questions about HR data, answered by SQL. See service.answer for the contract."""


def answer(*args, **kwargs):
    from nl2sql.service import answer as run

    return run(*args, **kwargs)

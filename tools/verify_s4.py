from strata.eval.s4 import database, report, recovery

if __name__ == '__main__':
    with database() as db:
        report(db)
    recovery()

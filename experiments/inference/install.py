"""Insert four local gates in a disposable copy of the pinned upstream source."""
from pathlib import Path

HERE = Path(__file__).resolve().parent


def install(src, header):
    base = src/"src/backend/optimizer"
    def insert(relative, old, new):
        path = base/relative
        original = path.read_text()
        if new in original:
            return
        if original.count(old)!=1:
            raise ValueError(f"unexpected source at {path}: {old!r}")
        path.write_text(original.replace(old,new))

    (base/"util/transfers.h").write_text(header)
    (base/"util/observations.inc").write_bytes((HERE/"observations.inc").read_bytes())
    # Recompile even when an incremental make has no dependency file.
    path=base/"util/clauses.c"
    if '#include "observations.inc"' not in path.read_text():
        path.write_text(path.read_text()+'\n#include "observations.inc"\n')
    path.touch()
    insert("../../include/optimizer/clauses.h", "extern bool expression_has_grouping_conflict(",
           """extern bool observation_conflict(Node *, grouping_eqop_callback, void *, const char *);
extern void observation_group_keys(PlannerInfo *);
extern void observation_join_filters(PlannerInfo *);
extern bool expression_has_grouping_conflict(""")
    insert("path/allpaths.c",
           "expression_has_grouping_conflict(qual, pushdown_var_grouping_eqop,\n\t\t\t\t\t\t\t\t\t\t\t subquery)",
           'observation_conflict(qual, pushdown_var_grouping_eqop, subquery, "push")')
    insert("plan/planner.c",
           "expression_has_grouping_conflict(clause, having_var_grouping_eqop,\n\t\t\t\t\t\t\t\t\t\t\t &ctx)",
           'observation_conflict(clause, having_var_grouping_eqop, &ctx, "having")')
    insert("plan/planmain.c", '#include "postgres.h"', '#include "postgres.h"\n#include "optimizer/clauses.h"')
    insert("plan/planmain.c", "remove_useless_groupby_columns(root);",
           "remove_useless_groupby_columns(root);\n\tobservation_group_keys(root);")
    insert("plan/planmain.c", "generate_base_implied_equalities(root);",
           "generate_base_implied_equalities(root);\n\tobservation_join_filters(root);")

/* Optional offline probe. It reads a query tree and never mutates it. */
#include "postgres.h"
#include "fmgr.h"
#include "nodes/nodeFuncs.h"
#include "optimizer/optimizer.h"
#include "optimizer/clauses.h"
#include "optimizer/planner.h"
#include "miscadmin.h"
#include "utils/lsyscache.h"
#define observation_conflict probe_observation_conflict
#define observation_group_keys probe_observation_group_keys
#define observation_join_filters probe_observation_join_filters
#include "observations.inc"

PG_MODULE_MAGIC;
static planner_hook_type previous;

static Oid
column_group(Var *v, void *context)
{
    if (!obs_type(v->vartype)) return InvalidOid;
    return lookup_type_cache(v->vartype,TYPECACHE_EQ_OPR)->eq_opr;
}

static Node *
probe_fold_consts(Node *node, void *context)
{
    if (!node) return NULL;
    if (!IsA(node, List) && !IsA(node, CaseWhen) && !IsA(node, SubLink) &&
        !contain_var_clause(node) && !contain_subplans(node))
        return eval_const_expressions(NULL, node);
    return expression_tree_mutator(node, probe_fold_consts, context);
}

static bool
probe_tree(Node *node, void *unused)
{
    if (!node) return false;
    if (IsA(node,Query))
        return query_tree_walker((Query *)node,probe_tree,NULL,0);
    if (IsA(node,OpExpr) || IsA(node,NullTest) || IsA(node,BooleanTest) ||
        IsA(node,CaseExpr) || IsA(node,CoalesceExpr) || IsA(node,NullIfExpr) ||
        IsA(node,BoolExpr) || IsA(node,FuncExpr) || IsA(node,ScalarArrayOpExpr))
    {
        if (exprType(node)==BOOLOID && contain_var_clause(node))
        {
            unsigned int res=0;
            int i,j;
            enum Need ds[4]={D_T,D_F,D_N,D_I};
            ObsWalk s=obs_begin(column_group,NULL);
            Node *folded=probe_fold_consts(node,NULL);
            s.trace=false;
            for (j=0;j<4;j++)
            {
                for (i=0;i<3;i++)
                {
                    s.mode=i;
                    if (obs_expr(folded,ds[j],InvalidOid,&s)) res|=1U<<(3*j+i);
                }
            }
            elog(NOTICE,"ctx %d %d %u",nodeTag(node),exprLocation(node),res);
        }
    }
    return expression_tree_walker(node,probe_tree,NULL);
}

static PlannedStmt *
probe_query(Query *q,const char *sql,int flags,ParamListInfo params)
{
    probe_tree((Node *)q,NULL);
    return previous?previous(q,sql,flags,params):standard_planner(q,sql,flags,params);
}

void
_PG_init(void)
{
    previous=planner_hook;
    planner_hook=probe_query;
}

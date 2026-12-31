/* Local observation gates for PostgreSQL 18.6. Included at end of clauses.c. */
#include "access/transam.h"
#include "access/stratnum.h"
#include "catalog/pg_class.h"
#include "catalog/pg_type_d.h"
#include "optimizer/restrictinfo.h"
#include "optimizer/tlist.h"
#include "optimizer/paths.h"
#include "optimizer/planmain.h"
#include "optimizer/optimizer.h"
#include "parser/parsetree.h"
#include "parser/scansup.h"
#include "utils/builtins.h"
#include "utils/fmgroids.h"
#include "utils/guc.h"
#include "utils/typcache.h"
#include "transfers.h"

typedef struct ObsCaseFrame {
    Node *arg;
    enum Need req_need;
    Oid req_col;
    bool has_col;
    bool col_conflict;
} ObsCaseFrame;

typedef struct ObsWalk {
    grouping_eqop_callback eqop;
    void *context;
    enum Policy mode;
    bool direct;
    bool same_type;
    bool trace;
    int calls;
    int joint;
    const char *why;
    ObsCaseFrame *case_frame;
    bool in_sublink_test;
} ObsWalk;

static ObsWalk
obs_begin(grouping_eqop_callback eqop, void *context)
{
    const char *m = GetConfigOption("congru.mode",true,false);
    const char *t = GetConfigOption("congru.trace",true,false);
    ObsWalk s = {eqop, context, M_OFF, false, false, false, 0, 0, "grammar", NULL, false};

    if (m && !strcmp(m,"full")) s.mode=M_FULL;
    if (m && !strcmp(m,"same")) { s.mode=M_FULL; s.same_type=true; }
    if (m && !strcmp(m,"single")) s.mode=M_SINGLE;
    if (m && !strcmp(m,"uniform")) s.mode=M_UNIFORM;
    if (m && !strcmp(m,"direct")) { s.mode=M_SINGLE; s.direct=true; }
    s.trace = t && !strcmp(t,"on");
    return s;
}

static bool
obs_type(Oid t)
{
    switch (t)
    {
        case BOOLOID: case INT2OID: case INT4OID: case INT8OID: case OIDOID:
        case DATEOID: case TIMESTAMPOID: case TIMESTAMPTZOID:
        case NUMERICOID: case FLOAT4OID: case FLOAT8OID: case INTERVALOID:
        case TEXTOID: case VARCHAROID: case NAMEOID: case UUIDOID: case JSONBOID:
        case INETOID: return true;
        default: return false;
    }
}

static bool
obs_equality(Oid t, Oid eq)
{
    if (!obs_type(t) || !OidIsValid(eq) || eq >= FirstNormalObjectId)
        return false;
    return lookup_type_cache(t,TYPECACHE_EQ_OPR)->eq_opr==eq;
}

static bool
obs_order(Oid t, Oid other, Oid op, bool same_type)
{
    TypeCacheEntry *tc;
    Oid neg;
    if (!obs_type(t) || !obs_type(other) ||
        op >= FirstNormalObjectId || !OidIsValid(op)) return false;
    tc = lookup_type_cache(t,TYPECACHE_BTREE_OPFAMILY|TYPECACHE_EQ_OPR);
    if (!OidIsValid(tc->btree_opf) || tc->btree_opf >= FirstNormalObjectId) return false;
    if (t!=other &&
        (same_type || lookup_type_cache(other,TYPECACHE_BTREE_OPFAMILY)->btree_opf!=tc->btree_opf))
        return false;
    if (get_op_opfamily_strategy(op,tc->btree_opf)!=0) return true;
    neg=get_negator(op);
    return OidIsValid(neg) && neg<FirstNormalObjectId &&
           get_op_opfamily_strategy(neg,tc->btree_opf)==BTEqualStrategyNumber;
}

static bool
obs_eq_op(Oid t, Oid other, Oid op, bool same_type)
{
    TypeCacheEntry *tc;
    if (!obs_type(t) || !obs_type(other) ||
        op >= FirstNormalObjectId || !OidIsValid(op)) return false;
    tc = lookup_type_cache(t,TYPECACHE_BTREE_OPFAMILY|TYPECACHE_EQ_OPR);
    if (!OidIsValid(tc->btree_opf) || tc->btree_opf >= FirstNormalObjectId) return false;
    if (t!=other &&
        (same_type || lookup_type_cache(other,TYPECACHE_BTREE_OPFAMILY)->btree_opf!=tc->btree_opf))
        return false;
    return get_op_opfamily_strategy(op,tc->btree_opf)==BTEqualStrategyNumber;
}

static bool
obs_image(Oid t, Oid c)
{
    switch(t)
    {
        case TEXTOID: case VARCHAROID: case NAMEOID:
            return OidIsValid(c) && get_collation_isdeterministic(c);
        case NUMERICOID: case FLOAT4OID: case FLOAT8OID: case JSONBOID:
        case INTERVALOID: return false;
        default: return obs_type(t);
    }
}

static bool
obs_nonneg_int4_const(Node *n)
{
    Const *c;
    if (!IsA(n, Const)) return false;
    c = (Const *)n;
    if (c->constisnull) return true;
    return c->consttype == INT4OID && DatumGetInt32(c->constvalue) >= 0;
}

static bool
obs_like_pattern_safe(Node *pat)
{
    Const *c;
    text *t;
    const char *p;
    int len, bs = 0;
    if (IsA(pat, RelabelType))
    {
        RelabelType *r = (RelabelType *)pat;
        Oid rt = exprType((Node *)r->arg);
        if (rt == TEXTOID || rt == VARCHAROID)
            pat = (Node *)r->arg;
    }
    if (!IsA(pat, Const)) return false;
    c = (Const *)pat;
    if (c->constisnull) return true;
    if (c->consttype != TEXTOID && c->consttype != VARCHAROID) return false;
    t = DatumGetTextPP(c->constvalue);
    p = VARDATA_ANY(t);
    len = VARSIZE_ANY_EXHDR(t);
    while (len > 0 && p[len - 1] == '\\')
    {
        bs++;
        len--;
    }
    return (bs % 2) == 0;
}

static bool
obs_extract_unit_safe(Node *unit, Oid argtype)
{
    Const *c;
    text *t;
    char *u;
    bool ok = false;
    if (!IsA(unit, Const)) return false;
    c = (Const *)unit;
    if (c->constisnull || c->consttype != TEXTOID) return false;
    t = DatumGetTextPP(c->constvalue);
    u = downcase_truncate_identifier(VARDATA_ANY(t), VARSIZE_ANY_EXHDR(t), false);
    if (!strcmp(u, "year") || !strcmp(u, "month") || !strcmp(u, "day") ||
        !strcmp(u, "quarter") || !strcmp(u, "week") || !strcmp(u, "dow") ||
        !strcmp(u, "isodow") || !strcmp(u, "doy") || !strcmp(u, "decade") ||
        !strcmp(u, "century") || !strcmp(u, "millennium") ||
        !strcmp(u, "julian") || !strcmp(u, "isoyear") || !strcmp(u, "epoch"))
        ok = true;
    else if ((argtype == TIMESTAMPOID || argtype == TIMESTAMPTZOID) &&
             (!strcmp(u, "hour") || !strcmp(u, "minute") || !strcmp(u, "second") ||
              !strcmp(u, "milliseconds") || !strcmp(u, "microseconds")))
        ok = true;
    pfree(u);
    return ok;
}

static bool obs_expr(Node *e, enum Need d, Oid col, ObsWalk *s);

/* The direct control evaluates Boolean tables exactly and supplies a
 * comparison with an explicit complete-result fact. No other family
 * gets an extra fact. */
static const unsigned char *
obs_args(enum Prim p, enum Need d, ObsWalk *s)
{
    int mode=s->mode;
    const unsigned char *a;
    if (s->direct && (p<=P_CMP || p==P_ISNULL))
        mode=M_FULL;
    a=compiled[p][mode][d];
    s->calls++;
    if (memcmp(compiled[p][M_SINGLE][d],compiled[p][M_FULL][d],3)!=0)
        s->joint++;
    return a;
}

static bool
obs_coalesce(CoalesceExpr *x, ListCell *lc, enum Prim p, enum Need d, Oid rcol, ObsWalk *s)
{
    const unsigned char *a;
    ListCell *next=lnext(x->args,lc);
    if (!next)
        return obs_expr(lfirst(lc),d,rcol,s);
    a=obs_args(p,d,s);
    return obs_expr(lfirst(lc),a[0],rcol,s) &&
           obs_coalesce(x,next,p,a[1],rcol,s);
}

static enum Need
obs_need_meet(bool is_bool, enum Need a, enum Need b)
{
    if (a==D_A) return b;
    if (b==D_A) return a;
    if (a==b) return a;
    if (!is_bool && ((a==D_N && b==D_G) || (a==D_G && b==D_N)))
        return D_G;
    return D_I;
}

static bool
obs_case(CaseExpr *x, ListCell *lc, enum Prim p, enum Need d, Oid rcol,
         ObsCaseFrame *frame, ObsWalk *s)
{
    const unsigned char *a;
    CaseWhen *w;
    bool ok;
    if (!lc)
        return x->defresult ? obs_expr((Node *)x->defresult,d,rcol,s) : true;
    w=lfirst_node(CaseWhen,lc);
    a=obs_args(p,d,s);
    if (frame)
    {
        ObsCaseFrame *saved=s->case_frame;
        s->case_frame=frame;
        ok=obs_expr((Node *)w->expr,a[0],InvalidOid,s);
        s->case_frame=saved;
    }
    else
        ok=obs_expr((Node *)w->expr,a[0],InvalidOid,s);
    return ok &&
           obs_expr((Node *)w->result,a[1],rcol,s) &&
           obs_case(x,lnext(x->args,lc),p,a[2],rcol,frame,s);
}

static bool
obs_expr(Node *e, enum Need d, Oid col, ObsWalk *s)
{
    const unsigned char *a;
    ListCell *lc;
    check_stack_depth();
    if (!e) return false;
    switch (nodeTag(e))
    {
        case T_Const:
            return true;
        case T_Param:
        {
            Param *p=(Param *)e;
            return s->in_sublink_test && p->paramkind==PARAM_SUBLINK && obs_type(p->paramtype);
        }
        case T_SubLink:
        {
            SubLink *sl=(SubLink *)e;
            if (!sl->subselect ||
                contain_vars_of_level(sl->subselect, 1) ||
                contain_volatile_functions(sl->subselect))
                return false;
            if (sl->subLinkType==EXPR_SUBLINK && !sl->testexpr)
                return obs_type(exprType(e));
            if ((sl->subLinkType==ANY_SUBLINK || sl->subLinkType==ALL_SUBLINK) &&
                sl->testexpr!=NULL)
            {
                const unsigned char *oa=obs_args(sl->subLinkType==ANY_SUBLINK?P_OR:P_AND,d,s);
                bool saved=s->in_sublink_test;
                bool ok;
                s->in_sublink_test=true;
                ok=obs_expr(sl->testexpr,oa[0],InvalidOid,s);
                s->in_sublink_test=saved;
                return ok;
            }
            return false;
        }
        case T_Var:
        {
            Var *v=(Var *)e;
            Oid eq;
            if (v->varlevelsup!=0 || v->varattno<=0) return false;
            eq=s->eqop(v,s->context);
            if (!obs_equality(v->vartype,eq)) { s->why="type"; return false; }
            if (d==D_N || d==D_A) return true;
            if (d==D_G)
            {
                if (v->varcollid==col) return true;
                s->why="collation";
                return false;
            }
            if (obs_image(v->vartype,v->varcollid)) return true;
            s->why="image";
            return false;
        }
        case T_RelabelType:
        {
            RelabelType *r=(RelabelType *)e;
            Oid t=exprType((Node *)r->arg);
            if (t!=r->resulttype && !(t==VARCHAROID && r->resulttype==TEXTOID))
                return false;
            return obs_expr((Node *)r->arg,d,col,s);
        }
        case T_NullTest:
        {
            NullTest *x=(NullTest *)e;
            if (x->argisrow || !obs_type(exprType((Node *)x->arg))) return false;
            if (x->nulltesttype==IS_NOT_NULL && (d==D_T || d==D_F)) d=(d==D_T?D_F:D_T);
            a=obs_args(P_ISNULL,d,s);
            return obs_expr((Node *)x->arg,a[0],InvalidOid,s);
        }
        case T_BooleanTest:
        {
            BooleanTest *x=(BooleanTest *)e;
            enum Prim p;
            switch (x->booltesttype)
            {
                case IS_TRUE: p=P_IS_TRUE; break;
                case IS_NOT_TRUE: p=P_IS_NOT_TRUE; break;
                case IS_FALSE: p=P_IS_FALSE; break;
                case IS_NOT_FALSE: p=P_IS_NOT_FALSE; break;
                case IS_UNKNOWN: p=P_IS_UNKNOWN; break;
                case IS_NOT_UNKNOWN: p=P_IS_NOT_UNKNOWN; break;
                default: return false;
            }
            a=obs_args(p,d,s);
            return obs_expr((Node *)x->arg,a[0],InvalidOid,s);
        }
        case T_BoolExpr:
        {
            BoolExpr *x=(BoolExpr *)e;
            a=obs_args(x->boolop==NOT_EXPR?P_NOT:(x->boolop==AND_EXPR?P_AND:P_OR),d,s);
            foreach(lc,x->args)
                if (!obs_expr(lfirst(lc),a[0],InvalidOid,s)) return false;
            return true;
        }
        case T_CoalesceExpr:
        {
            CoalesceExpr *x=(CoalesceExpr *)e;
            enum Prim p;
            Oid rcol;
            if (!obs_type(x->coalescetype) || list_length(x->args)<1) return false;
            p=(x->coalescetype==BOOLOID)?P_COALESCE:P_SCOALESCE;
            rcol=(x->coalescetype==BOOLOID)?InvalidOid:col;
            return obs_coalesce(x,list_head(x->args),p,d,rcol,s);
        }
        case T_CaseExpr:
        {
            CaseExpr *x=(CaseExpr *)e;
            enum Prim p;
            Oid rcol;
            if (!obs_type(x->casetype) || list_length(x->args)<1) return false;
            p=(x->casetype==BOOLOID)?P_BOOLCASE:P_SCASE;
            rcol=(x->casetype==BOOLOID)?InvalidOid:col;
            if (x->arg)
            {
                ObsCaseFrame frame = { (Node *)x->arg, D_A, InvalidOid, false, false };
                if (!obs_case(x,list_head(x->args),p,d,rcol,&frame,s))
                    return false;
                if (frame.req_need==D_G && frame.col_conflict)
                {
                    if (IsA(frame.arg,Const)) return true;
                    s->why="collation";
                    return false;
                }
                return obs_expr(frame.arg,frame.req_need,
                                frame.req_need==D_G?frame.req_col:InvalidOid,s);
            }
            return obs_case(x,list_head(x->args),p,d,rcol,NULL,s);
        }
        case T_CaseTestExpr:
        {
            CaseTestExpr *ct=(CaseTestExpr *)e;
            ObsCaseFrame *f=s->case_frame;
            if (!f || !f->arg || ct->typeId!=exprType(f->arg) ||
                ct->collation!=exprCollation(f->arg)) return false;
            f->req_need=obs_need_meet(exprType(f->arg)==BOOLOID,f->req_need,d);
            if (d==D_G)
            {
                if (!f->has_col)
                {
                    f->has_col=true;
                    f->req_col=col;
                }
                else if (f->req_col!=col)
                    f->col_conflict=true;
            }
            return true;
        }
        case T_NullIfExpr:
        {
            NullIfExpr *x=(NullIfExpr *)e;
            Oid t0, t1;
            if (list_length(x->args)!=2 || x->opretset || !obs_type(x->opresulttype))
                return false;
            t0=exprType(linitial(x->args));
            t1=exprType(lsecond(x->args));
            if (t0!=x->opresulttype || !obs_eq_op(t0,t1,x->opno,s->same_type) ||
                (OidIsValid(x->opfuncid) && x->opfuncid!=get_opcode(x->opno)))
                return false;
            if (d==D_G && col!=x->inputcollid)
            {
                s->why="collation";
                return false;
            }
            a=obs_args(P_NULLIF,d,s);
            return obs_expr(linitial(x->args),a[0],x->inputcollid,s) &&
                   obs_expr(lsecond(x->args),a[1],x->inputcollid,s);
        }
        case T_ScalarArrayOpExpr:
        {
            ScalarArrayOpExpr *x=(ScalarArrayOpExpr *)e;
            Node *lhs, *rhs;
            Oid t1, t2;
            const unsigned char *oa;
            if (list_length(x->args)!=2) return false;
            lhs=linitial(x->args);
            rhs=lsecond(x->args);
            t1=exprType(lhs);
            t2=get_element_type(exprType(rhs));
            if (IsA(rhs,RelabelType))
            {
                RelabelType *r=(RelabelType *)rhs;
                Oid rt=get_element_type(exprType((Node *)r->arg));
                if (OidIsValid(rt) && (rt==t2 || (rt==VARCHAROID && t2==TEXTOID)))
                    rhs=(Node *)r->arg;
            }
            if (!OidIsValid(t2) || !obs_order(t1,t2,x->opno,s->same_type) ||
                (OidIsValid(x->opfuncid) && x->opfuncid!=get_opcode(x->opno)))
                return false;
            if (!IsA(rhs,Const))
            {
                ArrayExpr *arr;
                if (!IsA(rhs,ArrayExpr)) return false;
                arr=(ArrayExpr *)rhs;
                if (arr->multidims) return false;
                foreach(lc,arr->elements)
                {
                    Oid et=exprType(lfirst(lc));
                    if (et!=t2 && !(et==VARCHAROID && t2==TEXTOID)) return false;
                }
            }
            oa=obs_args(x->useOr?P_OR:P_AND,d,s);
            a=obs_args(P_CMP,oa[0],s);
            if (!obs_expr(lhs,a[0],x->inputcollid,s)) return false;
            if (IsA(rhs,ArrayExpr))
            {
                ArrayExpr *arr=(ArrayExpr *)rhs;
                foreach(lc,arr->elements)
                    if (!obs_expr(lfirst(lc),a[1],x->inputcollid,s)) return false;
            }
            return true;
        }
        case T_FuncExpr:
        {
            FuncExpr *x=(FuncExpr *)e;
            int nargs;
            enum Prim p;
            if (x->funcretset) return false;
            nargs=list_length(x->args);
            if (nargs==1)
            {
                switch (x->funcid)
                {
                    case F_NUMERIC_ABS: case F_ABS_NUMERIC:
                    case F_FLOAT8ABS: case F_ABS_FLOAT8:
                    case F_NUMERIC_UMINUS: case F_NUMERIC_UPLUS:
                    case F_FLOAT8UM: case F_FLOAT4UM:
                    case F_CEIL_FLOAT8: case F_CEILING_FLOAT8:
                    case F_FLOOR_FLOAT8: case F_TRUNC_FLOAT8:
                    case F_JUSTIFY_DAYS: case F_JUSTIFY_HOURS: case F_JUSTIFY_INTERVAL:
                        p=P_ABS; break;
                    case F_SIGN_NUMERIC: case F_CEIL_NUMERIC: case F_CEILING_NUMERIC:
                    case F_FLOOR_NUMERIC: case F_TRUNC_NUMERIC: case F_ROUND_NUMERIC:
                    case F_TRIM_SCALE: case F_SIGN_FLOAT8: case F_JSONB_TYPEOF:
                    case F_NUMERIC_INT2: case F_NUMERIC_INT4: case F_NUMERIC_INT8:
                    case F_FLOAT8_INT2: case F_FLOAT8_INT4: case F_FLOAT8_INT8:
                    case F_INT4_INT2: case F_INT8_INT2: case F_INT8_INT4:
                    case F_TEXT_INET: case F_HOST: case F_ABBREV_INET:
                    case F_FAMILY: case F_MASKLEN:
                        p=P_CANON; break;
                    case F_MIN_SCALE:
                        p=P_MINSCALE; break;
                    case F_SCALE:
                        p=P_SCALE; break;
                    case F_LENGTH_TEXT: case F_CHAR_LENGTH_TEXT: case F_CHARACTER_LENGTH_TEXT:
                    case F_TEXTLEN: case F_OCTET_LENGTH_TEXT: case F_BIT_LENGTH_TEXT:
                    case F_LOWER_TEXT: case F_UPPER_TEXT: case F_INITCAP:
                    case F_BTRIM_TEXT: case F_LTRIM_TEXT: case F_RTRIM_TEXT:
                    case F_REVERSE_TEXT: case F_MD5_TEXT: case F_JSONB_PRETTY:
                        p=P_LENGTH; break;
                    case F_ISFINITE_INTERVAL: case F_ISFINITE_DATE:
                    case F_ISFINITE_TIMESTAMP: case F_ISFINITE_TIMESTAMPTZ:
                        p=P_ISFINITE; break;
                    default:
                        return false;
                }
                a=obs_args(p,d,s);
                return obs_expr(linitial(x->args),a[0],InvalidOid,s);
            }
            if (nargs==2)
            {
                Node *arg1=linitial(x->args), *arg2=lsecond(x->args);
                switch (x->funcid)
                {
                    case F_EXTRACT_TEXT_DATE:
                    case F_EXTRACT_TEXT_TIMESTAMP:
                    case F_EXTRACT_TEXT_TIMESTAMPTZ:
                        if (!obs_extract_unit_safe(arg1, exprType(arg2))) return false;
                        a=obs_args(P_MINSCALE,d,s);
                        return obs_expr(arg2,a[0],InvalidOid,s);
                    case F_ROUND_NUMERIC_INT4:
                    case F_TRUNC_NUMERIC_INT4:
                        p=P_BIN_CANON; break;
                    case F_BTRIM_TEXT_TEXT: case F_LTRIM_TEXT_TEXT: case F_RTRIM_TEXT_TEXT:
                    case F_SUBSTR_TEXT_INT4: case F_SUBSTRING_TEXT_INT4:
                    case F_LEFT: case F_STRPOS:
                        p=P_BIN_N; break;
                    case F_JSONB_CONTAINS: case F_JSONB_CONTAINED:
                        p=P_CMP; break;
                    case F_JSONB_EXISTS:
                        p=P_PRED_GI; break;
                    case F_STARTS_WITH:
                        if (!OidIsValid(x->inputcollid) ||
                            !get_collation_isdeterministic(x->inputcollid))
                            return false;
                        p=P_PRED_N; break;
                    case F_TEXTLIKE: case F_LIKE_TEXT_TEXT:
                        if (!obs_like_pattern_safe(arg2)) return false;
                        p=P_PRED_N; break;
                    case F_TEXTNLIKE: case F_NOTLIKE_TEXT_TEXT:
                        if (!obs_like_pattern_safe(arg2)) return false;
                        if (d==D_T || d==D_F) d=(d==D_T?D_F:D_T);
                        p=P_PRED_N; break;
                    default:
                        return false;
                }
                a=obs_args(p,d,s);
                return obs_expr(arg1,a[0],InvalidOid,s) &&
                       obs_expr(arg2,a[1],InvalidOid,s);
            }
            if (nargs==3)
            {
                if ((x->funcid==F_SUBSTR_TEXT_INT4_INT4 ||
                     x->funcid==F_SUBSTRING_TEXT_INT4_INT4) &&
                    obs_nonneg_int4_const(lthird(x->args)))
                {
                    a=obs_args(P_TRI_N,d,s);
                    return obs_expr(linitial(x->args),a[0],InvalidOid,s) &&
                           obs_expr(lsecond(x->args),a[1],InvalidOid,s) &&
                           obs_expr(lthird(x->args),a[2],InvalidOid,s);
                }
                return false;
            }
            return false;
        }
        case T_OpExpr:
        {
            OpExpr *x=(OpExpr *)e;
            Oid funcid;
            int nargs;
            if (x->opretset || x->opno>=FirstNormalObjectId) return false;
            funcid=get_opcode(x->opno);
            if (!OidIsValid(funcid) || (OidIsValid(x->opfuncid) && x->opfuncid!=funcid))
                return false;
            nargs=list_length(x->args);
            if (nargs==1)
            {
                switch (funcid)
                {
                    case F_NUMERIC_UMINUS: case F_NUMERIC_UPLUS:
                    case F_FLOAT8UM: case F_FLOAT4UM:
                        a=obs_args(P_ABS,d,s);
                        return obs_expr(linitial(x->args),a[0],InvalidOid,s);
                    default:
                        return false;
                }
            }
            if (nargs!=2) return false;
            if (x->opresulttype==BOOLOID)
            {
                Oid t=exprType(linitial(x->args));
                if (obs_order(t,exprType(lsecond(x->args)),x->opno,s->same_type))
                {
                    a=obs_args(P_CMP,d,s);
                    return obs_expr(linitial(x->args),a[0],x->inputcollid,s) &&
                           obs_expr(lsecond(x->args),a[1],x->inputcollid,s);
                }
                if (funcid==F_JSONB_CONTAINS || funcid==F_JSONB_CONTAINED)
                {
                    a=obs_args(P_CMP,d,s);
                    return obs_expr(linitial(x->args),a[0],InvalidOid,s) &&
                           obs_expr(lsecond(x->args),a[1],InvalidOid,s);
                }
                if (funcid==F_JSONB_EXISTS)
                {
                    a=obs_args(P_PRED_GI,d,s);
                    return obs_expr(linitial(x->args),a[0],InvalidOid,s) &&
                           obs_expr(lsecond(x->args),a[1],InvalidOid,s);
                }
                if (funcid==F_TEXTLIKE || funcid==F_TEXTNLIKE)
                {
                    enum Need ld=d;
                    if (!obs_like_pattern_safe(lsecond(x->args))) return false;
                    if (funcid==F_TEXTNLIKE && (ld==D_T || ld==D_F))
                        ld=(ld==D_T?D_F:D_T);
                    a=obs_args(P_PRED_N,ld,s);
                    return obs_expr(linitial(x->args),a[0],InvalidOid,s) &&
                           obs_expr(lsecond(x->args),a[1],InvalidOid,s);
                }
                return false;
            }
            switch (funcid)
            {
                case F_INT2PL: case F_INT2MI: case F_INT2MUL:
                case F_INT4PL: case F_INT4MI: case F_INT4MUL:
                case F_INT8PL: case F_INT8MI: case F_INT8MUL:
                case F_INT24PL: case F_INT24MI: case F_INT24MUL:
                case F_INT42PL: case F_INT42MI: case F_INT42MUL:
                case F_INT28PL: case F_INT28MI: case F_INT28MUL:
                case F_INT82PL: case F_INT82MI: case F_INT82MUL:
                case F_INT48PL: case F_INT48MI: case F_INT48MUL:
                case F_INT84PL: case F_INT84MI: case F_INT84MUL:
                case F_NUMERIC_ADD: case F_NUMERIC_SUB: case F_NUMERIC_MUL:
                case F_FLOAT4PL: case F_FLOAT4MI: case F_FLOAT4MUL:
                case F_FLOAT8PL: case F_FLOAT8MI: case F_FLOAT8MUL:
                case F_FLOAT48PL: case F_FLOAT48MI: case F_FLOAT48MUL:
                case F_FLOAT84PL: case F_FLOAT84MI: case F_FLOAT84MUL:
                case F_DATE_PLI: case F_DATE_MII:
                    a=obs_args(P_BIN_G,d,s);
                    return obs_expr(linitial(x->args),a[0],InvalidOid,s) &&
                           obs_expr(lsecond(x->args),a[1],InvalidOid,s);
                case F_DATE_PL_INTERVAL: case F_DATE_MI_INTERVAL:
                    a=obs_args(P_BIN_GI,d,s);
                    return obs_expr(linitial(x->args),a[0],InvalidOid,s) &&
                           obs_expr(lsecond(x->args),a[1],InvalidOid,s);
                default:
                    return false;
            }
        }
        default: return false;
    }
}

static bool
obs_check(Node *expr, enum Need d, Oid col, ObsWalk *s, const char *site)
{
    bool ok;
    s->calls=s->joint=0;
    s->why="grammar";
    ok=obs_expr(expr,d,col,s);
    if (s->trace)
        elog(NOTICE,"obs %s %d %d %d %s",site,(int)ok,s->calls,s->joint,ok?"ok":s->why);
    return ok;
}

bool
observation_conflict(Node *e, grouping_eqop_callback cb, void *arg, const char *site)
{
    ObsWalk s=obs_begin(cb,arg);
    bool conflict=expression_has_grouping_conflict(e,cb,arg);
    if (s.mode==M_OFF) return conflict;
    if (s.trace) elog(NOTICE,"obs source %d 0 0 %s",(int)!conflict,site);
    return !obs_check(e,D_T,InvalidOid,&s,site);
}

static Oid
obs_retained(Var *v, void *arg)
{
    PlannerInfo *root=(PlannerInfo *)arg;
    ListCell *lc;
    foreach(lc,root->processed_groupClause)
    {
        SortGroupClause *g=lfirst_node(SortGroupClause,lc);
        Node *e=get_sortgroupclause_expr(g,root->processed_tlist);
        if (IsA(e,Var) && equal(e,v)) return g->eqop;
    }
    return InvalidOid;
}

void
observation_group_keys(PlannerInfo *root)
{
    ListCell *lc;
    List *out=NIL;
    ObsWalk s=obs_begin(obs_retained,root);
    if (s.mode==M_OFF || root->parse->groupingSets ||
        list_length(root->processed_groupClause)<2) return;
    foreach(lc,root->processed_groupClause)
    {
        SortGroupClause *g=lfirst_node(SortGroupClause,lc);
        Node *e=get_sortgroupclause_expr(g,root->processed_tlist);
        if (!IsA(e,Var) && contain_var_clause(e) &&
            obs_equality(exprType(e),g->eqop) &&
            obs_check(e,D_G,exprCollation(e),&s,"key")) continue;
        out=lappend(out,g);
    }
    root->processed_groupClause=out;
}

typedef struct ObsCopy {
    Var *src;
    Var *dst;
    Oid eq;
} ObsCopy;

static Oid
obs_source(Var *v, void *context)
{
    ObsCopy *p=(ObsCopy *)context;
    return equal(v,p->src)?p->eq:InvalidOid;
}

static Node *
obs_replace(Node *e, void *context)
{
    ObsCopy *p=(ObsCopy *)context;
    if (e==NULL) return NULL;
    if (IsA(e,Var) && equal(e,p->src)) return (Node *)copyObject(p->dst);
    return expression_tree_mutator(e,obs_replace,context);
}

static void
obs_copy_filter(PlannerInfo *root, Var *src, Var *dst, Oid eq, int limit)
{
    ObsCopy pair={src,dst,eq};
    ObsWalk s=obs_begin(obs_source,&pair);
    RelOptInfo *l=root->simple_rel_array[src->varno];
    RelOptInfo *r=root->simple_rel_array[dst->varno];
    ListCell *lc;
    if (!l || !r || l->reloptkind!=RELOPT_BASEREL || r->reloptkind!=RELOPT_BASEREL ||
        l->rtekind!=RTE_RELATION || r->rtekind!=RTE_RELATION ||
        planner_rt_fetch(src->varno,root)->relkind!=RELKIND_RELATION ||
        planner_rt_fetch(dst->varno,root)->relkind!=RELKIND_RELATION) return;
    foreach(lc,l->baserestrictinfo)
    {
        RestrictInfo *ri=lfirst_node(RestrictInfo,lc);
        ListCell *j;
        Expr *clone;
        bool dup=false;
        if (ri->rinfo_serial>limit || ri->security_level || ri->pseudoconstant ||
            !contain_var_clause((Node *)ri->clause) ||
            !obs_check((Node *)ri->clause,D_T,InvalidOid,&s,"copy")) continue;
        clone=(Expr *)obs_replace((Node *)ri->clause,&pair);
        foreach(j,r->baserestrictinfo)
        {
            RestrictInfo *other=lfirst_node(RestrictInfo,j);
            if (equal(other->clause,clone)) {dup=true;break;}
        }
        if (!dup)
        {
            RestrictInfo *copy=make_simple_restrictinfo(root,clone);
            distribute_restrictinfo_to_rels(root,copy);
            if (s.trace) elog(NOTICE,"obs added 1 0 0 copy");
        }
    }
}

/* Only explicit inner-join equalities. No equality inferred from an
 * outer join, copied condition or equivalence-class transitivity. */
void
observation_join_filters(PlannerInfo *root)
{
    ListCell *lc;
    int limit=root->last_rinfo_serial;
    ObsWalk s=obs_begin(NULL,NULL);
    if (s.mode==M_OFF || root->parse->commandType!=CMD_SELECT ||
        root->parse->hasRowSecurity || root->join_info_list ||
        root->hasLateralRTEs || root->hasPseudoConstantQuals ||
        root->qual_security_level>0 || root->parse->rowMarks) return;
    foreach(lc,root->eq_classes)
    {
        EquivalenceClass *ec=lfirst_node(EquivalenceClass,lc);
        ListCell *j;
        if (ec->ec_has_const || ec->ec_broken || ec->ec_has_volatile) continue;
        foreach(j,ec->ec_sources)
        {
            RestrictInfo *ri=lfirst_node(RestrictInfo,j);
            OpExpr *op;
            Var *a, *b;
            if (ri->security_level || !IsA(ri->clause,OpExpr)) continue;
            op=(OpExpr *)ri->clause;
            if (list_length(op->args)!=2 || !IsA(linitial(op->args),Var) ||
                !IsA(lsecond(op->args),Var)) continue;
            a=linitial_node(Var,op->args);
            b=lsecond_node(Var,op->args);
            if (a->varno==b->varno || a->varattno<=0 || b->varattno<=0 ||
                a->varlevelsup || b->varlevelsup || a->varnullingrels || b->varnullingrels ||
                a->vartype!=b->vartype || a->varcollid!=b->varcollid ||
                op->inputcollid!=a->varcollid || !obs_equality(a->vartype,op->opno)) continue;
            obs_copy_filter(root,a,b,op->opno,limit);
            obs_copy_filter(root,b,a,op->opno,limit);
        }
    }
}

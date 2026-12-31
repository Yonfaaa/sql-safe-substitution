/* Derived by experiments.inference.compile. */
enum Need { D_I, D_G, D_T, D_F, D_N, D_A };
enum Prim { P_AND, P_OR, P_NOT, P_BOOLCASE, P_COALESCE, P_IS_TRUE, P_IS_NOT_TRUE, P_IS_FALSE, P_IS_NOT_FALSE, P_IS_UNKNOWN, P_IS_NOT_UNKNOWN, P_CMP, P_ISNULL, P_NULLIF, P_SCOALESCE, P_SCASE, P_ABS, P_LENGTH, P_SCALE, P_CANON, P_MINSCALE, P_BIN_G, P_BIN_CANON, P_BIN_GI, P_BIN_N, P_TRI_N, P_ISFINITE, P_PRED_GI, P_PRED_N };
enum Policy { M_FULL, M_SINGLE, M_UNIFORM, M_OFF };
static const unsigned char compiled[][3][6][3] = {
	{ /* AND */
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_T, D_T}, /* T */
			{D_F, D_F}, /* F */
			{D_I, D_I}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_T, D_T}, /* T */
			{D_F, D_F}, /* F */
			{D_I, D_I}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_I, D_I}, /* T */
			{D_I, D_I}, /* F */
			{D_I, D_I}, /* N */
			{D_A, D_A}, /* A */
		},
	},
	{ /* OR */
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_T, D_T}, /* T */
			{D_F, D_F}, /* F */
			{D_I, D_I}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_T, D_T}, /* T */
			{D_F, D_F}, /* F */
			{D_I, D_I}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_I, D_I}, /* T */
			{D_I, D_I}, /* F */
			{D_I, D_I}, /* N */
			{D_A, D_A}, /* A */
		},
	},
	{ /* NOT */
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_F}, /* T */
			{D_T}, /* F */
			{D_N}, /* N */
			{D_A}, /* A */
		},
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_F}, /* T */
			{D_T}, /* F */
			{D_N}, /* N */
			{D_A}, /* A */
		},
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_I}, /* T */
			{D_I}, /* F */
			{D_I}, /* N */
			{D_A}, /* A */
		},
	},
	{ /* BOOLCASE */
		{
			{D_T, D_I, D_I}, /* I */
			{D_T, D_I, D_I}, /* G */
			{D_T, D_T, D_T}, /* T */
			{D_T, D_F, D_F}, /* F */
			{D_T, D_N, D_N}, /* N */
			{D_A, D_A, D_A}, /* A */
		},
		{
			{D_I, D_I, D_I}, /* I */
			{D_I, D_I, D_I}, /* G */
			{D_T, D_T, D_T}, /* T */
			{D_T, D_F, D_F}, /* F */
			{D_T, D_N, D_N}, /* N */
			{D_A, D_A, D_A}, /* A */
		},
		{
			{D_T, D_I, D_I}, /* I */
			{D_T, D_I, D_I}, /* G */
			{D_T, D_I, D_I}, /* T */
			{D_T, D_I, D_I}, /* F */
			{D_T, D_I, D_I}, /* N */
			{D_A, D_A, D_A}, /* A */
		},
	},
	{ /* COALESCE */
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_I, D_T}, /* T */
			{D_I, D_F}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_I, D_T}, /* T */
			{D_I, D_F}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_I, D_I}, /* T */
			{D_I, D_I}, /* F */
			{D_I, D_I}, /* N */
			{D_A, D_A}, /* A */
		},
	},
	{ /* IS_TRUE */
		{
			{D_T}, /* I */
			{D_T}, /* G */
			{D_T}, /* T */
			{D_T}, /* F */
			{D_A}, /* N */
			{D_A}, /* A */
		},
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_T}, /* T */
			{D_T}, /* F */
			{D_A}, /* N */
			{D_A}, /* A */
		},
		{
			{D_T}, /* I */
			{D_T}, /* G */
			{D_T}, /* T */
			{D_T}, /* F */
			{D_T}, /* N */
			{D_A}, /* A */
		},
	},
	{ /* IS_NOT_TRUE */
		{
			{D_T}, /* I */
			{D_T}, /* G */
			{D_T}, /* T */
			{D_T}, /* F */
			{D_A}, /* N */
			{D_A}, /* A */
		},
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_T}, /* T */
			{D_T}, /* F */
			{D_A}, /* N */
			{D_A}, /* A */
		},
		{
			{D_T}, /* I */
			{D_T}, /* G */
			{D_T}, /* T */
			{D_T}, /* F */
			{D_T}, /* N */
			{D_A}, /* A */
		},
	},
	{ /* IS_FALSE */
		{
			{D_F}, /* I */
			{D_F}, /* G */
			{D_F}, /* T */
			{D_F}, /* F */
			{D_A}, /* N */
			{D_A}, /* A */
		},
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_F}, /* T */
			{D_F}, /* F */
			{D_A}, /* N */
			{D_A}, /* A */
		},
		{
			{D_F}, /* I */
			{D_F}, /* G */
			{D_F}, /* T */
			{D_F}, /* F */
			{D_F}, /* N */
			{D_A}, /* A */
		},
	},
	{ /* IS_NOT_FALSE */
		{
			{D_F}, /* I */
			{D_F}, /* G */
			{D_F}, /* T */
			{D_F}, /* F */
			{D_A}, /* N */
			{D_A}, /* A */
		},
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_F}, /* T */
			{D_F}, /* F */
			{D_A}, /* N */
			{D_A}, /* A */
		},
		{
			{D_F}, /* I */
			{D_F}, /* G */
			{D_F}, /* T */
			{D_F}, /* F */
			{D_F}, /* N */
			{D_A}, /* A */
		},
	},
	{ /* IS_UNKNOWN */
		{
			{D_N}, /* I */
			{D_N}, /* G */
			{D_N}, /* T */
			{D_N}, /* F */
			{D_A}, /* N */
			{D_A}, /* A */
		},
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_N}, /* T */
			{D_N}, /* F */
			{D_A}, /* N */
			{D_A}, /* A */
		},
		{
			{D_N}, /* I */
			{D_N}, /* G */
			{D_N}, /* T */
			{D_N}, /* F */
			{D_N}, /* N */
			{D_A}, /* A */
		},
	},
	{ /* IS_NOT_UNKNOWN */
		{
			{D_N}, /* I */
			{D_N}, /* G */
			{D_N}, /* T */
			{D_N}, /* F */
			{D_A}, /* N */
			{D_A}, /* A */
		},
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_N}, /* T */
			{D_N}, /* F */
			{D_A}, /* N */
			{D_A}, /* A */
		},
		{
			{D_N}, /* I */
			{D_N}, /* G */
			{D_N}, /* T */
			{D_N}, /* F */
			{D_N}, /* N */
			{D_A}, /* A */
		},
	},
	{ /* CMP */
		{
			{D_G, D_G}, /* I */
			{D_G, D_G}, /* G */
			{D_G, D_G}, /* T */
			{D_G, D_G}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_G, D_G}, /* T */
			{D_I, D_I}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_G, D_G}, /* I */
			{D_G, D_G}, /* G */
			{D_G, D_G}, /* T */
			{D_G, D_G}, /* F */
			{D_G, D_G}, /* N */
			{D_A, D_A}, /* A */
		},
	},
	{ /* ISNULL */
		{
			{D_N}, /* I */
			{D_N}, /* G */
			{D_N}, /* T */
			{D_N}, /* F */
			{D_A}, /* N */
			{D_A}, /* A */
		},
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_N}, /* T */
			{D_I}, /* F */
			{D_A}, /* N */
			{D_A}, /* A */
		},
		{
			{D_N}, /* I */
			{D_N}, /* G */
			{D_N}, /* T */
			{D_N}, /* F */
			{D_N}, /* N */
			{D_A}, /* A */
		},
	},
	{ /* NULLIF */
		{
			{D_I, D_G}, /* I */
			{D_G, D_G}, /* G */
			{D_I, D_G}, /* T */
			{D_I, D_G}, /* F */
			{D_G, D_G}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_G}, /* I */
			{D_G, D_G}, /* G */
			{D_I, D_G}, /* T */
			{D_I, D_G}, /* F */
			{D_G, D_G}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_G}, /* I */
			{D_I, D_G}, /* G */
			{D_I, D_G}, /* T */
			{D_I, D_G}, /* F */
			{D_I, D_G}, /* N */
			{D_A, D_A}, /* A */
		},
	},
	{ /* SCOALESCE */
		{
			{D_I, D_I}, /* I */
			{D_G, D_G}, /* G */
			{D_I, D_I}, /* T */
			{D_I, D_I}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_I}, /* I */
			{D_G, D_G}, /* G */
			{D_I, D_I}, /* T */
			{D_I, D_I}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_I, D_I}, /* T */
			{D_I, D_I}, /* F */
			{D_I, D_I}, /* N */
			{D_A, D_A}, /* A */
		},
	},
	{ /* SCASE */
		{
			{D_T, D_I, D_I}, /* I */
			{D_T, D_G, D_G}, /* G */
			{D_T, D_I, D_I}, /* T */
			{D_T, D_I, D_I}, /* F */
			{D_T, D_N, D_N}, /* N */
			{D_A, D_A, D_A}, /* A */
		},
		{
			{D_T, D_I, D_I}, /* I */
			{D_T, D_G, D_G}, /* G */
			{D_T, D_I, D_I}, /* T */
			{D_T, D_I, D_I}, /* F */
			{D_T, D_N, D_N}, /* N */
			{D_A, D_A, D_A}, /* A */
		},
		{
			{D_T, D_I, D_I}, /* I */
			{D_T, D_I, D_I}, /* G */
			{D_T, D_I, D_I}, /* T */
			{D_T, D_I, D_I}, /* F */
			{D_T, D_I, D_I}, /* N */
			{D_A, D_A, D_A}, /* A */
		},
	},
	{ /* ABS */
		{
			{D_I}, /* I */
			{D_G}, /* G */
			{D_I}, /* T */
			{D_I}, /* F */
			{D_N}, /* N */
			{D_A}, /* A */
		},
		{
			{D_I}, /* I */
			{D_G}, /* G */
			{D_I}, /* T */
			{D_I}, /* F */
			{D_N}, /* N */
			{D_A}, /* A */
		},
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_I}, /* T */
			{D_I}, /* F */
			{D_I}, /* N */
			{D_A}, /* A */
		},
	},
	{ /* LENGTH */
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_I}, /* T */
			{D_I}, /* F */
			{D_N}, /* N */
			{D_A}, /* A */
		},
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_I}, /* T */
			{D_I}, /* F */
			{D_N}, /* N */
			{D_A}, /* A */
		},
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_I}, /* T */
			{D_I}, /* F */
			{D_I}, /* N */
			{D_A}, /* A */
		},
	},
	{ /* SCALE */
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_I}, /* T */
			{D_I}, /* F */
			{D_G}, /* N */
			{D_A}, /* A */
		},
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_I}, /* T */
			{D_I}, /* F */
			{D_G}, /* N */
			{D_A}, /* A */
		},
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_I}, /* T */
			{D_I}, /* F */
			{D_I}, /* N */
			{D_A}, /* A */
		},
	},
	{ /* CANON */
		{
			{D_G}, /* I */
			{D_G}, /* G */
			{D_G}, /* T */
			{D_G}, /* F */
			{D_N}, /* N */
			{D_A}, /* A */
		},
		{
			{D_G}, /* I */
			{D_G}, /* G */
			{D_G}, /* T */
			{D_G}, /* F */
			{D_N}, /* N */
			{D_A}, /* A */
		},
		{
			{D_G}, /* I */
			{D_G}, /* G */
			{D_G}, /* T */
			{D_G}, /* F */
			{D_G}, /* N */
			{D_A}, /* A */
		},
	},
	{ /* MINSCALE */
		{
			{D_G}, /* I */
			{D_G}, /* G */
			{D_G}, /* T */
			{D_G}, /* F */
			{D_G}, /* N */
			{D_A}, /* A */
		},
		{
			{D_G}, /* I */
			{D_G}, /* G */
			{D_G}, /* T */
			{D_G}, /* F */
			{D_G}, /* N */
			{D_A}, /* A */
		},
		{
			{D_G}, /* I */
			{D_G}, /* G */
			{D_G}, /* T */
			{D_G}, /* F */
			{D_G}, /* N */
			{D_A}, /* A */
		},
	},
	{ /* BIN_G */
		{
			{D_I, D_I}, /* I */
			{D_G, D_G}, /* G */
			{D_I, D_I}, /* T */
			{D_I, D_I}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_I}, /* I */
			{D_G, D_G}, /* G */
			{D_I, D_I}, /* T */
			{D_I, D_I}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_I, D_I}, /* T */
			{D_I, D_I}, /* F */
			{D_I, D_I}, /* N */
			{D_A, D_A}, /* A */
		},
	},
	{ /* BIN_CANON */
		{
			{D_G, D_G}, /* I */
			{D_G, D_G}, /* G */
			{D_G, D_G}, /* T */
			{D_G, D_G}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_G, D_G}, /* I */
			{D_G, D_G}, /* G */
			{D_G, D_G}, /* T */
			{D_G, D_G}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_G, D_G}, /* I */
			{D_G, D_G}, /* G */
			{D_G, D_G}, /* T */
			{D_G, D_G}, /* F */
			{D_G, D_G}, /* N */
			{D_A, D_A}, /* A */
		},
	},
	{ /* BIN_GI */
		{
			{D_G, D_I}, /* I */
			{D_G, D_I}, /* G */
			{D_G, D_I}, /* T */
			{D_G, D_I}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_G, D_I}, /* I */
			{D_G, D_I}, /* G */
			{D_G, D_I}, /* T */
			{D_G, D_I}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_G, D_I}, /* I */
			{D_G, D_I}, /* G */
			{D_G, D_I}, /* T */
			{D_G, D_I}, /* F */
			{D_G, D_I}, /* N */
			{D_A, D_A}, /* A */
		},
	},
	{ /* BIN_N */
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_I, D_I}, /* T */
			{D_I, D_I}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_I, D_I}, /* T */
			{D_I, D_I}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_I, D_I}, /* T */
			{D_I, D_I}, /* F */
			{D_I, D_I}, /* N */
			{D_A, D_A}, /* A */
		},
	},
	{ /* TRI_N */
		{
			{D_I, D_I, D_I}, /* I */
			{D_I, D_I, D_I}, /* G */
			{D_I, D_I, D_I}, /* T */
			{D_I, D_I, D_I}, /* F */
			{D_N, D_N, D_N}, /* N */
			{D_A, D_A, D_A}, /* A */
		},
		{
			{D_I, D_I, D_I}, /* I */
			{D_I, D_I, D_I}, /* G */
			{D_I, D_I, D_I}, /* T */
			{D_I, D_I, D_I}, /* F */
			{D_N, D_N, D_N}, /* N */
			{D_A, D_A, D_A}, /* A */
		},
		{
			{D_I, D_I, D_I}, /* I */
			{D_I, D_I, D_I}, /* G */
			{D_I, D_I, D_I}, /* T */
			{D_I, D_I, D_I}, /* F */
			{D_I, D_I, D_I}, /* N */
			{D_A, D_A, D_A}, /* A */
		},
	},
	{ /* ISFINITE */
		{
			{D_G}, /* I */
			{D_G}, /* G */
			{D_G}, /* T */
			{D_G}, /* F */
			{D_N}, /* N */
			{D_A}, /* A */
		},
		{
			{D_I}, /* I */
			{D_I}, /* G */
			{D_G}, /* T */
			{D_I}, /* F */
			{D_N}, /* N */
			{D_A}, /* A */
		},
		{
			{D_G}, /* I */
			{D_G}, /* G */
			{D_G}, /* T */
			{D_G}, /* F */
			{D_G}, /* N */
			{D_A}, /* A */
		},
	},
	{ /* PRED_GI */
		{
			{D_G, D_I}, /* I */
			{D_G, D_I}, /* G */
			{D_G, D_I}, /* T */
			{D_G, D_I}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_G, D_I}, /* T */
			{D_I, D_I}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_G, D_I}, /* I */
			{D_G, D_I}, /* G */
			{D_G, D_I}, /* T */
			{D_G, D_I}, /* F */
			{D_G, D_I}, /* N */
			{D_A, D_A}, /* A */
		},
	},
	{ /* PRED_N */
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_I, D_I}, /* T */
			{D_I, D_I}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_I, D_I}, /* T */
			{D_I, D_I}, /* F */
			{D_N, D_N}, /* N */
			{D_A, D_A}, /* A */
		},
		{
			{D_I, D_I}, /* I */
			{D_I, D_I}, /* G */
			{D_I, D_I}, /* T */
			{D_I, D_I}, /* F */
			{D_I, D_I}, /* N */
			{D_A, D_A}, /* A */
		},
	},
};

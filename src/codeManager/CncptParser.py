import copy
import json
import sqlglot
from typing import List, Optional, Set, Union, TypedDict, Literal
from typeguard import typechecked
import sqlglot.expressions as SGE
from ..auxiliary import constant as const
from ..auxiliary import dataType as dt
from ..auxiliary import utils as utils

class DebugSnippet(TypedDict):
	"""debug_sql convention for each clause type:
	1. CalCncptParser: len(debug_sql) == 1. Execute this SQL to get the column-wise sample data.

	2. ConCncptParser: len(debug_sql) == 3 or 4. debug_sql[0] is the sample data in this single condition. If condition is compound condition like a = 1 AND b = 2, then len(debug_sql) == 4. debug_sql[1] is the one without conditions. debug_sql[2] is the single condition (e.g. a = 1), while debug_sql[3] is the compound condition (e.g. a = 1 AND b = 2). You should execute these SQLs separately to get the metadata.

	3. RelCncptParser: len(debug_sql) == 2. debug_sql[0] is the sample data. debug_sql[1] is the number of rows.

	4. DimCncptParser: len(debug_sql) == 1. Execute this SQL to get the distinct value of the column data.

	5. OutCncptParser: len(debug_sql) == 8. See the function getRowNumDetSQL for details. To get the metadata, you should execute these six SQLs sequentially. The third/fourth SQL will calculate the result with/without the clause. The fifth/sixth SQL will show the sample result corresponding to the third/fourth SQL. The seventh/eighth SQL will show the number of rows corresponding to the third/fourth SQL.
	"""


	exp_str: str
	debug_sql: List[str]
	type: dt.ConceptTypeT
	clause: dt.ClauseTypeT
	subquery_name: str
	subquery_sql: str

@typechecked
class CncptParser:
	"""Can parse 5 types of knowledge"""
	
	def __init__(self, need_debug_sql: bool) -> None:
		self.debug_snippets: List[DebugSnippet] = []
		self.full_tree: Optional[SGE.Expression] = None
		self.sel_exp_str_set: Set[str] = set()
		self.need_debug_sql = need_debug_sql

	def handleSelect(self, stmt: SGE.Select, tb: str):
		exps = stmt.expressions
		for _exp in exps:
			exp: SGE.Expression = _exp
			exp_maybe_alias: SGE.Expression = exp
			col_alias: str = ""
			if isinstance(exp, SGE.Alias):
				col_alias = exp.alias
				exp = exp.this
			if isinstance(exp, SGE.Column) or isinstance(exp, SGE.Star):
				continue
			while isinstance(exp, SGE.Subquery) or isinstance(exp, SGE.Paren):
				exp = exp.this
			self.addExp4Cal(exp_maybe_alias, "select_exps", tb, stmt)
			if col_alias and isinstance(exp, (SGE.Select, SGE.Union)):
				self.handleUnionOrSelect(exp, col_alias)

	def handleDistinct(self, stmt: SGE.Distinct, tb: str, tb_node: SGE.Select):
		self.addExp4Out(stmt, "distinct", tb, tb_node)

	def handleCompoundOp(self, whereThis: Union[SGE.And, SGE.Or, SGE.Not, SGE.Paren], clause: Literal["where", "having"], tb: str, tb_node: SGE.Select) -> None:
		if isinstance(whereThis, (SGE.And, SGE.Or)):
			self.handleFilterAndOr(whereThis, clause, tb, tb_node)
		elif isinstance(whereThis, (SGE.Not, SGE.Paren)):
			self.handleFilterNotParen(whereThis, clause, tb, tb_node)

	def handleFilterNotParen(self, cond: Union[SGE.Paren, SGE.Not], clause: Literal["where", "having"], tb: str, tb_node: SGE.Select) -> None:
		condThis: SGE.Expression = cond.this
		if isinstance(condThis, (SGE.And, SGE.Or, SGE.Not, SGE.Paren)):
			self.handleCompoundOp(condThis, clause, tb, tb_node)
		else:
			self.addExp4Con(condThis, clause, tb, tb_node)

	def handleFilterAndOr(self, cond: Union[SGE.And, SGE.Or], clause: Literal["where", "having"], tb: str, tb_node: SGE.Select) -> None:
		leftThis: SGE.Expression = cond.this
		rightThis: SGE.Expression = cond.expression
		if isinstance(leftThis, (SGE.And, SGE.Or, SGE.Not, SGE.Paren)):
			self.handleCompoundOp(leftThis, clause, tb, tb_node)
		else:
			self.addExp4Con(leftThis, clause, tb, tb_node)

		if isinstance(rightThis, (SGE.And, SGE.Or, SGE.Not, SGE.Paren)):
			self.handleCompoundOp(rightThis, clause, tb, tb_node)
		else:
			self.addExp4Con(rightThis, clause, tb, tb_node)


	def handleWhere(self, stmt: SGE.Where, tb: str, tb_node: SGE.Select):
		fullCond: SGE.Expression = stmt.this
		if isinstance(fullCond, (SGE.And, SGE.Or, SGE.Not, SGE.Paren)):
			self.handleCompoundOp(fullCond, "where", tb, tb_node)
		else:
			self.addExp4Con(fullCond, "where", tb, tb_node)

	def handleHaving(self, stmt: SGE.Having, tb: str, tb_node: SGE.Select):
		fullCond: SGE.Expression = stmt.this
		if isinstance(fullCond, (SGE.And, SGE.Or, SGE.Not, SGE.Paren)):
			self.handleCompoundOp(fullCond, "having", tb, tb_node)
		else:
			self.addExp4Con(fullCond, "having", tb, tb_node)

	def handleOrder(self, stmt: SGE.Order, tb: str, tb_node: SGE.Select):
		exps = stmt.expressions
		for _exp in exps:
			exp: SGE.Ordered = _exp
			expThis: SGE.Expression = exp.this
			if isinstance(expThis, SGE.Column):
				continue
			self.addExp4Cal(expThis, "order", tb, tb_node)
		
		# Take order a single expression
		self.addExp4Out(stmt, "order", tb, tb_node)

	def handleLimit(self, stmt: SGE.Limit, tb: str, tb_node: SGE.Select):
		self.addExp4Out(stmt, "limit", tb, tb_node)

	def handleQuery(self, stmt: SGE.Select, tb: str):
		tempExpsList: List[SGE.Expression] = []
		hasJoin: bool = False

		# get "from" statement
		argsFrom: Optional[SGE.From] = stmt.args.get("from")
		if argsFrom:
			tempExpsList.append(argsFrom)
		
		# get "join" statements
		argsJoin: Optional[List[SGE.Join]] = stmt.args.get("joins")
		if argsJoin:
			hasJoin = True
			tempExpsList.extend(argsJoin)

		# Add the expressions
		if tempExpsList and hasJoin:
			self.addExps4Rel(tempExpsList, tb, stmt)

		# get "where" statement
		argsWhere: Optional[SGE.Where] = stmt.args.get("where")
		if argsWhere:
			self.handleWhere(argsWhere, tb, stmt)

		# get "group" statement
		argsGroup: Optional[SGE.Group] = stmt.args.get("group")
		if argsGroup:
			self.addExp4Dim(argsGroup, tb, stmt)

		# get "having" statement
		argsHaving: Optional[SGE.Having] = stmt.args.get("having")
		if argsHaving:
			self.handleHaving(argsHaving, tb, stmt)

		# get "select" statement, select columns, focusing on "stmt.expressions" property
		self.handleSelect(stmt, tb)

		# get "distinct" statement
		argsDistinct: Optional[SGE.Distinct] = stmt.args.get("distinct")
		if argsDistinct:
			self.handleDistinct(argsDistinct, tb, stmt)

		# get "order by" statement
		argsOrder: Optional[SGE.Order] = stmt.args.get("order")
		if argsOrder:
			self.handleOrder(argsOrder, tb, stmt)

		# get "limit" statement
		argsLimit: Optional[SGE.Limit] = stmt.args.get("limit")
		if argsLimit:
			self.handleLimit(argsLimit, tb, stmt)

	def handleUnionOrSelect(self, stmt: Union[SGE.Select, SGE.Union, SGE.Intersect, SGE.Except], tb: str):
		if isinstance(stmt, SGE.Select):
			self.handleQuery(stmt, tb)
		else:
			self.handleUnionOrSelect(stmt.this, tb)
			self.handleUnionOrSelect(stmt.expression, tb)

	def handleOneSQL(self, stmt: Union[SGE.Select, SGE.Union, SGE.Intersect, SGE.Except], tb: str):
		subqueries = stmt.find_all(SGE.Subquery, SGE.CTE)
		for sq in subqueries:
			if sq.alias:
				# If the subquery has an alias, we treat it as the separable query
				self.handleUnionOrSelect(sq.this, sq.alias)
		self.handleUnionOrSelect(stmt, tb)

	def parseOneSQL(self, sql: str) -> None:
		parsed = sqlglot.parse_one(sql, read="sqlite")
		self.full_tree = parsed
		self.handleOneSQL(parsed, const.MAIN_QUERY)

	def addExp4Cal(self, exp: SGE.Expression, clause: Literal["select_exps", "order"], tb: str, tb_node: SGE.Select):
		expStr = utils.getSQLStr(exp)
		if expStr not in self.sel_exp_str_set:
			self.sel_exp_str_set.add(expStr)
			# If it is "select_exps", add debug snippet. Remove distinct, order, limit. Make select a single expression to calculate the attribute. Add limit=50 to avoid a lot of outputs.
			# If it is "order", we treat it a "select_exps" expression. Since in general, the expressions in Order By statement comes from expressions in Select statement.
			p_select = exp.parent_select.copy()
			p_select.args.pop("distinct", None)
			p_select.args.pop("order", None)
			p_select.args.pop("limit", None)
			utils.nodeLimit(p_select, const.LIMIT_NUM)
			utils.nodeSelect(p_select, [exp.copy()])
			debug_sql: List[str] = []
			if self.need_debug_sql:
				debug_sql = [utils.getSelfContainedSQL(p_select, self.full_tree)]
			self.debug_snippets.append(DebugSnippet(
				exp_str = expStr,
				debug_sql = debug_sql,
				type = "calculation",
				clause = clause,
				subquery_name = tb,
				subquery_sql = utils.getSQLStr(tb_node)
			))

	def addExp4Con(self, exp: SGE.Expression, clause: Literal["where", "having"], tb: str, tb_node: SGE.Select):
		debug_sql: List[str] = []
		# If it is "where". Add debug snippet. Remove group, having, distinct, order, limit. Make select a count(*) expression to count the rows
		if self.need_debug_sql:
			if clause == "where":
				# For p_select
				p_select = exp.parent_select.copy()
				p_select.args.pop("group", None)
				p_select.args.pop("having", None)
				p_select.args.pop("distinct", None)
				p_select.args.pop("order", None)
				p_select.args.pop("limit", None)
				
				# SELECT * ... WHERE [Only this condition] LIMIT 50
				p_select_all = p_select.copy()
				utils.nodeWhere(p_select_all, exp.copy())
				utils.nodeSelect(p_select_all, [SGE.Star()])
				utils.nodeLimit(p_select_all, const.LIMIT_NUM)
				# SELECT COUNT(*) ... WHERE [all of the condition]
				utils.nodeSelect(p_select, [SGE.Count(this=SGE.Star())])
				# Another query without any condition: SELECT COUNT(*) ...
				p_no_cond = p_select.copy()
				p_no_cond.args.pop("where", None)
				# Another query with the one condition: SELECT COUNT(*) ... WHERE [Only this condition]
				p_one_cond = p_select.copy()
				utils.nodeWhere(p_one_cond, exp.copy())
				debug_sql = [
					utils.getSelfContainedSQL(p_select_all, self.full_tree),
					utils.getSelfContainedSQL(p_no_cond, self.full_tree),
					utils.getSelfContainedSQL(p_one_cond, self.full_tree)
				]
				if isinstance(p_select.args["where"].this, (SGE.Paren, SGE.Not, SGE.And, SGE.Or)):
					debug_sql.append(utils.getSelfContainedSQL(p_select, self.full_tree))
			# If it is "having", add debug snippet. Remove distinct, order, limit. Make select a count(*) expression to count the rows.
			else:
				# For p_select
				p_select = exp.parent_select.copy()
				p_select.args.pop("distinct", None)
				p_select.args.pop("order", None)
				p_select.args.pop("limit", None)
				# SELECT * ... HAVING [Only this condition] LIMIT 50
				p_select_all = p_select.copy()
				utils.nodeHaving(p_select_all, exp.copy())
				utils.nodeSelect(p_select_all, [SGE.Star()])
				utils.nodeLimit(p_select_all, const.LIMIT_NUM)
				# SELECT COUNT(*) FROM (SELECT * ... [No condition]
				p_no_cond = p_select.copy()
				p_no_cond.args.pop("having", None)
				p_no_cond_wrapper = SGE.Select(expressions=[SGE.Count(this=SGE.Star())]).from_(SGE.Subquery(this=p_no_cond))
				# SELECT COUNT(*) FROM (SELECT * ... HAVING [Only this condition])
				p_one_cond = p_select.copy()
				utils.nodeHaving(p_one_cond, exp.copy())
				p_one_cond_wrapper = SGE.Select(expressions=[SGE.Count(this=SGE.Star())]).from_(SGE.Subquery(this=p_one_cond))
				# full condition
				p_select_wrapper = SGE.Select(expressions=[SGE.Count(this=SGE.Star())]).from_(SGE.Subquery(this=p_select))
				debug_sql = [
					utils.getSelfContainedSQL(p_select_all, self.full_tree),
					utils.getSelfContainedSQL(p_no_cond_wrapper, self.full_tree),
					utils.getSelfContainedSQL(p_one_cond_wrapper, self.full_tree)
				]
				if isinstance(p_select.args["having"].this, (SGE.Paren, SGE.Not, SGE.And, SGE.Or)):
					debug_sql.append(utils.getSelfContainedSQL(p_select_wrapper, self.full_tree))

		self.debug_snippets.append(DebugSnippet(
			exp_str = utils.getSQLStr(exp),
			debug_sql = debug_sql,
			type = "condition",
			clause = clause,
			subquery_name = tb,
			subquery_sql = utils.getSQLStr(tb_node)
		))

	def addExps4Rel(self, exps: List[SGE.Expression], tb: str, tb_node: SGE.Select):
		expsStrList: List[str] = [utils.getSQLStr(exp) for exp in exps]
		expsStr: str = " ".join(expsStrList)

		# Add debug snippet. Remove where, group, having, distinct, order, limit. Make select a count(*) expression to count the rows
		p_select = exps[0].parent_select.copy()
		p_select.args.pop("where", None)
		p_select.args.pop("group", None)
		p_select.args.pop("having", None)
		p_select.args.pop("distinct", None)
		p_select.args.pop("order", None)
		p_select.args.pop("limit", None)
		utils.nodeSelect(p_select, [SGE.Star()])

		# Get self-contained SQL and Row-col count SQL
		debug_sql: List[str] = [] 
		if self.need_debug_sql:
			sc_sql = utils.getSelfContainedSQL(p_select, self.full_tree)
			debug_sql = self.getRelDbgSQL(sc_sql)
		self.debug_snippets.append(DebugSnippet(
			exp_str = expsStr,
			debug_sql = debug_sql,
			type = "relation",
			clause = "from_joins",
			subquery_name = tb,
			subquery_sql = utils.getSQLStr(tb_node)
		))

	def addExp4Dim(self, exp: SGE.Group, tb: str, tb_node: SGE.Select):
		# Add debug snippet. Remove having, distinct, order, limit. But set limit=50 to avoid a lot of outputs
		debug_sql: List[str] = []

		if self.need_debug_sql:
			p_select = exp.parent_select.copy()
			p_select.args.pop("having", None)
			p_select.args.pop("distinct", None)
			p_select.args.pop("order", None)
			utils.nodeSelect(p_select, copy.deepcopy(exp.expressions))
			utils.nodeLimit(p_select, const.LIMIT_NUM)
			debug_sc_sql: str = utils.getSelfContainedSQL(p_select, self.full_tree)
			debug_sql = [debug_sc_sql]
		self.debug_snippets.append(DebugSnippet(
			exp_str = utils.getSQLStr(exp),
			debug_sql = debug_sql,
			type = "dimension",
			clause = "group",
			subquery_name = tb,
			subquery_sql = utils.getSQLStr(tb_node)
		))

	def handleSpecialOrderExp(self, exp: SGE.Order, p_select: SGE.Select):
		"""Will modify p_select in place"""
		orderExp: SGE.Order = exp
		for ordered_exp in orderExp.expressions:
			ordered_this: SGE.Expression = ordered_exp.this
			if not isinstance(ordered_this, SGE.Column):
				# If this is not a column and not mentioned in the select statement, we add it to the select statement
				has_mentioned: bool = False
				for pexp in p_select.expressions:
					pexp_maybe_alias: SGE.Expression = pexp
					if isinstance(pexp_maybe_alias, SGE.Alias):
						pexp_maybe_alias = pexp_maybe_alias.this
					while isinstance(exp, SGE.Paren):
						pexp_maybe_alias = pexp_maybe_alias.this
					if utils.getSQLStr(pexp_maybe_alias) == utils.getSQLStr(ordered_this):
						has_mentioned = True
						break
				if not has_mentioned:
					utils.nodeSelectAppend(p_select, [ordered_this.copy()])

	def addExp4Out(self, exp: Union[SGE.Distinct, SGE.Order, SGE.Limit], clause: Literal["order", "limit", "distinct"], tb: str, tb_node: SGE.Select):
		debug_sql: List[str] = []

		if self.need_debug_sql:
			# If it is "distinct", add debug snippet. Remove order, limit.
			if clause == "distinct":
				# For p_select
				p_select = exp.parent_select.copy()
				p_select.args.pop("order", None)
				p_select.args.pop("limit", None)
				# Another query without distinct
				p_no_distinct = p_select.copy()
				p_no_distinct.args.pop("distinct", None)
				wo_sc = utils.getSelfContainedSQL(p_no_distinct, self.full_tree)
				w_sc = utils.getSelfContainedSQL(p_select, self.full_tree)
				debug_sql = self.getRowNumDetSQL(w_sc, wo_sc)
			# If it is "order", add debug snippet. Remove limit.
			elif clause == "order":
				# For p_select
				p_select = exp.parent_select.copy()
				p_select.args.pop("limit", None)
				# Add an expression in the select
				self.handleSpecialOrderExp(exp, p_select)
				# Another query without order
				p_no_order = p_select.copy()
				p_no_order.args.pop("order", None)
				w_sc = utils.getSelfContainedSQL(p_select, self.full_tree)
				wo_sc = utils.getSelfContainedSQL(p_no_order, self.full_tree)
				debug_sql = self.getRowNumDetSQL(w_sc, wo_sc)
			# If it is "limit"
			else:
				# For p_select
				p_select = exp.parent_select.copy()
				# Another query without limit
				p_no_limit = p_select.copy()
				p_no_limit.args.pop("limit", None)
				w_sc = utils.getSelfContainedSQL(p_select, self.full_tree)
				wo_sc = utils.getSelfContainedSQL(p_no_limit, self.full_tree)
				debug_sql = self.getRowNumDetSQL(w_sc, wo_sc)
		self.debug_snippets.append(DebugSnippet(
			exp_str = utils.getSQLStr(exp),
			debug_sql = debug_sql,
			type = "output",
			clause = clause,
			subquery_name = tb,
			subquery_sql = utils.getSQLStr(tb_node)
		))

	def clearExps(self):
		self.sel_exp_str_set = set()
		self.debug_snippets = []
		self.full_tree = None

	def getRelDbgSQL(self, debug_sql: str) -> List[str]:
		# 1. Get Samples
		sample_stmt: str = f"""SELECT * FROM ({debug_sql}) LIMIT {const.LIMIT_NUM}"""
		
		# 2. Get number of rows
		analysis_stmt: str = f"""SELECT COUNT(*) FROM ({debug_sql})"""

		return [sample_stmt, analysis_stmt]

	def getRowNumDetSQL(self, sql_w_clause: str, sql_wo_clause: str, dialect: str = "sqlite") -> List[str]:
		"""w: with clause, wo: without clause"""
		
		temp_table_w: str = "__temp_rownumdet_w__"
		temp_table_wo: str = "__temp_rownumdet_wo__"
		subquery_w: SGE.Expression = sqlglot.parse_one(sql_w_clause, read=dialect)
		subquery_wo: SGE.Expression = sqlglot.parse_one(sql_wo_clause, read=dialect)
		
		# 1.2. DROP TABLE IF EXISTS
		drop_stmt_w: str = f"DROP TABLE IF EXISTS {temp_table_w}"
		drop_stmt_wo: str = f"DROP TABLE IF EXISTS {temp_table_wo}"
		
		# 3.4. CREATE TEMP TABLE AS
		create_stmt_w = SGE.Create(
			this=SGE.Table(this=temp_table_w),
			kind="TABLE",
			properties=SGE.Properties(expressions=[
				SGE.TemporaryProperty()
			]),
			expression=subquery_w
		)
		create_stmt_wo = SGE.Create(
			this=SGE.Table(this=temp_table_wo),
			kind="TABLE",
			properties=SGE.Properties(expressions=[
				SGE.TemporaryProperty()
			]),
			expression=subquery_wo
		)

		# 5.6. Sample data
		sample_stmt_w: str = f"SELECT * FROM {temp_table_w} LIMIT {const.LIMIT_NUM}"
		sample_stmt_wo: str = f"SELECT * FROM {temp_table_wo} LIMIT {const.LIMIT_NUM}"


		# 7.8. Row numbers
		rownum_stmt_w: str = f"""SELECT COUNT(*) AS rows FROM {temp_table_w}"""
		rownum_stmt_wo: str = f"""SELECT COUNT(*) AS rows FROM {temp_table_wo}"""
		
		return [
			drop_stmt_w,
			drop_stmt_wo,
			create_stmt_w.sql(dialect=dialect),
			create_stmt_wo.sql(dialect=dialect),
			sample_stmt_w,
			sample_stmt_wo,
			rownum_stmt_w,
			rownum_stmt_wo
		]

@typechecked
class CalCncptParser:
	"""Acquire all of the calculation expressions in the SQL query. Mainly consider these cases:
	1. Expressions in the SELECT statement (separated by comma), such as COUNT(DISTINCT T2.molecule_id)
	2. Expressions in the ORDER BY statement (separated by comma)
	3. Expressions in the named Subqueries or CTEs
	
	We do not consider:
	1. The intermediate steps. E.g. We treat `CAST(SUM(CASE WHEN T1.label = '+' THEN 1 ELSE 0 END) AS REAL) * 100 / COUNT(DISTINCT T1.molecule_id)` a whole calculation expression, rather than two separate expressions `CAST(SUM(CASE WHEN T1.label = '+' THEN 1 ELSE 0 END) AS REAL)` and `COUNT(DISTINCT T1.molecule_id)`.
	"""


	def __init__(self):
		self.exp_list: List[SGE.Expression] = []
		self.exp_str_set: Set[str] = set()
		self.debug_snippets: List[DebugSnippet] = []
		self.full_tree: Optional[SGE.Expression] = None

	def handleSelect(self, stmt: SGE.Select, tb: str):
		exps = stmt.expressions
		for _exp in exps:
			exp: SGE.Expression = _exp
			exp_maybe_alias: SGE.Expression = exp
			col_alias: str = ""
			if isinstance(exp, SGE.Alias):
				col_alias = exp.alias
				exp = exp.this
			if isinstance(exp, SGE.Column) or isinstance(exp, SGE.Star):
				continue
			while isinstance(exp, SGE.Subquery) or isinstance(exp, SGE.Paren):
				exp = exp.this
			self.addExp(exp_maybe_alias, "select_exps", tb, stmt)
			if col_alias and isinstance(exp, (SGE.Select, SGE.Union)):
				self.handleUnionOrSelect(exp, col_alias)

	def handleOrder(self, stmt: SGE.Order, tb: str, tb_node: SGE.Select):
		exps = stmt.expressions
		for _exp in exps:
			exp: SGE.Ordered = _exp
			expThis: SGE.Expression = exp.this
			if isinstance(expThis, SGE.Column):
				continue
			self.addExp(expThis, "order", tb, tb_node)

	def handleQuery(self, stmt: SGE.Select, tb: str):
		# get "select" statement, select columns, focusing on "stmt.expressions" property
		self.handleSelect(stmt, tb)

		# get "order by" statement
		argsOrder: Optional[SGE.Order] = stmt.args.get("order")
		if argsOrder:
			self.handleOrder(argsOrder, tb, stmt)

	def handleUnionOrSelect(self, stmt: Union[SGE.Union, SGE.Select], tb: str):
		if isinstance(stmt, SGE.Select):
			self.handleQuery(stmt, tb)
		else:
			self.handleUnionOrSelect(stmt.this, tb)
			self.handleUnionOrSelect(stmt.expression, tb)

	def handleOneSQL(self, stmt: SGE.Select, tb: str):
		subqueries = stmt.find_all(SGE.Subquery, SGE.CTE)
		for sq in subqueries:
			if sq.alias:
				# If the subquery has an alias, we treat it as the separable query
				self.handleUnionOrSelect(sq.this, sq.alias)
		self.handleUnionOrSelect(stmt, tb)

	def parseOneSQL(self, sql: str) -> None:
		parsed = sqlglot.parse_one(sql, read="sqlite")
		self.full_tree = parsed
		self.handleOneSQL(parsed, const.MAIN_QUERY)

	def addExp(self, exp: SGE.Expression, clause: Literal["select_exps", "order"], tb: str, tb_node: SGE.Select):
		expStr = utils.getSQLStr(exp)
		if expStr not in self.exp_str_set:
			self.exp_list.append(exp)
			self.exp_str_set.add(expStr)
			# If it is "select_exps", add debug snippet. Remove distinct, order, limit. Make select a single expression to calculate the attribute. Add limit=50 to avoid a lot of outputs.
			# If it is "order", we treat it a "select_exps" expression. Since in general, the expressions in Order By statement comes from expressions in Select statement.
			p_select = exp.parent_select.copy()
			p_select.args.pop("distinct", None)
			p_select.args.pop("order", None)
			p_select.args.pop("limit", None)
			utils.nodeLimit(p_select, const.LIMIT_NUM)
			utils.nodeSelect(p_select, [exp.copy()])
			debug_sql: List[str] = [utils.getSelfContainedSQL(p_select, self.full_tree)]
			self.debug_snippets.append(DebugSnippet(
				exp_str = expStr,
				debug_sql = debug_sql,
				clause = clause,
				subquery_name = tb,
				subquery_sql = utils.getSQLStr(tb_node)
			))

	def clearExps(self):
		self.exp_list = []
		self.exp_str_set = set()
		self.debug_snippets = []
		self.full_tree = None

@typechecked
class ConCncptParser:
	"""Acquire all of the condition expressions in the SQL query. Mainly consider these cases:
	1. Expressions in the WHERE statement, such T1.element = 'h'
	2. Expressions in the HAVING statement.
	3. Expressions in the named Subqueries or CTEs
	4. Expressions in the compound statements. For example, <condition 1> AND <condition 2> OR <condition 3>. We will consider <condition 1>, <condition 2> and <condition 3> separately.
	
	We do not consider:
	1. The conditions in the Case-when statements, since we treat case-when-then as a whole calculation expression."""

	def __init__(self):
		self.exp_list: List[SGE.Expression] = []
		self.exp_str_set: Set[str] = set()
		self.debug_snippets: List[DebugSnippet] = []
		self.full_tree: Optional[SGE.Expression] = None

	def addExp(self, exp: SGE.Expression, clause: Literal["where", "having"], tb: str, tb_node: SGE.Select):
		expStr = utils.getSQLStr(exp)
		if expStr not in self.exp_str_set:
			self.exp_list.append(exp)
			self.exp_str_set.add(expStr)

		debug_sql: List[str] = []
		# If it is "where". Add debug snippet. Remove group, having, distinct, order, limit. Make select a count(*) expression to count the rows
		if clause == "where":
			# For p_select
			p_select = exp.parent_select.copy()
			p_select.args.pop("group", None)
			p_select.args.pop("having", None)
			p_select.args.pop("distinct", None)
			p_select.args.pop("order", None)
			p_select.args.pop("limit", None)
			utils.nodeSelect(p_select, [SGE.Count(this=SGE.Star())])
			# Another query without any condition
			p_no_cond = p_select.copy()
			p_no_cond.args.pop("where", None)
			# Another query without a condition
			p_one_cond = p_select.copy()
			utils.nodeWhere(p_one_cond, exp.copy())
			debug_sql = [
				utils.getSelfContainedSQL(p_no_cond, self.full_tree),
				utils.getSelfContainedSQL(p_one_cond, self.full_tree)
			]
			if isinstance(p_select.args["where"].this, (SGE.Paren, SGE.Not, SGE.And, SGE.Or)):
				debug_sql.append(utils.getSelfContainedSQL(p_select, self.full_tree))
		# If it is "having", add debug snippet. Remove distinct, order, limit. Make select a count(*) expression to count the rows.
		else:
			# For p_select
			p_select = exp.parent_select.copy()
			p_select.args.pop("distinct", None)
			p_select.args.pop("order", None)
			p_select.args.pop("limit", None)
			utils.nodeSelect(p_select, [SGE.Count(this=SGE.Star())])
			# Another query without any condition
			p_no_cond = p_select.copy()
			p_no_cond.args.pop("having", None)
			# Another query without a condition
			p_one_cond = p_select.copy()
			utils.nodeHaving(p_one_cond, exp.copy())
			debug_sql = [
				utils.getSelfContainedSQL(p_no_cond, self.full_tree),
				utils.getSelfContainedSQL(p_one_cond, self.full_tree)
			]
			if isinstance(p_select.args["having"].this, (SGE.Paren, SGE.Not, SGE.And, SGE.Or)):
				debug_sql.append(utils.getSelfContainedSQL(p_select, self.full_tree))

		self.debug_snippets.append(DebugSnippet(
			exp_str = expStr,
			debug_sql = debug_sql,
			clause = clause,
			subquery_name = tb,
			subquery_sql = utils.getSQLStr(tb_node)
		))

	def clearExps(self):
		self.exp_list = []
		self.exp_str_set = set()
		self.debug_snippets = []
		self.full_tree = None

	def handleCompoundOp(self, whereThis: Union[SGE.And, SGE.Or, SGE.Not, SGE.Paren], clause: Literal["where", "having"], tb: str, tb_node: SGE.Select) -> None:
		if isinstance(whereThis, (SGE.And, SGE.Or)):
			self.handleFilterAndOr(whereThis, clause, tb, tb_node)
		elif isinstance(whereThis, (SGE.Not, SGE.Paren)):
			self.handleFilterNotParen(whereThis, clause, tb, tb_node)

	def handleFilterNotParen(self, cond: Union[SGE.Paren, SGE.Not], clause: Literal["where", "having"], tb: str, tb_node: SGE.Select) -> None:
		condThis: SGE.Expression = cond.this
		if isinstance(condThis, (SGE.And, SGE.Or, SGE.Not, SGE.Paren)):
			self.handleCompoundOp(condThis, clause, tb, tb_node)
		else:
			self.addExp(condThis, clause, tb, tb_node)

	def handleFilterAndOr(self, cond: Union[SGE.And, SGE.Or], clause: Literal["where", "having"], tb: str, tb_node: SGE.Select) -> None:
		leftThis: SGE.Expression = cond.this
		rightThis: SGE.Expression = cond.expression
		if isinstance(leftThis, (SGE.And, SGE.Or, SGE.Not, SGE.Paren)):
			self.handleCompoundOp(leftThis, clause, tb, tb_node)
		else:
			self.addExp(leftThis, clause, tb, tb_node)

		if isinstance(rightThis, (SGE.And, SGE.Or, SGE.Not, SGE.Paren)):
			self.handleCompoundOp(rightThis, clause, tb, tb_node)
		else:
			self.addExp(rightThis, clause, tb, tb_node)


	def handleWhere(self, stmt: SGE.Where, tb: str, tb_node: SGE.Select):
		fullCond: SGE.Expression = stmt.this
		if isinstance(fullCond, (SGE.And, SGE.Or, SGE.Not, SGE.Paren)):
			self.handleCompoundOp(fullCond, "where", tb, tb_node)
		else:
			self.addExp(fullCond, "where", tb, tb_node)

	def handleHaving(self, stmt: SGE.Having, tb: str, tb_node: SGE.Select):
		fullCond: SGE.Expression = stmt.this
		if isinstance(fullCond, (SGE.And, SGE.Or, SGE.Not, SGE.Paren)):
			self.handleCompoundOp(fullCond, "having", tb, tb_node)
		else:
			self.addExp(fullCond, "having", tb, tb_node)

	def handleSelect(self, stmt: SGE.Select):
		exps = stmt.expressions
		for _exp in exps:
			exp: SGE.Expression = _exp
			col_alias: str = ""
			if isinstance(exp, SGE.Alias):
				col_alias = exp.alias
				exp = exp.this
			if isinstance(exp, SGE.Column) or isinstance(exp, SGE.Star):
				continue
			while isinstance(exp, SGE.Subquery) or isinstance(exp, SGE.Paren):
				exp = exp.this
			if col_alias and isinstance(exp, (SGE.Select, SGE.Union)):
				self.handleUnionOrSelect(exp, col_alias)

	def handleQuery(self, stmt: SGE.Select, tb: str):
		# get "where" statement
		argsWhere: Optional[SGE.Where] = stmt.args.get("where")
		if argsWhere:
			self.handleWhere(argsWhere, tb, stmt)

		# get "having" statement
		argsHaving: Optional[SGE.Having] = stmt.args.get("having")
		if argsHaving:
			self.handleHaving(argsHaving, tb, stmt)

		# get "select" statement, focus on named subqueries
		self.handleSelect(stmt)

	def handleUnionOrSelect(self, stmt: Union[SGE.Union, SGE.Select], tb: str):
		if isinstance(stmt, SGE.Select):
			self.handleQuery(stmt, tb)
		else:
			self.handleUnionOrSelect(stmt.this, tb)
			self.handleUnionOrSelect(stmt.expression, tb)

	def handleOneSQL(self, stmt: SGE.Select, tb: str):
		subqueries = stmt.find_all(SGE.Subquery, SGE.CTE)
		for sq in subqueries:
			if sq.alias:
				# If the subquery has an alias, we treat it as the separable query
				self.handleUnionOrSelect(sq.this, sq.alias)
		self.handleUnionOrSelect(stmt, tb)

	def parseOneSQL(self, sql: str) -> None:
		parsed = sqlglot.parse_one(sql, read="sqlite")
		self.full_tree = parsed
		self.handleOneSQL(parsed, const.MAIN_QUERY)

@typechecked
class RelCncptParser:
	"""Acquire all of the relation expressions in the SQL query. Mainly consider these cases:
	1. Expressions in the FROM-JOIN-ON statements
	2. Expressions in the named Subqueries or CTEs
	"""

	def __init__(self):
		self.exp_list: List[List[SGE.Expression]] = []
		self.exp_str_set: Set[str] = set()
		self.debug_snippets: List[DebugSnippet] = []
		self.full_tree: Optional[SGE.Expression] = None

	def addExps(self, exps: List[SGE.Expression], tb: str, tb_node: SGE.Select):
		expsStrList: List[str] = [utils.getSQLStr(exp) for exp in exps]
		expsStr: str = " ".join(expsStrList)
		if expsStr not in self.exp_str_set:
			self.exp_list.append(copy.deepcopy(exps))
			self.exp_str_set.add(expsStr)

		# Add debug snippet. Remove where, group, having, distinct, order, limit. Make select a count(*) expression to count the rows
		p_select = exps[0].parent_select.copy()
		p_select.args.pop("where", None)
		p_select.args.pop("group", None)
		p_select.args.pop("having", None)
		p_select.args.pop("distinct", None)
		p_select.args.pop("order", None)
		p_select.args.pop("limit", None)
		utils.nodeSelect(p_select, [SGE.Star()])

		# Get self-contained SQL and Row-col count SQL
		sc_sql = utils.getSelfContainedSQL(p_select, self.full_tree)
		debug_sql = self.getRowColNumSQL(sc_sql)
		self.debug_snippets.append(DebugSnippet(
			exp_str = expsStr,
			debug_sql = debug_sql,
			clause = "from_joins",
			subquery_name = tb,
			subquery_sql = utils.getSQLStr(tb_node)
		))

	def getRowColNumSQL(self, debug_sql: str, dialect: str = "sqlite") -> List[str]:
		temp_table_name: str = "__temp_rowcol_analysis__"		
		subquery_ast: SGE.Expression = sqlglot.parse_one(debug_sql, read=dialect)
		
		# 1. DROP TABLE IF EXISTS
		drop_stmt: str = f"DROP TABLE IF EXISTS {temp_table_name}"
		
		# 2. CREATE TEMP TABLE AS
		create_stmt = SGE.Create(
			this=SGE.Table(this=temp_table_name),
			kind="TABLE",
			properties=SGE.Properties(expressions=[
				SGE.TemporaryProperty()
			]),
			expression=subquery_ast
		)
		
		# 3. Row & Columns
		analysis_stmt: str = f"""SELECT 
(SELECT COUNT(*) FROM {temp_table_name}) as rows,
(SELECT COUNT(*) FROM pragma_table_info('{temp_table_name}')) as columns"""
		
		return [
			drop_stmt,
			create_stmt.sql(dialect=dialect),
			analysis_stmt
		]

	def clearExps(self):
		self.exp_list = []
		self.exp_str_set = set()
		self.debug_snippets = []
		self.full_tree = None

	def handleSelect(self, stmt: SGE.Select):
		exps = stmt.expressions
		for _exp in exps:
			exp: SGE.Expression = _exp
			col_alias: str = ""
			if isinstance(exp, SGE.Alias):
				col_alias = exp.alias
				exp = exp.this
			if isinstance(exp, SGE.Column) or isinstance(exp, SGE.Star):
				continue
			while isinstance(exp, SGE.Subquery) or isinstance(exp, SGE.Paren):
				exp = exp.this
			if col_alias and isinstance(exp, (SGE.Select, SGE.Union)):
				self.handleUnionOrSelect(exp, col_alias)

	def handleQuery(self, stmt: SGE.Select, tb: str):
		tempExpsList: List[SGE.Expression] = []
		hasJoin: bool = False

		# get "from" statement
		argsFrom: Optional[SGE.From] = stmt.args.get("from")
		if argsFrom:
			tempExpsList.append(argsFrom)
		
		# get "join" statements
		argsJoin: Optional[List[SGE.Join]] = stmt.args.get("joins")
		if argsJoin:
			hasJoin = True
			tempExpsList.extend(argsJoin)

		# Add the expressions
		if tempExpsList and hasJoin:
			self.addExps(tempExpsList, tb, stmt)

		# get "select" statement, focus on named subqueries
		self.handleSelect(stmt)
	
	def handleUnionOrSelect(self, stmt: Union[SGE.Union, SGE.Select], tb: str):
		if isinstance(stmt, SGE.Select):
			self.handleQuery(stmt, tb)
		else:
			self.handleUnionOrSelect(stmt.this, tb)
			self.handleUnionOrSelect(stmt.expression, tb)

	def handleOneSQL(self, stmt: SGE.Select, tb: str):
		subqueries = stmt.find_all(SGE.Subquery, SGE.CTE)
		for sq in subqueries:
			if sq.alias:
				# If the subquery has an alias, we treat it as the separable query
				self.handleUnionOrSelect(sq.this, sq.alias)
		self.handleUnionOrSelect(stmt, tb)

	def parseOneSQL(self, sql: str) -> None:
		parsed = sqlglot.parse_one(sql, read="sqlite")
		self.full_tree = parsed
		self.handleOneSQL(parsed, const.MAIN_QUERY)

@typechecked
class DimCncptParser:
	"""Acquire all of the dimension expressions in the SQL query. Mainly consider these cases:
	1. The GROUP BY statement.
	2. Expressions in the named Subqueries or CTEs
	"""

	def __init__(self):
		self.exp_list: List[SGE.Expression] = []
		self.exp_str_set: Set[str] = set()
		self.debug_snippets: List[DebugSnippet] = []
		self.full_tree: Optional[SGE.Expression] = None

	def addExp(self, exp: SGE.Group, tb: str, tb_node: SGE.Select):
		expStr = utils.getSQLStr(exp)
		if expStr not in self.exp_str_set:
			self.exp_list.append(exp)
			self.exp_str_set.add(expStr)
		
		# Add debug snippet. Remove having, distinct, order, limit. But set limit=50 to avoid a lot of outputs
		p_select = exp.parent_select.copy()
		p_select.args.pop("having", None)
		p_select.args.pop("distinct", None)
		p_select.args.pop("order", None)
		utils.nodeSelect(p_select, copy.deepcopy(exp.expressions))
		utils.nodeLimit(p_select, const.LIMIT_NUM)
		debug_sc_sql: str = utils.getSelfContainedSQL(p_select, self.full_tree)
		self.debug_snippets.append(DebugSnippet(
			exp_str = expStr,
			debug_sql = [debug_sc_sql],
			clause = "group",
			subquery_name = tb,
			subquery_sql = utils.getSQLStr(tb_node)
		))

	def clearExps(self):
		self.exp_list = []
		self.exp_str_set = set()
		self.debug_snippets = []
		self.full_tree = None

	def handleSelect(self, stmt: SGE.Select):
		exps = stmt.expressions
		for _exp in exps:
			exp: SGE.Expression = _exp
			col_alias: str = ""
			if isinstance(exp, SGE.Alias):
				col_alias = exp.alias
				exp = exp.this
			if isinstance(exp, SGE.Column) or isinstance(exp, SGE.Star):
				continue
			while isinstance(exp, SGE.Subquery) or isinstance(exp, SGE.Paren):
				exp = exp.this
			if col_alias and isinstance(exp, (SGE.Select, SGE.Union)):
				self.handleUnionOrSelect(exp, col_alias)

	def handleQuery(self, stmt: SGE.Select, tb: str):
		# get "group" statement
		argsGroup: Optional[SGE.Group] = stmt.args.get("group")
		if argsGroup:
			self.addExp(argsGroup, tb, stmt)

		# get "select" statement, focus on named subqueries
		self.handleSelect(stmt)

	def handleUnionOrSelect(self, stmt: Union[SGE.Union, SGE.Select], tb: str):
		if isinstance(stmt, SGE.Select):
			self.handleQuery(stmt, tb)
		else:
			self.handleUnionOrSelect(stmt.this, tb)
			self.handleUnionOrSelect(stmt.expression, tb)

	def handleOneSQL(self, stmt: SGE.Select, tb: str):
		subqueries = stmt.find_all(SGE.Subquery, SGE.CTE)
		for sq in subqueries:
			if sq.alias:
				# If the subquery has an alias, we treat it as the separable query
				self.handleUnionOrSelect(sq.this, sq.alias)
		self.handleUnionOrSelect(stmt, tb)

	def parseOneSQL(self, sql: str) -> None:
		"""The entry of parsing"""

		parsed = sqlglot.parse_one(sql, read="sqlite")
		self.full_tree = parsed
		self.handleOneSQL(parsed, const.MAIN_QUERY)

@typechecked
class OutCncptParser:
	"""Acquire all of the output expressions in the SQL query. Mainly consider these cases:
	1. The ORDER BY statement
	2. The LIMIT statement.
	3. The DISTINCT keyword.
	4. Expressions in the named Subqueries or CTEs
	"""

	def __init__(self):
		self.exp_str_set: Set[str] = set()
		self.debug_snippets: List[DebugSnippet] = []
		self.full_tree: Optional[SGE.Expression] = None

	# def canConsiderSelect(self, exps: List[SGE.Expression]) -> bool:
	# 	if len(exps) < 2:
	# 		return False
	# 	res: bool = True
	# 	for _exp in exps:
	# 		exp: SGE.Expression = _exp
	# 		if isinstance(exp, SGE.Alias):
	# 			exp = exp.this
	# 		if not isinstance(exp, SGE.Column):
	# 			res = False
	# 			break	 
	# 	return res

	def addExp(self, exp: Union[SGE.Distinct, SGE.Order, SGE.Limit], clause: Literal["order", "limit", "distinct"], tb: str, tb_node: SGE.Select):
		exp_str = utils.getSQLStr(exp)
		self.exp_str_set.add(exp_str)
		debug_sql: List[str] = []
		# If it is "distinct", add debug snippet. Remove order, limit.
		if clause == "distinct":
			# For p_select
			p_select = exp.parent_select.copy()
			p_select.args.pop("order", None)
			p_select.args.pop("limit", None)
			# Another query without distinct
			p_no_distinct = p_select.copy()
			p_no_distinct.args.pop("distinct", None)
			wo_sc = utils.getSelfContainedSQL(p_no_distinct, self.full_tree)
			w_sc = utils.getSelfContainedSQL(p_select, self.full_tree)
			debug_sql = self.getRowNumDetSQL(w_sc, wo_sc)
		# If it is "order", add debug snippet. Remove limit.
		elif clause == "order":
			# For p_select
			p_select = exp.parent_select.copy()
			p_select.args.pop("limit", None)
			# Another query without order
			p_no_order = p_select.copy()
			p_no_order.args.pop("order", None)
			w_sc = utils.getSelfContainedSQL(p_select, self.full_tree)
			wo_sc = utils.getSelfContainedSQL(p_no_order, self.full_tree)
			debug_sql = self.getRowNumDetSQL(w_sc, wo_sc)
		# If it is "limit"
		else:
			# For p_select
			p_select = exp.parent_select.copy()
			# Another query without limit
			p_no_limit = p_select.copy()
			p_no_limit.args.pop("limit", None)
			w_sc = utils.getSelfContainedSQL(p_select, self.full_tree)
			wo_sc = utils.getSelfContainedSQL(p_no_limit, self.full_tree)
			debug_sql = self.getRowNumDetSQL(w_sc, wo_sc)
		self.debug_snippets.append(DebugSnippet(
			exp_str = exp_str,
			debug_sql = debug_sql,
			clause = clause,
			subquery_name = tb,
			subquery_sql = utils.getSQLStr(tb_node)
		))

			
	def getRowNumDetSQL(self, sql_w_clause: str, sql_wo_clause: str, dialect: str = "sqlite") -> List[str]:
		"""w: with clause, wo: without clause"""
		
		temp_table_w: str = "__temp_rownumdet_w__"
		temp_table_wo: str = "__temp_rownumdet_wo__"
		subquery_w: SGE.Expression = sqlglot.parse_one(sql_w_clause, read=dialect)
		subquery_wo: SGE.Expression = sqlglot.parse_one(sql_wo_clause, read=dialect)
		
		# 1.2. DROP TABLE IF EXISTS
		drop_stmt_w: str = f"DROP TABLE IF EXISTS {temp_table_w}"
		drop_stmt_wo: str = f"DROP TABLE IF EXISTS {temp_table_wo}"
		
		# 3.4. CREATE TEMP TABLE AS
		create_stmt_w = SGE.Create(
			this=SGE.Table(this=temp_table_w),
			kind="TABLE",
			properties=SGE.Properties(expressions=[
				SGE.TemporaryProperty()
			]),
			expression=subquery_w
		)
		create_stmt_wo = SGE.Create(
			this=SGE.Table(this=temp_table_wo),
			kind="TABLE",
			properties=SGE.Properties(expressions=[
				SGE.TemporaryProperty()
			]),
			expression=subquery_wo
		)

		# 5.6. Sample data
		sample_stmt_w: str = f"SELECT * FROM {temp_table_w} LIMIT {const.LIMIT_NUM}"
		sample_stmt_wo: str = f"SELECT * FROM {temp_table_wo} LIMIT {const.LIMIT_NUM}"


		# 7.8. Row numbers
		rownum_stmt_w: str = f"""SELECT COUNT(*) AS rows FROM {temp_table_w}"""
		rownum_stmt_wo: str = f"""SELECT COUNT(*) AS rows FROM {temp_table_wo}"""
		
		return [
			drop_stmt_w,
			drop_stmt_wo,
			create_stmt_w.sql(dialect=dialect),
			create_stmt_wo.sql(dialect=dialect),
			sample_stmt_w,
			sample_stmt_wo,
			rownum_stmt_w,
			rownum_stmt_wo
		]


	def clearExps(self):
		self.exp_str_set = set()
		self.debug_snippets = []
		self.full_tree = None

	# @TODO: Think about whether we need this function
	# def canConsiderOrder(self, exps: List[SGE.Ordered]) -> bool:
	# 	res: bool = True
	# 	for exp in exps:
	# 		if not isinstance(exp.this, SGE.Column):
	# 			res = False
	# 			break
	# 	return res

	def handleSelect(self, stmt: SGE.Select):
		exps = stmt.expressions

		# @ TODO: We don't consider consecutive columns
		# if self.canConsiderSelect(exps):
		# 	expsStrList: List[str] = [utils.getSQLStr(exp) for exp in exps]
		# 	expsStr: str = ", ".join(expsStrList)
		# 	self.exp_str_set.add(expsStr)
		# 	return

		for _exp in exps:
			exp: SGE.Expression = _exp
			col_alias: str = ""
			if isinstance(exp, SGE.Alias):
				col_alias = exp.alias
				exp = exp.this
			if isinstance(exp, SGE.Column) or isinstance(exp, SGE.Star):
				continue
			while isinstance(exp, SGE.Subquery) or isinstance(exp, SGE.Paren):
				exp = exp.this
			if col_alias and isinstance(exp, (SGE.Select, SGE.Union)):
				self.handleUnionOrSelect(exp, col_alias)

	def handleDistinct(self, stmt: SGE.Distinct, tb: str, tb_node: SGE.Select):
		self.addExp(stmt, "distinct", tb, tb_node)

	def handleOrder(self, stmt: SGE.Order, tb: str, tb_node: SGE.Select):
		# exps = stmt.expressions
		# if self.canConsiderOrder(exps):
		# expsStrList: List[str] = [utils.getSQLStr(exp) for exp in exps]
		# expsStr: str = ", ".join(expsStrList)
		self.addExp(stmt, "order", tb, tb_node)

	def handleLimit(self, stmt: SGE.Limit, tb: str, tb_node: SGE.Select):
		self.addExp(stmt, "limit", tb, tb_node)

	def handleQuery(self, stmt: SGE.Select, tb: str):
		# get "select" statement, focus on named subqueries
		self.handleSelect(stmt)

		# get "distinct" statement
		argsDistinct: Optional[SGE.Distinct] = stmt.args.get("distinct")
		if argsDistinct:
			self.handleDistinct(argsDistinct, tb, stmt)

		# get "order by" statement
		argsOrder: Optional[SGE.Order] = stmt.args.get("order")
		if argsOrder:
			self.handleOrder(argsOrder, tb, stmt)

		# get "limit" statement
		argsLimit: Optional[SGE.Limit] = stmt.args.get("limit")
		if argsLimit:
			self.handleLimit(argsLimit, tb, stmt)

	def handleUnionOrSelect(self, stmt: Union[SGE.Union, SGE.Select], tb: str):
		if isinstance(stmt, SGE.Select):
			self.handleQuery(stmt, tb)
		else:
			self.handleUnionOrSelect(stmt.this, tb)
			self.handleUnionOrSelect(stmt.expression, tb)

	def handleOneSQL(self, stmt: SGE.Select, tb: str):
		subqueries = stmt.find_all(SGE.Subquery, SGE.CTE)
		for sq in subqueries:
			if sq.alias:
				# If the subquery has an alias, we treat it as the separable query
				self.handleUnionOrSelect(sq.this, sq.alias)
		self.handleUnionOrSelect(stmt, tb)

	def parseOneSQL(self, sql: str) -> None:
		parsed = sqlglot.parse_one(sql, read="sqlite")
		self.full_tree = parsed
		self.handleOneSQL(parsed, const.MAIN_QUERY)

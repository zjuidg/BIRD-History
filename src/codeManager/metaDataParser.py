import copy
import sqlglot.expressions as SGE
from typing import List, Optional, Tuple, Dict, Union
from typeguard import typechecked

from ..auxiliary import dataType as dt
from ..auxiliary import utils as utils
from ..debugger import debugger

@typechecked
class MetaDataParser:
	def __init__(self, db_schemas: Dict[str, dt.TableLvProfile]):
		self.db_schemas: Dict[str, dt.TableLvProfile] = db_schemas
		self.table_columns: Dict[str, List[str]] = {}  # table_name -> list of column names
		self.table_alias_map: Dict[str, str] = {}  # table alias -> table name
		self.sql: str = ""
	
	def tableNameStmt(self, stmt: SGE.Table) -> None:
		if stmt.name not in self.db_schemas:
			return

		self.table_alias_map[stmt.name] = stmt.name # Handle case where alias is not provided
		if stmt.name not in self.table_columns:
			self.table_columns[stmt.name] = [] # @TODO: 
		if stmt.alias:
			if stmt.alias in self.table_alias_map and self.table_alias_map[stmt.alias] != stmt.name:
				debugger.warning(f"Alias {stmt.alias} already exists in table_alias_map, overwriting. Current table: {stmt.name}. Current SQL: {self.sql}")
			self.table_alias_map[stmt.alias] = stmt.name

	def fromStmt(self, stmt: SGE.From) -> None:
		fromthis: SGE.Expression = stmt.this
		if isinstance(fromthis, SGE.Table):
			self.tableNameStmt(fromthis)

	def joinStmts(self, joinStmts: List[SGE.Join]) -> None:
		for joinStmt in joinStmts:
			jointhis: SGE.Expression = joinStmt.this
			if isinstance(jointhis, SGE.Table):
				self.tableNameStmt(jointhis)

	def selectFull(self, stmt: SGE.Select) -> None:
		argsFrom: Optional[SGE.From] = stmt.args.get("from")
		if argsFrom:
			self.fromStmt(argsFrom)
		
		argsJoin: Optional[List[SGE.Join]] = stmt.args.get("joins")
		if argsJoin:
			self.joinStmts(argsJoin)

	def handleUnionOrSelect(self, stmt: Union[SGE.Select, SGE.Union, SGE.Intersect, SGE.Except]):
		if isinstance(stmt, SGE.Select):
			self.selectFull(stmt)
		else:
			self.handleUnionOrSelect(stmt.this)
			self.handleUnionOrSelect(stmt.expression)

	def handleOneSQL(self, stmt: Union[SGE.Select, SGE.Union, SGE.Intersect, SGE.Except]):
		subqueries = stmt.find_all(SGE.Subquery, SGE.CTE)
		for sq in subqueries:
			self.handleUnionOrSelect(sq.this)
		self.handleUnionOrSelect(stmt)

	def clear(self) -> None:
		self.table_columns.clear()
		self.table_alias_map.clear()
		self.sql = ""

	def parse(self, sql: str) -> dt.SchemaMetaInfo:
		self.clear()
		self.sql = sql
		stmt = utils.sqlStr2Tree(sql)
		self.handleOneSQL(stmt)
		meta_res = dt.SchemaMetaInfo(
			table_columns = copy.deepcopy(self.table_columns),
			table_alias_map = copy.deepcopy(self.table_alias_map)
		)
		self.clear()
		return meta_res
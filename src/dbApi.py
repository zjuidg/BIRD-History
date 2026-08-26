import json
import atexit
import sqlite3
import traceback
import pandas as pd
from pathlib import Path
from typing import List, Dict, Any, Optional, Union, Tuple, Literal
from typeguard import typechecked
from multiprocessing import Process, Pool, cpu_count

from .auxiliary import dataType as dt
from .auxiliary import constant as const
from .auxiliary import utils
from .debugger import debugger

_pool = None

def _cleanup_pool():
    """Clean up global process pool"""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool.join()
        _pool = None

def _get_pool():
	"""Get or create global process pool"""
	global _pool
	if _pool is None:
		num_processes = min(const.MAX_CPU_COUNT, cpu_count() - 1)
		_pool = Pool(processes=num_processes)  # Can be adjusted based on CPU core count
		atexit.register(_cleanup_pool)
	return _pool

def _worker_with_result(args):
	"""Process pool worker function that returns results directly without using Queue"""
	db_path, sql = args
	try:
		conn = sqlite3.connect(db_path)
		cursor = conn.cursor()
		cursor.execute(sql)
		result = cursor.fetchall()
		description = list(cursor.description)
		conn.close()
		return ('success', result, description)
	except Exception as e:
		if conn:
			conn.close()
		return ('error', str(e), None)

@typechecked
def openDescriptionFile(filepath: str, ddl: Dict[str, Dict[str, Any]]) -> str:
    res: str = ""
    if not filepath.endswith('.csv'):
        raise ValueError("File must be a CSV file.")
    try:
        df = pd.read_csv(filepath, encoding='utf-8')
        for idx, row in df.iterrows():
            if row['original_column_name'] not in ddl:
                raise ValueError(f"Column {row['original_column_name']} not found in the DDL. DDL has {list(ddl.keys())}.")
            
            coldef = ddl[row['original_column_name']]
            pk_str = 'primary key, ' if coldef['primary_key'] else ''
            notnull_str = 'not null, ' if coldef['not_null'] and not coldef["primary_key"] else ''
            dflt_str = f'default value: {coldef["default_value"]}, ' if coldef['default_value'] is not None else ''

            res += f"""{'"' + row['original_column_name'] + '"'} ({pk_str}{notnull_str}type: {coldef['type']}, {dflt_str}description: {row['column_description']})\n"""

            if pd.isna(row['value_description']):
                continue
            res += f"  - Value description:\n"
            vdes = str(row['value_description']).split('\n')
            for v in vdes:
                res += f"    - {v.strip()}\n"
    except Exception as e:
        raise RuntimeError(f"Failed to read the file {filepath}: {e}")
    return res.strip()

@typechecked
class DBApi:
	def __init__(self) -> None:
		# db_path is the path with .sqlite suffix
		self.db_path: Optional[str] = None

		# Cache
		self.db_all_description_cache: Optional[List[dt.TableDescrip]] = None

	@property
	def schema_path(self) -> Optional[str]:
		if not self.db_path or not Path(self.db_path).exists():
			return None
		return str(Path(self.db_path).parent / "database_description")
	
	@property
	def know_folder_path(self) -> Optional[str]:
		if not self.db_path or not Path(self.db_path).exists():
			return None
		return str(Path(self.db_path).parent / "knowledge")

	@staticmethod
	def listDB(db_root_path: str) -> List[dt.DBInfo]:
		databases: List[dt.DBInfo] = []
		databases_path = Path(db_root_path)
		for subdir in databases_path.iterdir():
			if not subdir.is_dir():
				continue
			for file in subdir.iterdir():
				if not file.suffix == '.sqlite':
					continue
				db_name = file.stem
				databases.append(dt.DBInfo(
                    name=db_name,
                    db_folder=subdir.name,
                    db_filepath=str(file)
                ))
		return databases

	def checkDBPath(self) -> None:
		if not self.db_path:
			raise ValueError("[DBApi.checkDBPath] Database path is not set.")
		if not Path(self.db_path).exists():
			raise ValueError(f"[DBApi.checkDBPath] Database path {self.db_path} does not exist.")

	def setDBPath(self, db_path: Optional[str]) -> None:
		# Clear cache first
		if self.db_path != db_path:
			self.db_all_description_cache = None

		# Set db_path
		self.db_path = db_path
		if self.db_path:
			if not Path(self.schema_path).exists():
				raise ValueError(f"[DBApi.setDBPath] Schema path {self.schema_path} does not exist.")

	def getAllTableSQLStr(self) -> str:
		return "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
	
	def getAllColumnsSQLStr(self, table_name: str) -> str:
		return f'PRAGMA table_info("{table_name}");'

	def getOriginSchema(self, num_unique_val: int = 5) -> Dict[str, dt.TableLvProfile]:
		is_success, tables, _description = self.executeSql(self.getAllTableSQLStr())
		origin_schema = {}
		for table in tables:
			table_name = table[0]
			is_success, columns, _description = self.executeSql(self.getAllColumnsSQLStr(table_name))
			column_profiles = []
			for col in columns:
				cid, name, col_type, notnull, dflt_value, pk = col
				unique_values: Optional[List[Optional[str]]] = None
				min_val: Union[None, int, float, str] = None
				max_val: Union[None, int, float, str] = None
				# Query to get unique values for the column
				if col_type == "TEXT":
					is_success, unique_vals, _description = self.executeSql(f'SELECT DISTINCT "{name}" FROM "{table_name}" LIMIT {num_unique_val};')
					unique_values = [val[0] for val in unique_vals] if unique_vals else None
				elif col_type in ["INTEGER", "REAL", "DATETIME", "DATE"]:
					is_success, min_max, _description = self.executeSql(f'SELECT MIN("{name}"), MAX("{name}") FROM "{table_name}";')
					min_val, max_val = min_max[0]
				elif col_type in ["NULL"]:
					pass
				else:
					debugger.warning(f"[getOriginSchema] Unsupported column type {col_type} for column {name} in table {table_name}. Skipping unique values and min/max calculations.")
				column_profile = dt.ColumnLvProfile(
					column_name=name,
					data_type=col_type,
					is_primary_key=bool(pk),
					is_nullable=bool(notnull),
					unique_values=unique_values,
					min_value=min_val,
					max_value=max_val
				)
				column_profiles.append(column_profile)
			origin_schema[table_name] = dt.TableLvProfile(
				table_name=table_name,
				column_profiles=column_profiles
			)
		
		return origin_schema
	
	def cmpSQLRes(self, sql1: str, sql2: str, first_n: int = 5) -> Tuple[bool, List[List[Any]], List[List[Any]]]:
		try:
			success1, res1, _description1 = self.executeSqlWithTimeout(sql1, const.DB_API_TIMEOUT)
			if not success1:
				raise sqlite3.Error(res1[0])

			success2, res2, _description2 = self.executeSqlWithTimeout(sql2, const.DB_API_TIMEOUT)
			if not success2:
				raise sqlite3.Error(res2[0])

			res1_first_n_tuple = res1[:first_n]
			res2_first_n_tuple = res2[:first_n]
			res1_first_n = [[val for val in row] for row in res1_first_n_tuple]
			res2_first_n = [[val for val in row] for row in res2_first_n_tuple]

			if len(res1) != len(res2):
				return False, res1_first_n, res2_first_n
			for row1, row2 in zip(res1, res2):
				if len(row1) != len(row2):
					return False, res1_first_n, res2_first_n
				for val1, val2 in zip(row1, row2):
					if val1 != val2:
						return False, res1_first_n, res2_first_n
			return True, [], []
		except sqlite3.Error as e:
			debugger.error(f"SQL execution error: {e}")
			return False, [], []

	def executeSql(self, sql: str) -> Tuple[bool, List[Any], List[tuple]]:
		"""The fast version of executeSqlWithTimeout. Do not include process switching time."""
		self.checkDBPath()
		is_success: bool = True
		result: List[Any] = []
		description: List[tuple] = []
		conn = None
		try:
			conn = sqlite3.connect(self.db_path)
			cursor = conn.cursor()
			cursor.execute(sql)
			result = cursor.fetchall()
			description = list(cursor.description)
			conn.close()
			is_success = True
		except Exception as e:
			is_success = False
			if conn:
				conn.close()
			result = [f"SQL execution error: {str(e)}\n{traceback.format_exc()}"]
			description = []
		return is_success, result, description

	def executeMultiSql(self, sql_no_res: List[str], sql_with_res: List[str]) -> Tuple[bool, List[Tuple[List[Any], List[tuple]]]]:
		"""Multiple queries must be submitted in one connection. E.g. temp tables"""
		self.checkDBPath()
		is_success: bool = True
		collection: List[Tuple[List[Any], List[tuple]]] = []
		conn = None
		try:
			conn = sqlite3.connect(self.db_path)
			cursor = conn.cursor()
			for sql in sql_no_res:
				cursor.execute(sql)
			for sql in sql_with_res:
				result: List[Any] = []
				description: List[tuple] = []
				cursor.execute(sql)
				result = cursor.fetchall()
				description = list(cursor.description)
				collection.append((result, description))
			conn.close()
			is_success = True
		except Exception as e:
			is_success = False
			if conn:
				conn.close()
			collection = [([f"SQL execution error: {str(e)}\n{traceback.format_exc()}"], [])]
		return is_success, collection

	def executeSqlWithTimeout(self, sql: str, timeout: int) -> Tuple[bool, List[Any], List[tuple]]:
		self.checkDBPath()
		pool = _get_pool()
		try:
			async_result = pool.apply_async(_worker_with_result, ((self.db_path, sql),))
			status, result, description = async_result.get(timeout=timeout)
			if status == 'error':
				return False, ["Error in _worker: " + result], []
			return True, result, description
		except Exception as e:
			return False, [f"SQL execution error: {str(e)}\n{traceback.format_exc()}"], []

	def getDDL(self) -> Dict[str, Dict[str, Dict[str, Any]]]:
		conn = sqlite3.connect(self.db_path)
		cursor = conn.cursor()
		cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
		tables = cursor.fetchall()
		tables_names = [table[0] for table in tables]
		# Get column names and types for each table
		ddl_statements: Dict[str, Dict[str, Dict[str, Any]]] = {}
		for table in tables_names:
			cursor.execute(f'PRAGMA table_info("{table}");')
			columns = cursor.fetchall()
			# Build CREATE TABLE statement
			column_definitions: Dict[str, Dict[str, Any]] = {}
			for col in columns:
				cid, name, col_type, notnull, dflt_value, pk = col
				col_def: Dict[str, Any] = {
					"name": name,
					"type": col_type,
					"primary_key": not not pk,
					"not_null": not not notnull,
					"default_value": dflt_value,
				}
				column_definitions[name] = col_def
			ddl_statements[table] = column_definitions
		cursor.close()
		conn.close()
		return ddl_statements
	
	def getAllDescriptions(self) -> List[dt.TableDescrip]:
		self.checkDBPath()
		if not Path(self.schema_path).is_dir():
			raise ValueError("Provided path is not a directory.")

		# Apply cache first
		if self.db_all_description_cache is not None:
			return self.db_all_description_cache

		descriptions: List[dt.TableDescrip] = []
		ddls = self.getDDL()

		# for filename in os.listdir(descrip_folder):
		for filename in Path(self.schema_path).iterdir():
			if filename.suffix == '.csv':
				try:
					tab_name = filename.stem # Remove '.csv' from filename
					if tab_name not in ddls:
						raise ValueError(f"Table {tab_name} not found in the database DDL. DDL has {list(ddls.keys())}.")
					description = openDescriptionFile(str(filename), ddls[tab_name])
					descriptions.append({
						"tablename": tab_name,
						"description": description
					})
				except Exception as e:
					debugger.error(f"Error processing file {filename}: {e}")
		
		# Update cache
		self.db_all_description_cache = descriptions
		return descriptions
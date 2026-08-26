import json
import traceback
import sqlglot
import sqlglot.expressions as SGE
from typing import List, Dict, Optional, Tuple, Union, Literal, Callable, Any, Set
from typeguard import typechecked

# Don't import Literal from sqlglot.expressions, it will cause import conflict with typing.Literal!
from ..debugger import debugger
from . import dataType as dt

# Do not change the placing order of these items! Because we will use the index.
# If you really need to change the list, you may append items to the tail.
# TODO: "remove_quota", "trim_all_space"

@typechecked
def parseFileName(filename: str) -> int:
    question_id: int = -1
    if not filename.startswith("query_") or not filename.endswith(".sql"):
        raise ValueError(f"[parseFileName] Invalid filename format: {filename}")
    question_id = int(filename[6:-4])  # Remove "query_" prefix and ".sql" suffix
    return question_id

@typechecked
def obj2FmtJson(obj: Any) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False)

@typechecked
def getSQLStr(exp: SGE.Expression, dialect: str = "sqlite", pretty: bool = False) -> str:
    return exp.sql(dialect) if not pretty else exp.sql(dialect, pretty=True)

@typechecked
def sqlStr2Tree(sql: str, dialect: str = "sqlite") -> SGE.Expression:
    return sqlglot.parse_one(sql, read=dialect)

@typechecked
def formatSQLStr(sql: str, dialect: str = "sqlite", pretty: bool = True) -> str:
    """
    Format the SQL string using sqlglot's parse_one function.
    """
    try:
        parsed = sqlStr2Tree(sql, dialect)
        content = parsed.sql(dialect, pretty=pretty)
        content = content.strip()
        content = content + ';' if not content.endswith(';') else content
        return content
    except Exception as e:
        debugger.error(f"Error formatting SQL: {e}")
        return sql

@typechecked
def cleanJsonResponse(text: str) -> str:
    text = text.strip()
    if text.startswith('```json'):
        text = text[7:]
    elif text.startswith('```'):
        text = text[3:]
    if text.endswith('```'):
        text = text[:-3]
    return text.strip()

@typechecked
def replaceSpecial(input_str: str) -> str:
    """Format strings when writing code, need to escape double quotes (") 
    since the code uses same character, single quotes are fine (')"""
    res = input_str.replace('\\', '\\\\').replace('"', '\\"')
    return res

@typechecked
def findInArray(arr: List[Dict[str, str]], key: str, value: str) -> bool:
    for item in arr:
        if item.get(key) == value:
            return True
    return False

@typechecked
def findIdxInArray(arr: List[Dict[str, Any]], fn: Callable[[Dict[str, Any]], bool]) -> int:
    for i, item in enumerate(arr):
        if fn(item):
            return i
    return -1

@typechecked
def toCamelCase(s: str) -> str:
    s = s.lower()
    split_res = s.split("_")
    if len(split_res) == 1:
        return s
    else:
        return split_res[0] + "".join(word.capitalize() for word in split_res[1:])

@typechecked
def checkValidDB(know_base: Union[List[dt.SQLStmtKnow], List[dt.SQLStmtKnowV2]], db_id: str, target_filename: str) -> bool:
    knowbase_idx = findIdxInArray(know_base, lambda x: x['filename'] == target_filename)
    if knowbase_idx == -1:
        debugger.warning(f"""[checkValidDB] Filename "{target_filename}" not found in know_base.\n{traceback.format_stack()}""")
        return False
    if know_base[knowbase_idx]["db_id"] != db_id:
        return False
    return True

@typechecked
def nodeSelectAppend(node: SGE.Select, ins_exps: List[SGE.Expression]) -> None:
    node.select(*ins_exps, append=True, dialect="sqlite", copy=False)

@typechecked
def nodeSelect(node: SGE.Select, ins_exps: List[SGE.Expression]) -> None:
    node.select(*ins_exps, append=False, dialect="sqlite", copy=False)

@typechecked
def nodeWhere(node: SGE.Select, exp: SGE.Expression) -> None:
    node.where(exp, append=False, dialect="sqlite", copy=False)

@typechecked
def nodeHaving(node: SGE.Select, exp: SGE.Expression) -> None:
    node.having(exp, append=False, dialect="sqlite", copy=False)

@typechecked
def nodeLimit(node: SGE.Select, limit_num: int) -> None:
    node.limit(limit_num, dialect="sqlite", copy=False)

@typechecked
def _extractTableReferences(node: SGE.Expression) -> Set[str]:
    """Extract all table names referenced in the node"""
    tables = set()
    
    # Traverse all Table nodes
    for table_node in node.find_all(SGE.Table):
        if table_node.name:
            tables.add(table_node.name.lower())
    
    # Traverse all Identifier nodes (may be table alias references)
    for identifier in node.find_all(SGE.Identifier):
        if identifier.parent and isinstance(identifier.parent, SGE.Column):
            # This is the table name part in column references
            if identifier.parent.table:
                tables.add(identifier.parent.table.lower())
    
    # Handle cases where table names are directly referenced in IN clauses
    # For example: column IN table_name or column IN (SELECT ... FROM table_name)
    for in_node in node.find_all(SGE.In):
        # Check the right-hand side expression of the IN clause
        node_field = in_node.args.get("field")
        if isinstance(node_field, SGE.Column):
            tables.add(node_field.name.lower())

    return tables

@typechecked
def _collectCtesFromWith(with_clause: SGE.With) -> Dict[str, SGE.CTE]:
    """Collect all CTE definitions from the WITH clause"""
    ctes = {}
    if with_clause and with_clause.expressions:
        for cte in with_clause.expressions:
            if isinstance(cte, SGE.CTE) and cte.alias:
                ctes[cte.alias.lower()] = cte
    return ctes

@typechecked
def _resolveCteDependencies(needed_ctes: Set[str], all_ctes: Dict[str, SGE.CTE]) -> List[SGE.CTE]:
    """Resolve CTE dependencies and return a list of CTEs ordered by dependency"""
    resolved = []
    resolved_names = set()
    
    def resolve_cte(cte_name: str):
        if cte_name in resolved_names or cte_name not in all_ctes:
            return
        
        cte = all_ctes[cte_name]
        # Find other CTEs that this CTE depends on
        cte_tables = _extractTableReferences(cte)
        
        # First resolve dependent CTEs
        for dep_table in cte_tables:
            if dep_table in all_ctes and dep_table not in resolved_names:
                resolve_cte(dep_table)
        
        # Then add the current CTE
        resolved.append(cte)
        resolved_names.add(cte_name)
    
    # Resolve all needed CTEs
    for cte_name in needed_ctes:
        resolve_cte(cte_name)
    
    return resolved

@typechecked
def getSelfContainedSQL(subquery: Union[SGE.Select, SGE.Union], full_tree: Union[SGE.Select, SGE.Union]) -> str:
    """Add the CTE definition of the subquery to avoid compile errors"""
    """
    Given a subquery and the complete query tree, return a self-contained SQL with necessary CTE definitions.
    
    Args:
        subquery: The subquery to extract
        full_tree: The complete query tree containing CTE definitions
    
    Returns:
        Self-contained SQL string
    """
    
    # 1. Extract table names referenced in the subquery
    referenced_tables = _extractTableReferences(subquery)
    
    # 2. Find all CTE definitions within the subquery's scope
    # available_ctes = _findAllCtesInScope(full_tree, subquery)
    all_ctes = {}
    if isinstance(full_tree, SGE.Select) and full_tree.args.get("with"):
        with_clause = full_tree.args["with"]
        all_ctes = _collectCtesFromWith(with_clause)
    
    # 3. Determine needed CTEs (referenced by subquery and defined in scope)
    needed_cte_names = referenced_tables.intersection(set(all_ctes.keys()))
    
    # 4. Resolve CTE dependencies
    ordered_ctes = _resolveCteDependencies(needed_cte_names, all_ctes)

    # 5. Build the final SQL
    if not ordered_ctes:
        # No CTEs needed, return the subquery directly
        return getSQLStr(subquery)
    
    # Create WITH clause
    with_clause = SGE.With(expressions=ordered_ctes)
    
    # Create new SELECT statement with WITH clause
    new_select = subquery.copy()
    new_select.set("with", with_clause)

    return getSQLStr(new_select)  

@typechecked
def descrip2List(description: List[tuple]) -> List[str]:
    """
    It is like: [('atom_id', None, None, None, None, None, None), ('molecule_id', None, None, None, None, None, None), ('element', None, None, None, None, None, None), ('molecule_id:1', None, None, None, None, None, None), ('label', None, None, None, None, None, None)] --> ["atom_id", "molecule_id", "element", "molecule_id:1", "label"]
    """
    return [item[0] for item in description]
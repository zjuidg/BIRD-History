import json
import sqlite3
from typeguard import typechecked
from typing import Dict, List, Literal, Any, Optional, Union

from ..auxiliary import constant as const
from ..auxiliary import dataType as dt
from ..auxiliary import utils as utils
from ..debugger import debugger

@typechecked
def instENK_v1() -> str:
    inst = f"""Suppose you are building a knowledge base of a database platform from existing SQL scripts to enhance NL2SQL performance. You are given a **{const.PH_SQL}** and **{const.PH_SCHEMAS}**. Your task is to extract domain knowledge from the {const.PH_SQL}. Such knowledge should be easily understandable by humans and easily searchable by machines.

## Instructions

(Inst. 1) Generate an NL description of the {const.PH_SQL} according to the {const.PH_SCHEMAS} provided. The description should clearly tell the query task but do not include step-by-step data transformation details.
(Inst. 2) Identify concepts which is the knowledge to solve the query task. You can think of concepts from the four aspects: table (i.e. which tables are involved, corresponding to the FROM and JOIN clauses), condition (i.e. which filters are applied, corresponding to the WHERE and HAVING clauses), dimension (i.e. the results are grouped by which columns, corresponding to the GROUP BY clause), and calculation (i.e. which aggregations, transformations are applied, corresponding to the SELECT and ORDER BY clause). Each concept consists of name, alias, type, and description. The concept name can explicitly or implicitly come from NL description of the SQL. Think of 0-3 aliases of the concept name so that the concept can be more easily searched. Note that not all types of concepts are required.
Some examples of the concept description:
- "Eligible free rate for K-12 = `Free Meal Count (K-12)` / `Enrollment (K-12)`"
- "Charter schools refers to `Charter School (Y/N)` = 1 in the table fprm"


Output in JSON format like:\n\n"""

    json_format = """```json
{
    "nl_description": "<Use one or several imperative sentences to describe the query task>",
    "concepts": [
        {
            "name": "<A noun phrase consists of one or several words>",
            "alias": ["<Also A noun phrase that has the same meaning of the concept name>", ...],
            "type": "<One of the four types: table, condition, dimension, calculation>",
            "description": "A short NL sentence to explain the concept, or a pseudocode-like formula"
        },
        ...
    ]
}
```"""
    return inst + json_format

@typechecked
def instENK_v2(concept_num: int = 5) -> str:
    inst = f"""You are given a **{const.PH_SQL}** and **{const.PH_SCHEMAS}**. Your task is to extract concepts as domain knowledge from the **{const.PH_SQL}**. Such concepts should be easily understandable by humans and easily searchable by machines.

## Instructions

(Inst. 1) Generate an NL description of the **{const.PH_SQL}** according to the **{const.PH_SCHEMAS}** provided. The description should clearly tell the query task but do not include step-by-step data transformation details. Example: "List the team names which have at least 3 all-star players."
(Inst. 2) Identify concepts which is the knowledge to solve the query task. Each concept consists of name, alias, type, description, and sql_substring. The concept name can explicitly or implicitly come from NL description of Inst. 1. Think of 0-3 aliases of the concept name so that the concept can be more easily searched. Extract no more than {concept_num} concepts. If you think there are many concepts, prioritize the most complicated ones. You can think of concepts from the five aspects:
1. Schemas. How to link schemas (i.e. tables, columns) with entities in the natural language query. Usually you can find them in FROM, JOIN statement.
Template: "[Name of entity]" refers to [names of tables/columns].
Example: "Offense point" refers to o_fgm.
2. Calculation. How to calculate a numerical/categorical attribute using arithmetic, aggregation functions or non-aggregation functions. Usually you can find them in SELECT statement.
Template: [name of attribute] = [formula/pseudocode].
Example: percentage of players = Divide(Count(playerID where birthState = 'NY'), Count(playerID)) * 100.
3. Dimension. The granularity of querying. Usually you can find them in GROUP BY statement. When the group by statement is complex (e.g. multiple columns), you can consider such concepts.
Template: Should consider [names of columns] when aggregating [some attributes].
Example: Should consider both playerID and birthDate when aggregating most MVPs. 
4. Condition. Which filters are applied to the data according to modifiers in the natural language query. Usually you can find them in WHERE/HAVING statement.
Template: "[A phrase or word that serves as a modifier]" refers to [formula/pseudocode].
Example: "exceed 75% of defensive rebounds" refers to Divide (dRebounds, rebounds) * 100 > 75"
5. Output. Specify the rows to be shown, the order, whether to deduplicate, etc. Usually you can find them in ORDER BY/LIMIT/DISTINCT statement.
Template: Consider [some modifiers] records.
Example: Consider only 10 distinct records.


Output in JSON format like:\n\n"""

    json_format = """```json
{
    "nl_description": "<Use one or several imperative sentences to describe the query task>",
    "concepts": [
        {
            "name": <Str. An English phrase or word. The phrase should not be too broad (e.g. "output format"). Try to be specific and relevant to the business context (e.g. field goals). If there are several words in a phrase please separate them with whitespace>,
            "alias": <List[str]. Also English phrases or words that are the synonyms of the concept name>,
            "type": <Str. One of the five types: schemas, calculation, dimension, condition, output>,
            "description": <Str. Explain the concept using a short NL sentence. You can refer to the template mentioned above>,
            "sql_substring": <Str. Copy a consecutive substring in the **SQL script** below to illustrate the concept.>
        },
        ...
    ]
}
```"""
    return inst + json_format

@typechecked
def instENK() -> str:
    inst = f"""You are given a **{const.PH_SQL}**, **{const.PH_SCHEMAS}** and a series of **{const.PH_CONCEPTS}** represented in code snippets in the {const.PH_SQL}. Your task is to convert these code-based {const.PH_CONCEPTS} into NL-based {const.PH_CONCEPTS} as the domain knowledge of authoring SQL queries. Such NL-based {const.PH_CONCEPTS} should be easily understandable by humans and easily searchable by machines.

## Instructions

(Inst. 1) Generate an NL description of the **{const.PH_SQL}** according to the **{const.PH_SCHEMAS}** provided. The description should clearly tell the query task but do not include step-by-step data transformation details. Example: "List the team names which have at least 3 all-star players."
(Inst. 2) Given **{const.PH_CONCEPTS}** consisting of idx, type, and sql_substring, generate names, aliases, descriptions of each given concept respectively. The names can explicitly or implicitly come from NL description of Inst. 1. Think of 0-3 synonyms of the concept name as aliases so that the concept can be more easily searched. For descriptions, you can refer to the following templates:
1. Relation: Which tables are involved in the query and how they are connected. Usually you can find them in FROM-JOIN-ON statement.
Template: Should [join type] [Names of tables] on [names of columns] to [purpose].
Example: Should inner join players_teams and player_allstar ON playerID to obtain team ID.
2. Calculation: How to calculate a numerical/categorical attribute using arithmetic, aggregation functions or non-aggregation functions. Usually you can find them in SELECT statement.
Template: [name of attribute] = [formula/pseudocode].
Example: percentage of players = Divide(Count(playerID where birthState = 'NY'), Count(playerID)) * 100.
3. Dimension: The granularity of querying. Usually you can find them in GROUP BY statement.
Template: Should consider [names of columns] when aggregating [some attributes].
Example: Should consider both playerID and birthDate when aggregating most MVPs. 
4. Condition: Which filters are applied to the data according to modifiers in the natural language query. Usually you can find them in WHERE/HAVING statement.
Template: "[A phrase or word that serves as a modifier]" refers to [formula/pseudocode].
Example: "exceed 75% of defensive rebounds" refers to Divide (dRebounds, rebounds) * 100 > 75"
5. Output: Specify the rows to be shown, the order, whether to deduplicate, etc. Usually you can find them in ORDER BY/LIMIT/DISTINCT statement.
Template: Consider [some modifiers] records.
Example: Consider only 10 distinct records.


Output in JSON format like (if **{const.PH_CONCEPTS}** are empty, simply assign an empty list to "concepts" field):\n\n"""

    json_format = """```json
{
    "nl_description": "<Use one or several imperative sentences to describe the query task>",
    "concepts": [
        {
            "idx": <Int. The index of the concept provided>,
            "name": <Str. An English phrase or word. The phrase should not be too broad (e.g. "output format"). Try to be specific and relevant to the business context (e.g. "field goals"). If there are several words in a phrase please separate them with whitespace>,
            "alias": <List[str]. Also English phrases or words that are the synonyms of the concept name>,
            "description": <Str. Explain the concept using a short NL sentence. You can refer to the template mentioned above>,
        },
        ...
    ]
}
```"""
    return inst + json_format

@typechecked
def schemasENK(db_descrips: List[dt.TableDescrip], format_note: bool = False) -> str:
    formatted = "## " + const.PH_SCHEMAS + "\n\n"
    if format_note:
        formatted += "The following are the database schemas with table names and column descriptions. The column descriptions may also contain value descriptions for categorical columns. Note that some columns are quoted with **double quotes** because they contain special characters or spaces in their names. You should **always use double quotes** around such column names when writing SQL queries.\n\n"

    for desc in db_descrips:
        formatted += f"Table: {desc['tablename']}\n"
        formatted += f"Column description:\n{desc['description']}\n\n"
    return formatted.strip()

@typechecked
def schemasENK_v1(db_filepath: str) -> str:
    conn = sqlite3.connect(db_filepath)
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = cursor.fetchall()
    tables_names = [table[0] for table in tables]
    # Get column names and types for each table
    ddl_statements = []
    for table in tables_names:
        cursor.execute(f"PRAGMA table_info({table});")
        columns = cursor.fetchall()
        # Build CREATE TABLE statement
        column_definitions = []
        for col in columns:
            cid, name, col_type, notnull, dflt_value, pk = col
            
            # Start with column name and type
            col_def = f"{name} {col_type}"
            
            # Add PRIMARY KEY constraint
            if pk:
                col_def += " PRIMARY KEY"
            
            # Add NOT NULL constraint
            if notnull and not pk:  # PRIMARY KEY already implies NOT NULL
                col_def += " NOT NULL"
            
            # Add DEFAULT value
            if dflt_value is not None:
                col_def += f" DEFAULT {dflt_value}"
            
            column_definitions.append(col_def)
        
        # Create the full CREATE TABLE statement
        ddl = f"CREATE TABLE {table} (\n    " + ",\n    ".join(column_definitions) + "\n);"
        ddl_statements.append(ddl)
    
    cursor.close()
    conn.close()
    schemas_text = "## " + const.PH_SCHEMAS + "\n\n```sql\n" + "\n\n".join(ddl_statements) + "\n```"
    return schemas_text

@typechecked
def promptENK(full_sql_script: str, db_descrips: List[dt.TableDescrip], parsed_cncpts: List[dt.ConceptGiven]) -> str:
    inst = instENK()
    schemas = schemasENK(db_descrips)
    sql = f"""## {const.PH_SQL}\n\n```sql\n{full_sql_script}\n```"""

    # Shorten the concept to save tokens
    shorten_parsed_cncpts = [
        {
            "idx": c["idx"],
            "type": c["type"],
            "sql_substring": c["sql_substring"]
        } for c in parsed_cncpts
    ]
    cncpt_str = f"""## {const.PH_CONCEPTS}\n\n```json\n{utils.obj2FmtJson(shorten_parsed_cncpts)}\n```"""
    
    res = f"""{inst}\n\n{schemas}\n\n{sql}\n\n{cncpt_str}\n\n## Your output"""
    return res
    
@typechecked
def respENK(response: str, parsed_cncpts: List[dt.ConceptGiven]) -> dt.ExtKnowLLMResp:
    resp = dt.ExtKnowLLMResp(
        nl_description="",
        concepts=[]
    )
    try:
        response_json = json.loads(response)
        nl_descrip = response_json.get("nl_description")
        concepts = response_json.get("concepts")
        if nl_descrip is None or concepts is None:
            raise ValueError("Response does not contain all required fields: 'nl_description' and 'concepts'")
        else:
            resp["nl_description"] = nl_descrip
            for c in concepts:
                idx_in_input = utils.findIdxInArray(parsed_cncpts, lambda x: x["idx"] == c["idx"])
                if idx_in_input == -1:
                    raise ValueError(f"Concept idx {c['idx']} not found in the input parsed concepts")
                c_obj = dt.ConceptLLMResp(
                    idx=c["idx"],
                    name=c["name"],
                    alias=c["alias"],
                    description=c["description"],
                    type=parsed_cncpts[idx_in_input]["type"],
                    sql_substring=parsed_cncpts[idx_in_input]["sql_substring"]
                )
                resp["concepts"].append(c_obj)
    except Exception as e:
        debugger.error(f"Error in respENK: {e}")
    finally:
        return resp

@typechecked
def calSimplifiedSchemaStr(schema: Dict[str, dt.TableLvProfile]) -> str:
    schemas_simplified_str = "## Columns of each table\n\n"
    for table_name, table_profile in schema.items():
        schemas_simplified_str += f"### Columns of Table: {table_name}\n\n"
        for col_profile in table_profile["column_profiles"]:
            schemas_simplified_str += f"- {col_profile['column_name']} ({col_profile['data_type']})\n"
        schemas_simplified_str += "\n"
    return schemas_simplified_str

@typechecked
def promptSchemaExplanation(schema: Dict[str, dt.TableLvProfile], col_aliases: Dict[str, List[dt.ColumnAliasInfo]]) -> Dict[str, str]:
    inst = """Suppose you are building a data dictionary for a database. You are given **Columns of each table**, **Related SQL snippets** as the contextual information and the **Detail schema of a specific table**. Your task is to give natural language descriptions of columns in the specific table. Output in the following JSON format:"""
    json_format = """```json
{    
    "column_descrip": [
        {
            "column_name": <str. The name of the column>,
            "column_description": <str. A short natural language phrase describing the meaning of the column. It should be concise so it is not necessarily a complete sentence.>,
            "value_description": <Optional[str]. Default is null. If the column is a primary key, you can describe its format if applicable. If the column is TEXT data type but not a primary key, you can first try to describe its format if you notice there is obvious format, or you can try to describe the meaning of each distinct categorical value if you do not find a format. Similar to column_description, it should be concise and not necessarily a complete sentence.>,
        }
    ]
}
```"""
    prompt_dict: Dict[str, str] = {}
    schemas_simplified_str = calSimplifiedSchemaStr(schema)

    prefix: str = f"""{inst}\n\n{json_format}\n\n{schemas_simplified_str}"""
    for table_name, table_profile in schema.items():
        cols_in_table = [col["column_name"] for col in table_profile["column_profiles"]]
        col_aliases_in_table = {
            cn: [_ca["stmt_has_alias"] for _ca in ca] 
            for cn, ca in col_aliases.items() if cn in cols_in_table
        }
        related_alias_str = f"## Related SQL snippets\n\nBelow are the related SQL snippets using the columns in the table `{table_name}`. Each field in JSON is a column name, and the value is a list of SQL snippets mentioning the column. If you have noticed that there are some columns with unclear meanings, you can infer the meaning of the column from the SQL snippets.\n\n```json\n" + utils.obj2FmtJson(col_aliases_in_table) + "\n```"

        table_profile_str = f"## Detail schemas of table `{table_name}`\n\n```json\n" + utils.obj2FmtJson(table_profile) + "\n```"
        prompt: str = f"""{prefix}\n\n{table_profile_str}\n\n{related_alias_str}\n\n## Your output (You only need to generate the column description of the table `{table_name}`)"""
        prompt_dict[table_name] = prompt
    return prompt_dict
        
@typechecked
def respSchemaExplanation(response: str) -> List[dt.ColumnDescrip]:
    res: Optional[List[dt.ColumnDescrip]] = None
    try:
        response_json = json.loads(response)
        res = response_json.get("column_descrip")
        if res is None:
            raise ValueError("Response does not contain 'column_descrip'")
    except Exception as e:
        debugger.error(f"Error in respSchemaExplanation: {e}")
    finally:
        return res if isinstance(res, list) else []
    
@typechecked
def promptRefineSchema(schema_from_db: Dict[str, dt.TableLvProfile], table_name: str, col_name: str, partial_desc: str) -> str:
    inst = """Suppose you are building a data dictionary for a database. You are given **Columns of each table** as the contextual information and the **Detail information of a specific column**. Your task is to give natural language descriptions of the specific column based on the **incomplete description** provided. Output in the following JSON format:
    
```json
{
    "column_description": "<str. A short natural language sentence describing the meaning of the column.>",
    "value_description": <Optional[str]. Default is null. If the column is a primary key, you can describe its format if applicable. If the column is TEXT data type but not a primary key, you can first try to describe its format if you notice there is obvious format, or you can try to describe the meaning of each distinct categorical value if you do not find a format.>
}
```
"""
    schemas_simplified_str = calSimplifiedSchemaStr(schema_from_db)
    table_obj = schema_from_db.get(table_name)
    if table_obj is None:
        raise ValueError(f"[promptRefineSchema] Table `{table_name}` not found in the schema.")
    col_obj_idx = utils.findIdxInArray(table_obj["column_profiles"], lambda x: x["column_name"] == col_name)
    if col_obj_idx == -1:
        raise ValueError(f"[promptRefineSchema] Column `{col_name}` not found in the table `{table_name}`.")
    column_profile_str = f"## Detail information of column `{col_name}` in table `{table_name}`\n\n```json\n" + utils.obj2FmtJson(table_obj["column_profiles"][col_obj_idx]) + "\n```"
    
    partial_desc_prompt: str = f"""## Incomplete description of the column `{col_name}` in table `{table_name}`

{partial_desc if partial_desc else "No incomplete description provided."}"""
    prompt: str = f"""{inst}\n\n{schemas_simplified_str}\n\n{column_profile_str}\n\n{partial_desc_prompt}\n\n## Your output"""

    return prompt

@typechecked
def respRefineSchema(txt: str, col_name: str) -> dt.ColumnDescrip:
    res: dt.ColumnDescrip = dt.ColumnDescrip(
        column_name=col_name,
        column_description="",
        value_description=None
    )
    try:
        response_json = json.loads(txt)
        column_description = response_json.get("column_description")
        value_description = response_json.get("value_description")
        if column_description is None:
            raise ValueError("Response does not contain 'column_description'")
        res["column_description"] = column_description
        res["value_description"] = value_description
    except Exception as e:
        debugger.error(f"Error in respRefineSchema: {e}")
    finally:
        return res

@typechecked
def promptEvalKnowExtByExec(nl_descrip: str, concepts: List[dt.ConceptLLMResp], db_descrips: List[dt.TableDescrip]) -> str:
    inst = f"""You are given a **Problem Description**, **{const.PH_CONCEPTS}**, and **{const.PH_SCHEMAS}**. Your task is to generate a SQLite script that accomplishes the task described in the **Problem Description** using **{const.PH_SCHEMAS}** and the knowledge in **{const.PH_CONCEPTS}**. Remember that:
1. Each column you refer to in the SQL must exist in the corresponding table in the **{const.PH_SCHEMAS}** and should be "[original_table_name].[original_column_name]" or "[table_alias].[original_column_name]" or "[table_alias].[column_alias]" or "[column_alias]" format to avoid ambiguity. You cannot directly use "[original_column_name]" if there are multiple tables containing the same column name.
2. All the concepts should be **strictly** manifested in the generated SQL since these concepts involve the knowledge and practices to correctly build the SQL.
3. You cannot add additional subqueries/clauses/expressions that are not mentioned in the **Problem Description** and **{const.PH_CONCEPTS}**. Specifically:
(1) Do not add additional tables to JOIN or JOIN-ON conditions that are not mentioned in the "Relation" concepts or Problem Description.
(2) Do not add additional columns/expressions in the SELECT statement. Strictly follow the logic in the "Calculation" concepts and the sequence of the output columns specified in the Problem Description.
(3) Do not add additional columns in the GROUP BY statement. Strictly follow the "Dimension" concepts. If there is no "Dimension" concept please do not add additional GROUP BY statement.
(4) Do not add additional filtering conditions in the WHERE/HAVING statement. Strictly follow the logic in the "Condition" concepts. If there is no "Condition" concept please do not add additional WHERE/HAVING statement. Note that the conditions in CASE-WHEN expressions used in SELECT statement are corresponding to "Calculation" concepts, so the "Condition" concepts should be manifested in WHERE/HAVING statement only. Note that each "Condition" concept strictly corresponds to a simple filtering expression, not a compound expressions connected by AND/OR/NOT, so if there are multiple "Condition" concepts, you need to combine them using AND/OR/NOT according to the Problem Description.
(5) Do not add additional DISTINCT keywords if not mentioned in the "Output" concepts. Strictly follow the logic in the "Output" concepts, e.g., the ascending/descending order, and number of limited rows. If there is no "Output" concept please do not add ORDER BY/LIMIT/DISTINCT statement.
Output in the following JSON format:"""
    json_format = """```json
{
    "sql": "<Str. The SQLite script.>"
}
```"""
    nl = f"""## Problem Description\n\n{nl_descrip}"""
    schemas = schemasENK(db_descrips)
    filtered_concepts = [{
        "name": c["name"],
        "alias": c["alias"],
        "description": c["description"],
        "type": c["type"]
    } for c in concepts]
    concepts_str = f"""## {const.PH_CONCEPTS}

The following concepts serve as additional rules and practices that you must follow for writing the SQL script. Each concept contains the following fields:
- name: The name of the concept
- alias: The alias of the concept
- description: The natural language description of the concept
- type: The type of the concept

The type of the concept can be one of the following five types. You can refer to the description and example of each type to better understand how to use these concepts:
1. Relation: Which tables are involved in the query and how they are connected. Such type of concepts should be manifested in FROM-JOIN-ON statement.
Template: Should [join type] [Names of tables] on [names of columns] to [purpose].
Example: Should inner join players_teams and player_allstar ON playerID to obtain team ID.
2. Calculation: How to calculate a numerical/categorical attribute using arithmetic, aggregation functions or non-aggregation functions. Such type of concepts should be manifested in SELECT statement.
Template: [name of attribute] = [formula/pseudocode].
Example: percentage of players = Divide(Count(playerID where birthState = 'NY'), Count(playerID)) * 100.
3. Dimension: The granularity of querying. Such type of concepts should be manifested in GROUP BY statement.
Template: Should consider [names of columns] when aggregating [some attributes].
Example: Should consider both playerID and birthDate when aggregating most MVPs. 
4. Condition: Which filters are applied to the data according to modifiers in the natural language query. Such type of concepts should be manifested in WHERE/HAVING statement.
Template: "[A phrase or word that serves as a modifier]" refers to [formula/pseudocode].
Example: "exceed 75% of defensive rebounds" refers to Divide (dRebounds, rebounds) * 100 > 75"
5. Output: Specify the rows to be shown, the order, whether to deduplicate, etc. Such type of concepts should be manifested in ORDER BY/LIMIT/DISTINCT statement.
Template: Consider [some modifiers] records.
Example: Consider only 10 distinct records.

Here is the list of concepts in JSON format:

```json
{utils.obj2FmtJson(filtered_concepts)}
```"""
    prompt = f"""{inst}\n\n{json_format}\n\n{nl}\n\n{schemas}\n\n{concepts_str}\n\n## Your output"""
    return prompt

@typechecked
def respEvalKnowExtByExec(response: str) -> str:
    sql_script: str = ""
    try:
        response_json = json.loads(response)
        sql = response_json.get("sql")
        if sql is None:
            raise ValueError("Response does not contain 'sql'")
        sql_script = sql
    except Exception as e:
        debugger.error(f"Error in respEvalKnowExtByExec: {e}")
    finally:
        return sql_script
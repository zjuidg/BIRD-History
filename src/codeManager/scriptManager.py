import json
from typing import Dict, List, Optional, Any, Union, Literal
from typeguard import typechecked
from pathlib import Path

from ..debugger import debugger
from ..auxiliary import constant as const
from ..auxiliary import dataType as dt
from ..auxiliary import utils as utils
from .CncptParser import CalCncptParser, ConCncptParser, DimCncptParser, RelCncptParser, OutCncptParser, CncptParser

@typechecked
class ScriptManager:    
    def __init__(self, enable_debug: bool) -> None:
        self.queries: List[dt.QueryInfo] = []
        self.cal_parser = CalCncptParser()
        self.con_parser = ConCncptParser()
        self.dim_parser = DimCncptParser()
        self.rel_parser = RelCncptParser()
        self.out_parser = OutCncptParser()
        self.all_in_one_parser = CncptParser(enable_debug)
    
    def loadHistoryFile(self, history_file: str) -> None:
        history_sqls = []
        with open(history_file, 'r', encoding='utf-8') as f:
            history_sqls = json.load(f)
        if not history_sqls or not isinstance(history_sqls, list):
            raise ValueError(f"[ScriptManager.loadAllQueries] No metadata files found in {history_file}")

        self.queries = []
        for mf in history_sqls:
            if not isinstance(mf, dict) or 'db_id' not in mf or 'SQL' not in mf or not 'question' in mf:
                raise ValueError(f"[ScriptManager.loadAllQueries] Invalid metadata format: {mf}")
            query_info = dt.QueryInfo(
                filename = f"query_{mf['question_id']}.sql",
                content = mf['SQL'],
                db_id = mf['db_id'],
                ori_descrip = mf['question'],
                evidence = mf.get('evidence'),
                parsed_cncpts = None
            )
            self.queries.append(query_info)
        debugger.info(f"Successfully loaded {len(self.queries)} queries")

    def loadAllQueries(self, _db_id: Union[str, List[str]], script_file: str, prefix_mode: Literal["fix", "db_id"] = "fix") -> None:
        meta_files = []
        with open(Path(const.DB_ROOT) / script_file, 'r', encoding='utf-8') as f:
            meta_files = json.load(f)
        if not meta_files or not isinstance(meta_files, list):
            raise ValueError(f"[ScriptManager.loadAllQueries] No metadata files found in {script_file}")
        db_id_list = _db_id if isinstance(_db_id, list) else [_db_id]

        self.queries = []
        cnt_dict: Dict[str, int] = {}
        for mf in meta_files:
            if not isinstance(mf, dict) or 'db_id' not in mf or 'SQL' not in mf or not 'question' in mf:
                raise ValueError(f"[ScriptManager.loadAllQueries] Invalid metadata format: {mf}")
            if mf["db_id"] not in cnt_dict:
                cnt_dict[mf["db_id"]] = -1
            cnt_dict[mf["db_id"]] += 1

            if mf['db_id'] not in db_id_list:
                continue
            query_info = dt.QueryInfo(
                filename = f"query_{mf['question_id']}.sql" if prefix_mode == "fix" else f"{mf['db_id']}_{cnt_dict[mf['db_id']]}.sql",
                content = mf['SQL'],
                db_id = mf['db_id'],
                ori_descrip = mf['question'],
                evidence = mf.get('evidence'),
                parsed_cncpts = None
            )
            self.queries.append(query_info)
        debugger.info(f"Successfully loaded {len(self.queries)} queries")

    def dumpQueries(self, output_path: str) -> None:
        queriesStr = ""
        for q in self.queries:
            content = utils.formatSQLStr(q['content'])
            queriesStr += f"-- File: {q['filename']}\n-- Description: {q['ori_descrip']}\n{content}\n\n"
        
        # Ensure the directory exists
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(queriesStr)

    def dumpEvidence(self, output_path: str) -> None:
        evidenceStr = ""
        for q in self.queries:
            if q['evidence']:
                evidenceStr += f"## File: {q['filename']}\n{q['evidence']}\n\n"
        
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(evidenceStr)

    def parseAllQueryConcepts(self, parse_in_order: bool = False) -> None:
        self.clearAllParsedTemp()
        for q in self.queries:
            if parse_in_order:
                q['parsed_cncpts'] = self.parseConceptsInOrder(q['content'])
            else:
                q['parsed_cncpts'] = self.parseConcepts(q['content'])

    def clearAllParsedTemp(self) -> None:
        self.cal_parser.clearExps()
        self.con_parser.clearExps()
        self.dim_parser.clearExps()
        self.rel_parser.clearExps()
        self.out_parser.clearExps()
        self.all_in_one_parser.clearExps()

    def parseConceptsInOrder(self, sql: str) -> List[dt.ConceptGiven]:
        self.clearAllParsedTemp()
        self.all_in_one_parser.parseOneSQL(sql)
        cncpts: List[dt.ConceptGiven] = []
        idx = 0
        for ds in self.all_in_one_parser.debug_snippets:
            cncpts.append(dt.ConceptGiven(
                idx=idx,
                type=ds["type"],
                sql_substring=ds["exp_str"],
                debug_sql=ds["debug_sql"],
                clause=ds["clause"],
                subquery_name=ds["subquery_name"],
                subquery_sql=ds["subquery_sql"]
            ))
            idx += 1
        self.clearAllParsedTemp()
        return cncpts

    def parseConcepts(self, sql: str) -> List[dt.ConceptGiven]:
        # debugger.info(f"parse calculations")
        self.cal_parser.parseOneSQL(sql)
        # debugger.info(f"parse conditions")
        self.con_parser.parseOneSQL(sql)
        # debugger.info(f"parse dimensions")
        self.dim_parser.parseOneSQL(sql)
        # debugger.info(f"parse relations")
        self.rel_parser.parseOneSQL(sql)
        # debugger.info(f"parse outputs")
        self.out_parser.parseOneSQL(sql)
        idx = 0
        cncpts: List[dt.ConceptGiven] = []
        for ds in self.cal_parser.debug_snippets:
            cncpts.append(dt.ConceptGiven(
                idx=idx,
                type="calculation",
                sql_substring=ds["exp_str"],
                debug_sql=ds["debug_sql"],
                clause=ds["clause"],
                subquery_name=ds["subquery_name"],
                subquery_sql=ds["subquery_sql"]
            ))
            idx += 1
        for ds in self.con_parser.debug_snippets:
            cncpts.append(dt.ConceptGiven(
                idx=idx,
                type="condition",
                sql_substring=ds["exp_str"],
                debug_sql=ds["debug_sql"],
                clause=ds["clause"],
                subquery_name=ds["subquery_name"],
                subquery_sql=ds["subquery_sql"]
            ))
            idx += 1
        for ds in self.dim_parser.debug_snippets:
            cncpts.append(dt.ConceptGiven(
                idx=idx,
                type="dimension",
                sql_substring=ds["exp_str"],
                debug_sql=ds["debug_sql"],
                clause=ds["clause"],
                subquery_name=ds["subquery_name"],
                subquery_sql=ds["subquery_sql"]
            ))
            idx += 1
        for ds in self.rel_parser.debug_snippets:
            cncpts.append(dt.ConceptGiven(
                idx=idx,
                type="relation",
                sql_substring=ds["exp_str"],
                debug_sql=ds["debug_sql"],
                clause=ds["clause"],
                subquery_name=ds["subquery_name"],
                subquery_sql=ds["subquery_sql"]
            ))
            idx += 1
        for ds in self.out_parser.debug_snippets:
            cncpts.append(dt.ConceptGiven(
                idx=idx,
                type="output",
                sql_substring=ds["exp_str"],
                debug_sql=ds["debug_sql"],
                clause=ds["clause"],
                subquery_name=ds["subquery_name"],
                subquery_sql=ds["subquery_sql"]
            ))
            idx += 1
        self.clearAllParsedTemp()
        return cncpts
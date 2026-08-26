import copy
import json
import traceback
from typing import Dict, List, Optional, Any, Literal, Set, Union
from typeguard import typechecked
from pathlib import Path

from ..auxiliary import dataType as dt
from ..auxiliary import utils as utils
from .metaDataParser import MetaDataParser
from . import skeletonParser as sp
from ..debugger import debugger

@typechecked
def extKnowLLMResp2Keywords(ext_know_resp: dt.ExtKnowLLMResp) -> Set[str]:
    keywords_set: Set[str] = set()
    for cncpt in ext_know_resp["concepts"]:
        keywords_set.add(cncpt["name"])
        for alias in cncpt["alias"]:
            keywords_set.add(alias)
    return keywords_set

@typechecked
def readLLMRespKnowledgeFile(know_folder_path: str) -> List[dt.SQLStmtKnow]:
    if not Path(know_folder_path).is_dir():
        raise FileNotFoundError(f"Knowledge folder not found in {know_folder_path}")

    file_path = Path(know_folder_path) / "LLMRespKnowledge.json"
    if not file_path.exists():
        raise FileNotFoundError(f"Knowledge file not found in {know_folder_path}")

    with open(file_path, 'r', encoding='utf-8') as f:
        knowledge = json.load(f)
    return knowledge["sql_statements"]

@typechecked
def readLLMRespKnowledgeFileV2(know_folder_path: str) -> List[dt.SQLStmtKnowV2]:
    if not Path(know_folder_path).is_dir():
        raise FileNotFoundError(f"Knowledge folder not found in {know_folder_path}")

    file_path = Path(know_folder_path) / "knowledge_base.json"
    if not file_path.exists():
        raise FileNotFoundError(f"Knowledge file not found in {know_folder_path}")

    with open(file_path, 'r', encoding='utf-8') as f:
        knowledge = json.load(f)
    return knowledge["sql_statements"]

@typechecked
def saveLLMRespKnowFile(know: Dict[str, Any], know_folder_path: str, reorder: bool = False) -> None:
    Path(know_folder_path).mkdir(parents=True, exist_ok=True)
    file_path = Path(know_folder_path) / "LLMRespKnowledge.json"
    know_to_save = know
    if reorder:
        know_to_save["sql_statements"] = sorted(know["sql_statements"], key=lambda x: x["filename"])

    with open(file_path, 'w', encoding='utf-8') as f:
        json.dump(know_to_save, f, ensure_ascii=False, indent=4)

@typechecked
def saveLLMRespKnowFileV2(know: Dict[Literal["sql_statements"], Union[List[dt.SQLStmtKnow], List[dt.SQLStmtKnowV2]]], db_schemas: Dict[str, Dict[str, dt.TableLvProfile]], know_base_path: str, reorder: bool = False) -> None:
    Path(know_base_path).parent.mkdir(parents=True, exist_ok=True)
    know_to_save = copy.deepcopy(know)
    if reorder:
        know_to_save["sql_statements"] = sorted(know_to_save["sql_statements"], key=lambda x: x["filename"])
    for sql_stmt in know_to_save["sql_statements"]:
        try:
            schema: Dict[str, dt.TableLvProfile] = db_schemas[sql_stmt["db_id"]]
            parser = MetaDataParser(schema)
            sql_stmt["schema_meta"] = parser.parse(sql_stmt["sql"])
            for cncpt in sql_stmt["concepts"]:
                if cncpt["type"] == "condition":
                    cncpt["sql_skeleton"] = sp.conKnowSkeleton(cncpt["sql_substring"], sql_stmt["schema_meta"]["table_alias_map"])
                elif cncpt["type"] == "calculation":
                    cncpt["sql_skeleton"] = sp.calKnowSkeleton(cncpt["sql_substring"], sql_stmt["schema_meta"]["table_alias_map"])
                else:
                    cncpt["sql_skeleton"] = cncpt["sql_substring"] # @TODO: Add more skeleton parsing for other types
                cncpt["schema_meta"] = copy.deepcopy(sql_stmt["schema_meta"])
        except Exception as e:
            debugger.error(f"[saveLLMRespKnowFileV2] Failed to parse SQL for file {sql_stmt['filename']}: {str(e)}\n{traceback.format_exc()}")
            sql_stmt["schema_meta"] = dt.SchemaMetaInfo(
                table_columns = {},
                table_alias_map = {}
            )

    with open(know_base_path, 'w', encoding='utf-8') as f:
        json.dump(know_to_save, f, ensure_ascii=False, indent=4)

@typechecked
def buildKnowledgeDict(know_list: Union[List[dt.SQLStmtKnow], List[dt.SQLStmtKnowV2]]) -> dt.KnowledgeDict:
    # @TODO: Consider descriptions of each concept

    sentence_lv: Dict[str, List[dt.KnowledgeDictIdx]] = {}
    phrase_lv: Dict[str, List[dt.KnowledgeDictIdx]] = {}
    for know in know_list:
        # Handle nl_description
        if know["nl_description"] not in sentence_lv:
            sentence_lv[know["nl_description"]] = []
        sentence_lv[know["nl_description"]].append(dt.KnowledgeDictIdx(
            filename = know["filename"],
            cncpt_idx = -1  # -1 for sentence level
        ))
        # Handle concepts
        for idx, concept in enumerate(know["concepts"]):
            # Handle each name, alias
            name_aliases: List[str] = [concept["name"]] + concept["alias"]
            for n in name_aliases:
                if n not in phrase_lv:
                    phrase_lv[n] = []
                phrase_lv[n].append(dt.KnowledgeDictIdx(
                    filename = know["filename"],
                    cncpt_idx = idx  # Index of the concept in the concepts list
                ))

    return dt.KnowledgeDict(
        sentence_lv=sentence_lv,
        sentence_lv_keys=list(sentence_lv.keys()),
        phrase_lv=phrase_lv,
        phrase_lv_keys=list(phrase_lv.keys())
    )

@typechecked
def readKnowledgeDict(know_folder_path: str) -> dt.KnowledgeDict:
    file_path = Path(know_folder_path) / "knowledge_dict.json"
    if not file_path.exists():
        raise FileNotFoundError(f"Knowledge dictionary not found in {know_folder_path}")

    with open(file_path, 'r', encoding='utf-8') as f:
        know_dict = json.load(f)
    return know_dict

@typechecked
def saveKnowledgeDict(know_dict: dt.KnowledgeDict, know_folder_path: str) -> None:
    Path(know_folder_path).mkdir(parents=True, exist_ok=True)
    file_path = Path(know_folder_path) / "knowledge_dict.json"
    with open(file_path, 'w', encoding='utf-8') as f:
        json.dump(know_dict, f, ensure_ascii=False, indent=4)

@typechecked
def filename2SQLStmtKnow(all_filenames: List[str], resp_know: Union[List[dt.SQLStmtKnow], List[dt.SQLStmtKnowV2]]) -> Union[List[dt.SQLStmtKnow], List[dt.SQLStmtKnowV2]]:
    """Will deduplicate filenames"""

    filenames_set: Set[str] = set()
    results: Union[List[dt.SQLStmtKnow], List[dt.SQLStmtKnowV2]] = []
    for name in all_filenames:
        if name in filenames_set:
            continue
        filenames_set.add(name)

        find_idx = utils.findIdxInArray(resp_know, lambda x: x["filename"] == name)
        if find_idx == -1:
            raise ValueError(f"[filename2SQLStmtKnow] File not found in response knowledge: {name}")
        result_dict = copy.deepcopy(resp_know[find_idx])
        results.append(result_dict)
        # debugger.info(f"[filename2SQLStmtKnow] Selected candidate: {result_dict['filename']} with sql:\n{utils.formatSQLStr(result_dict['sql'])}")

    debugger.info(f"[filename2SQLStmtKnow] Total {len(results)} results selected from {len(all_filenames)} filenames.")
    return results

@typechecked
def filename2RerankRec(filenames: List[str], know_base: Union[List[dt.SQLStmtKnow], List[dt.SQLStmtKnowV2]]) -> List[dt.RerankRec]:
    """Convert to RerankRec format (all type_frag are full_sql)"""
    
    rerank_result: List[dt.RerankRec] = []
    candidates: List[dt.SQLStmtKnow] = filename2SQLStmtKnow(filenames, know_base)
    
    for idx, candidate in enumerate(candidates):
        rerank_rec = dt.RerankRec(
            idx=idx,
            type_frag="full_sql",
            sql_str=candidate["sql"],
            description=candidate["nl_description"],
            description_2=None,
            filename=candidate["filename"]
        )
        rerank_result.append(rerank_rec)
    return rerank_result

@typechecked
def FRQuery2SQLStmtKnow(fr_query_res: List[dt.FRQueryLLMResp], candidates: List[dt.SQLStmtKnow]) -> List[dt.SQLStmtKnow]:
    final_res: List[dt.SQLStmtKnow] = []
    for fqr in fr_query_res:
        fc_filename: str = fqr["filename"]
        fc_use_all: bool = fqr["use_all"]
        fc_indices: List[int] = fqr["indices"]

        fc_idx = utils.findIdxInArray(candidates, lambda x: x["filename"] == fc_filename)
        if fc_idx == -1:
            debugger.warning(f"[FRQuery2SQLStmtKnow] Filtered candidate with filename {fc_filename} not found in candidates.")
            continue

        fc_obj = candidates[fc_idx]
        if fc_use_all:
            final_res.append(copy.deepcopy(fc_obj))
        else:
            final_res.append(dt.SQLStmtKnow(
                sql = fc_obj["sql"],
                filename = fc_filename,
                db_id = fc_obj["db_id"],
                nl_description = fc_obj["nl_description"],
                concepts = [copy.deepcopy(cncpt) for fci, cncpt in enumerate(fc_obj["concepts"]) if fci in fc_indices]
            ))
    return final_res

@typechecked
def FRQuery2RerankRec(fr_query_res: List[dt.FRQueryLLMResp], candidates: List[dt.SQLStmtKnowV2], output_fullsql_only: bool, consider_skeleton: bool) -> List[dt.RerankRec]:
    final_res: List[dt.RerankRec] = []
    skeletons_set: Set[str] = set()
    for fqr in fr_query_res:
        fc_filename: str = fqr["filename"]
        fc_use_all: bool = fqr["use_all"]
        fc_indices: List[int] = fqr["indices"]

        fc_idx = utils.findIdxInArray(candidates, lambda x: x["filename"] == fc_filename)
        if fc_idx == -1:
            debugger.warning(f"[FRQuery2RerankRec] Filtered candidate with filename {fc_filename} not found in candidates.")
            continue

        fc_obj = candidates[fc_idx]
        if fc_use_all or output_fullsql_only:
            if consider_skeleton and fc_obj["sql"] in skeletons_set:
                debugger.info(f"[FRQuery2RerankRec] Skip adding full SQL for {fc_filename} due to duplicate skeleton: {fc_obj['sql']}")
                continue
            skeletons_set.add(fc_obj["sql"])
            rerank_rec = dt.RerankRec(
                idx=len(final_res),
                type_frag="full_sql",
                sql_str=fc_obj["sql"],
                description=fc_obj["nl_description"],
                description_2=None,
                filename=fc_filename
            )
            final_res.append(rerank_rec)
        else:
            for fci in fc_indices:
                if fci < 0 or fci >= len(fc_obj["concepts"]):
                    debugger.warning(f"[FRQuery2RerankRec] Concept index {fci} out of range for candidate {fc_filename}.")
                    continue
                cncpt = fc_obj["concepts"][fci]
                if consider_skeleton and cncpt["sql_skeleton"] in skeletons_set:
                    debugger.info(f"[FRQuery2RerankRec] Skip adding concept {cncpt['name']} for {fc_filename} due to duplicate skeleton: {cncpt['sql_skeleton']}")
                    continue
                skeletons_set.add(cncpt["sql_skeleton"])
                rerank_rec = dt.RerankRec(
                    idx=len(final_res),
                    type_frag=cncpt["type"],
                    sql_str=cncpt["sql_substring"],
                    description=cncpt["name"],
                    description_2=cncpt["description"],
                    filename=fc_filename
                )
                final_res.append(rerank_rec)
    return final_res
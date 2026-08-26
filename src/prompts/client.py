import os
import json
from datetime import datetime
import requests
import traceback
from pathlib import Path
from openai import OpenAI
from typing import Dict, List, Literal, Any, Optional, Union, Tuple
from typeguard import typechecked

from . import extractNLKnow as extNLKnow
from . import retrPrompt as rp
from ..debugger import debugger, debugInfo2File
from ..auxiliary import dataType as dt
from ..auxiliary import utils as utils

@typechecked
class LLMClient:
    def __init__(self) -> None:
        self.api_key: str = os.environ.get("OPENAI_API_KEY")
        self.base_url: str = os.environ.get("OPENAI_BASE_URL")

        """
        `qwen3-coder-480b-a35b-instruct` and `qwen3-coder-plus` have the similar performance, but the former is open-source and more expensive.
        `qwen-plus-2025-07-28` (Qwen3 Series) is the cheapest and has the same performance.
        """
        self.model_name: str = "qwen-plus" # Currently it corresponds to the snapshot "qwen-plus-2025-07-28"
        self.temperature: float = 0.0
        self.llm_instance = OpenAI(api_key=self.api_key, base_url=self.base_url)
        debugger.info(f"Using model {self.model_name} and base URL {self.base_url}")

    def changeModelName(self, model_name: str) -> None:
        self.model_name = model_name
        debugger.info(f"[LLMClient] Model changed to {self.model_name}")

    def getAvailableModels(self) -> Dict[str, Any]:
        try:
            models = self.llm_instance.models.list()
            available_models = []
            for model in models.data:
                created_time = datetime.fromtimestamp(model.created).strftime('%Y-%m-%d %H:%M:%S')
                available_models.append({
                    "id": model.id,
                    "object": model.object,
                    "created": created_time,
                    "created_timestamp": model.created,
                    "owned_by": model.owned_by
                })
            
            return {
                "status": "success",
                "models": available_models,
                "count": len(available_models),
                "current_model": self.model_name
            }
        except Exception as e:
            debugger.error(f"Error getting available models: {e}\n{traceback.format_exc()}")
            return {
                "status": "error",
                "message": str(e),
                "current_model": self.model_name
            }
    
    def printAvailableModels(self) -> None:
        result = self.getAvailableModels()
        if result["status"] == "success":
            print(f"\n当前使用模型: {result['current_model']}")
            print(f"可用模型总数: {result['count']}")
            print("\n可用模型列表:")
            print("-" * 60)
            for model in result["models"]:
                print(f"模型ID: {model['id']}")
                print(f"类型: {model['object']}")
                print(f"创建时间: {model['created']}")
                print(f"拥有者: {model['owned_by']}")
                print("-" * 60)
        else:
            print(f"获取模型列表失败: {result['message']}")


    def getBalanceStr(self) -> str:
        balance_info = self.getBalance()
        if balance_info["status"] == "success":
            balance_info = balance_info["balance_info"]["balance_infos"][0]
            return f"Balance: total balance {balance_info['total_balance']}, granted balance {balance_info['granted_balance']}, topped_up_balance {balance_info['topped_up_balance']}"
        else:
            return "Failed to retrieve balance information."

    def getBalance(self) -> Dict[str, Any]:
        url = "https://api.deepseek.com/user/balance"
        headers = {
            'Accept': 'application/json',
            'Authorization': f'Bearer {self.api_key}'
        }
        payload = {}
        response = requests.request("GET", url, headers=headers, data=payload)
        if response.status_code == 200:
            return {
                "status": "success",
                "balance_info": response.json()
            }
        else:
            debugger.warning(f"Failed to get balance: {response.status_code} - {response.text}")
            return {
                "status": "error",
                "balance_info": {}
            }

    def extractKnowledge(self, full_sql_script: str, db_descrips: List[dt.TableDescrip], parsed_cncpts: List[dt.ConceptGiven], debug_folder_path: str) -> dt.ExtKnowLLMResp:
        resp = dt.ExtKnowLLMResp(
            nl_description="",
            concepts=[]
        )
        try:
            prompt = extNLKnow.promptENK(full_sql_script, db_descrips, parsed_cncpts)
            debugInfo2File(f'=====Prompt=====\n{prompt}\n\n', Path(debug_folder_path, 'prompt&Resp.txt'))
            response = self.llm_instance.chat.completions.create(
                model=self.model_name,
                temperature=self.temperature,
                messages=[
                    {"role": "user", "content": prompt},
                ],
                stream=False,
                response_format={
                    'type': 'json_object'
                }
            )
            txt = response.choices[0].message.content
            debugInfo2File(f'=====Response=====\n{txt}\n\n', Path(debug_folder_path, 'prompt&Resp.txt'))
            resp = extNLKnow.respENK(txt, parsed_cncpts)
        except Exception as e:
            debugger.error(f"Error in LLMClient.extractKnowledge: {e}\n{traceback.format_exc()}")
        finally:
            return resp
        
    def getKeywordsFromNLQ(self, nl_query: str, db_descrips: List[dt.TableDescrip], debug_folder_path: str) -> List[str]:
        schema_str = extNLKnow.schemasENK(db_descrips)
        prompt = rp.getKeywordsFromNLQPrompt(nl_query, schema_str)
        debugInfo2File(f'=====Prompt=====\n{prompt}\n\n', Path(debug_folder_path, 'prompt&Resp.txt'))
        keywords: List[str] = []
        try:
            response = self.llm_instance.chat.completions.create(
                model=self.model_name,
                temperature=self.temperature,
                messages=[
                    {"role": "user", "content": prompt},
                ],
                stream=False,
                response_format={
                    'type': 'json_object'
                }
            )
            txt = response.choices[0].message.content
            debugInfo2File(f'=====Response=====\n{txt}\n\n', Path(debug_folder_path, 'prompt&Resp.txt'))
            keywords = rp.getKeywordsFromNLQResp(txt)
        except Exception as e:
            debugger.error(f"Error in LLMClient.getKeywordsFromNLQ: {e}\n{traceback.format_exc()}")
        finally:
            return keywords

    def filterRerankQuery(self, candidates: Union[List[dt.SQLStmtKnow], List[dt.SQLStmtKnowV2]], nl_query: str, db_descrips: List[dt.TableDescrip], debug_folder_path: str) -> List[dt.FRQueryLLMResp]:
        schema_str = extNLKnow.schemasENK(db_descrips)
        prompt = rp.filterRerankQueryPrompt(nl_query, schema_str, candidates)
        debugInfo2File(f'=====Prompt=====\n{prompt}\n\n', Path(debug_folder_path, 'prompt&Resp.txt'))
        final_res: List[dt.FRQueryLLMResp] = []
        try:
            response = self.llm_instance.chat.completions.create(
                model=self.model_name,
                temperature=self.temperature,
                messages=[
                    {"role": "user", "content": prompt},
                ],
                stream=False,
                response_format={
                    'type': 'json_object'
                }
            )
            txt = response.choices[0].message.content
            debugInfo2File(f'=====Response=====\n{txt}\n\n', Path(debug_folder_path, 'prompt&Resp.txt'))
            final_res = rp.filterRerankQueryResp(txt)
        except Exception as e:
            debugger.error(f"Error in LLMClient.filterRerankQuery: {e}\n{traceback.format_exc()}")
        finally:
            return final_res
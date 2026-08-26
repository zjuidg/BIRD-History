@echo off

set BIRD_ROOT=./Bird
set DEV_DATABASES_PATH=%BIRD_ROOT%/dev/dev_databases
set HISTORY_FILE=%BIRD_ROOT%/dev/dev.json
set PROCESS_ROOT=%BIRD_ROOT%/knowledge_process
set KNOW_BASE_PATH=%PROCESS_ROOT%/knowledge_base.json
set LLM_MODEL=qwen-plus
set MODE=c

python preprocessKnowledge.py %KNOW_BASE_PATH% ^
--databases-path %DEV_DATABASES_PATH% ^
--history-file %HISTORY_FILE% ^
--process-folder %PROCESS_ROOT% ^
--llm-model %LLM_MODEL% ^
--mode %MODE%
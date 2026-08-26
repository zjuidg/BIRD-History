@echo off

set DATASET_ROOT=./Dataset
set BIRD_ROOT=./Bird
set PROCESS_ROOT=%BIRD_ROOT%/retrieval_process
set KNOW_FOLDER=%BIRD_ROOT%/knowledge_process
set DEV_DATABASES_PATH=%BIRD_ROOT%/dev/dev_databases
set TEST_FILE_PATH=%DATASET_ROOT%/bird_history.json
set OUTPUT_FILE_PATH=%PROCESS_ROOT%/retrieval_results.json
set MODULE=ori_nlq kw_ext
set RERANK_MODEL_NAME=qwen-plus
set TOP_N=10
set SIM_THRES=0.0

python main.py %TEST_FILE_PATH% %OUTPUT_FILE_PATH% ^
-m %MODULE% ^
--databases-path %DEV_DATABASES_PATH% ^
--debug-folder %PROCESS_ROOT% ^
--know-folder %KNOW_FOLDER% ^
--rerank-model-name %RERANK_MODEL_NAME% ^
--top-n %TOP_N% ^
--sim-thres %SIM_THRES% ^
--output-fullsql-only ^
--consider-skeleton
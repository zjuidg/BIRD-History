@echo off

set RETR_ROOT=./Bird/retrieval_process
set DATASET_ROOT=./Dataset
set RETR_PATH=%RETR_ROOT%/retrieval_results.json
set BIRD_HISTORY_PATH=%DATASET_ROOT%/bird_history.json
set OUTPUT_PATH=%RETR_ROOT%/retrieval_metrics.json

python calRetrRes.py ^
--retrieval-results %RETR_PATH% ^
--bird-history %BIRD_HISTORY_PATH% ^
--output %OUTPUT_PATH%
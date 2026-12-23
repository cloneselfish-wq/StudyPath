#!/bin/bash
cd /y/project/studypath || exit 1
echo "== arb(all pools) start $(date +%H:%M:%S)"
python -u tools/ocr_arb.py --work ocr/work/408_cn --stage all --n-display 100 --n-inline 300 > .tmp/cn_arb.log 2>&1
echo "== arb rc=$? $(date +%H:%M:%S)"
.venv-ocr/Scripts/python.exe -u tools/ocr_ai_review.py --work ocr/work/408_cn --stage run --concurrency 2 > .tmp/cn_ai.log 2>&1
echo "== ai rc=$? $(date +%H:%M:%S)"
tail -n 2 .tmp/cn_ai.log

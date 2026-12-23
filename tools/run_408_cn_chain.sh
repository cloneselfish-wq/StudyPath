#!/bin/bash
# 408_cn 后续链：等 OCR 完成 → triage → Paddle 仲裁 → AI 复核
cd /y/project/studypath || exit 1
while ! grep -q "\[worker\] done" ocr/work/408_cn/worker.log; do sleep 20; done
echo "== OCR finished $(date +%H:%M:%S)"
.venv-dots/Scripts/python.exe tools/ocr_triage.py --work ocr/work/408_cn --apply > .tmp/cn_triage.log 2>&1
echo "== triage rc=$? $(date +%H:%M:%S)"
python -u tools/ocr_arb.py --work ocr/work/408_cn --stage all > .tmp/cn_arb.log 2>&1
echo "== arb rc=$? $(date +%H:%M:%S)"
.venv-ocr/Scripts/python.exe -u tools/ocr_ai_review.py --work ocr/work/408_cn --stage run --concurrency 2 > .tmp/cn_ai.log 2>&1
echo "== ai rc=$? $(date +%H:%M:%S)"
tail -n 2 .tmp/cn_ai.log

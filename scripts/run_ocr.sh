#!/bin/zsh
# 1年度ぶんのOCRを実行する（設定を変えた4パス + 左3列専用の2パス。並列で10〜20分）
#   使い方: scripts/run_ocr.sh r7
# 先に data/<年度>/raw/pdf/ にPDFを置き、Swift の道具をビルドしておくこと（README 参照）。
set -e
cd "$(dirname "$0")/.."
y=$1
[ -d "data/$y/raw/pdf" ] || { echo "data/$y/raw/pdf がありません"; exit 1; }
OCR_SCALE=3 .build/ocr data/$y/ocr-3x data/$y/raw/pdf/*.pdf > .build/$y-3x.log 2>&1 &
OCR_SCALE=4 .build/ocr data/$y/ocr-4x data/$y/raw/pdf/*.pdf > .build/$y-4x.log 2>&1 &
OCR_SCALE=5 .build/ocr data/$y/ocr-5x data/$y/raw/pdf/*.pdf > .build/$y-5x.log 2>&1 &
OCR_SCALE=5 OCR_LANG_CORRECTION=1 .build/ocr data/$y/ocr-5xc data/$y/raw/pdf/*.pdf > .build/$y-5xc.log 2>&1 &
OCR_SCALE=5 .build/ocr_columns data/$y/ocr-left-5x data/$y/raw/pdf/*tyoubo*.pdf > .build/$y-l5.log 2>&1 &
OCR_SCALE=3.5 .build/ocr_columns data/$y/ocr-left-3x data/$y/raw/pdf/*tyoubo*.pdf > .build/$y-l3.log 2>&1 &
wait
echo "$y done $(date)"

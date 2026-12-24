#!/bin/bash
# st105 #7 重現：iPhone MOV 有 aac＋apple_apac 兩條音軌，短片監視器的 EDL 載入初始 aid=2（own 時）＝apac → mpv 狂噴 "Failed to initialize a decoder for codec 'apple_apac'"
# 用法：repro_apac_aid.sh <含 aac+apac 的 iPhone .MOV>；預期 aid=2 有錯、aid=no 沒錯
F="${1:?iPhone MOV}"; export LC_ALL=C; L=$(printf %s "$F" | wc -c | tr -d ' ')
E="edl://%$L%$F,start=1,length=2;!new_stream;%$L%$F,start=1,length=2"
for a in 2 no; do echo "aid=$a:"; mpv --vo=null --ao=null --length=2 --aid=$a --msg-level=all=error "$E" 2>&1 | head -2; done

# 保存したフレームの比較

採取は作品側で行う。同じ開始地点、入力、乱数、表示範囲、画面取得時点にそろえ、基準と対象を別のディレクトリに保存する。MAME と SDL3 基準描画、SDL3 基準描画と差分描画は別々に比較する。

- `screen.rgb` は左上から行順に並べた RGB24。ヘッダー、行末の余白なし。フレーム 1 から順番に連結する。途中で採取に失敗したら詰めて保存しない。画像列だけでは途中の欠落位置を特定できない。
- `frames.jsonl` は 1 行 1 更新、`frame` は 1 始まりの昇順。例の座標はドット単位。作品側で項目名と単位をそろえ、未取得の値は省略する。

```json
{"frame":1,"input":0,"state":"abc","audio":[],"scroll":{"camera_x":0,"fine_x":0,"split_y":32}}
{"frame":2,"input":1,"state":"def","audio":[],"scroll":{"camera_x":1,"fine_x":1,"split_y":32}}
```

```sh
python3 -I tools/frame_compare.py --reference build/mame --target build/sdl3 \
  --frames 4000 --interval 1000 --width 256 --height 240 --out build/frames-01
python3 -I tools/scroll_compare.py --reference build/mame --target build/sdl3 \
  --frames 4000 --interval 1000 --out build/scroll-01
```

全体比較は JSONL のみ、RGB のみでも使える。スクロール比較には両側の JSONL に `scroll` が必要。両側とも採取していない項目は検証の対象外。RGB 一致だけから内部状態や音の一致を推定しない。

出力先は新規ディレクトリを指定する。区間と全体は `summary.json`、詳細は `details.jsonl` を参照する。終了値は一致 0、差分 1、欠測・入力異常 2。フレーム番号のずらしや画素除外は行わない。

項目名は全区間で固定する。いずれかの更新で現れた項目は両側の全更新で検査し、欠測と差分が同じ更新にあれば両方に数える。スクロール比較でも画面記録があれば RGB を検査する。全体の最大差は差のある項目数（画面を 1 項目とする）、各数値項目では絶対差、RGB では異なる画素数で決める。画素範囲は左上を原点とする両端を含む座標。小数は精度を保つため結果ファイルでは文字列で記録する。

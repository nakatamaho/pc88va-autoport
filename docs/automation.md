# PC-88VA 自動移植キット

このプロジェクトの公用語は日本語です。[Codex に貼り付ける /goal の例](../PROMPTS.md) を用意しています。

Linux / WSL の Bash で、手元の MAME セット ZIP または MAME 対応の媒体を指定する。
**既定では実装前に GitHub の private リポジトリを用意し、未完成のソースと試験報告も保存する。**

初回は作業開始を、再開時は既存の実装と前回の試験記録を Codex の実行前に main に保存する。
各試行で実装後、試験後、査読・最終判断後に変更を commit・push する。不合格でも保存してから再試行する。
`PROGRESS.md` に完成状態、工程、主要試験の合否を記す。以前の記録は Git 履歴で確認できる。
送信候補の検査に失敗した場合は前回のソースを残し、進捗だけを更新する。
生ログ、ROM、生成物は送信しない。送信を避ける場合は最初から `--no-push` を付ける。
Codex の利用枠を消費する。ゲームの規模や解析状況によっては複数回の作業や人手での修正が必要になる。

## Codex CLI の 3 つの役割

`bash pc88vaport.sh romset.zip` で、各段階を別々の
`codex exec --model gpt-6.3-astra --effort medium` として順番に実行する。
このモデルを利用できるアカウントと、上記のオプションをサポートする CLI が必要。

| 役割 | サンドボックス | 記録と判定 |
|---|---|---|
| 実装 | workspace-write | 作品別の作業先を編集し、implementation.md に報告 |
| 査読 | read-only | ビルド・試験に合格したソースと証拠を点検し、review.md の最終行に APPROVED または REJECT |
| 最終判断 | read-only | 査読結果を実装・試験記録と照合し、decision.md の最終行に ACCEPT または REJECT |

査読の不合格を最終判断で覆すことはできない。GitHub 操作は外側のランチャーが担当する。
公開キット pc88va-autoport と、ゲーム別の private リポジトリは別々に管理する。

## 再開と継続実行

実装は作品別に `build/ports/<作品 ID>/implementation.id` を保存し、次の試行や再起動で
`codex exec resume` にその ID を渡す。会話本体はローカルの Codex が管理する。
査読と最終判断は毎回 `--ephemeral` で独立して実行する。会話と作業記録は Git に含めない。

```bash
# まずは送信せず、最大 10 回まで試す
bash pc88vaport.sh romset.zip --persistent --passes 10 --no-push
# 上限なしで実装を続け、途中経過も作品の private リポジトリへ送信する
bash pc88vaport.sh romset.zip --persistent
# 保存した会話が利用できない場合は作業ファイルを残して会話を作り直す
bash pc88vaport.sh romset.zip --new-session --no-push
```

通常は最大 3 試行。`--persistent` 単独では試験や査読が不合格でも再試行し続け、
利用枠とディスクを消費する。Ctrl+C で停止し、同じコマンドで再開できる。
認証・Codex 実行・入出力・送信エラーなどでは停止する。常駐サービスの登録や自動起動は行わない。

## 初回の準備

- Python 3.9 以上、MAME、Git、GitHub CLI、Codex CLI、CMake 3.21 以上、CTest。
- Linux 用の GCC/G++、MinGW-w64 x64 の GCC/G++ と objdump、両環境用の静的 SDL3。
- VA 用のコンパイラー、アセンブラーとエミュレーター。例は Open Watcom 1.9、NASM、DOSBox、vaeg。
  BIOS と対象セットの親 ZIP、デバイス ROM、CHD 等は必要に応じて手元で用意する。
- 生成されたビルドスクリプト、CMake、テストはホスト上で実行される。
  使い捨ての開発環境や専用ユーザーで実行し、不要な個人ファイルや秘密情報を置かない。
  Codex に渡した指示やツールの出力は利用中のモデルに送られ得る。素材の外部送信は禁止しているが、
  自動検査だけではソースへの混入を完全には防げない。最初は `--no-push` で内容を確認できる。

```bash
codex login
gh auth login --hostname github.com --git-protocol https --web
gh auth setup-git --hostname github.com
gh api user --jq .login
git config --get user.name
git config --get user.email
```

Git の名前とメールが未設定なら利用する環境で設定する。下のパスは設置先に置き換える。
変数は必要なものだけ指定する。MAME の既定は PATH 上の mame。

```bash
export SDL3_DIR=/path/to/linux/lib/cmake/SDL3
export SDL3_WIN_DIR=/path/to/mingw/lib/cmake/SDL3
export WATCOM=/path/to/openwatcom-1.9
export VAEG=/path/to/vaeg
export BIOS=/path/to/local-bios
export MAME_SRC=/path/to/mame
```

VA 起動試験の `VAEG` は実行ファイル、`BIOS` は ROM ディレクトリを指定する。
環境変数が未指定の場合は、作品別の `project/build/linux/CMakeCache.txt`、
キットの `build/linux/CMakeCache.txt` の順に有効な設定を探す。
`VAEG` は続いて PATH 上の `vaeg` も探す。起動試験の引数に `VAEG-NOTFOUND` や
空の `--bios` が残っている場合は、長時間の比較を始める前に設定不足を報告する。

## 実行

```bash
bash pc88vaport.sh romset.zip
```

`romset.zip` は手元の ZIP に置き換える。スペースを含むパスは引用符で囲む。
ファイル名とセット名が異なる場合は `--set` に確認済みの MAME セット名を指定する。
ZIP の中身を実行コマンドとして扱わない。

| オプション | 実行範囲 |
|---|---|
| `--inspect` | MAME による検査、機種 XML、設定案。Codex・GitHub は使わない |
| `--prepare` | 検査と作品別の作業先の準備。Codex・GitHub は使わない |
| `--no-push` | 実装、ビルド、試験、査読・最終判断まで。ランチャーの GitHub 処理を省く |
| `--passes 5` | 実装と修正の試行上限を 5 にする。既定は 3。各試行に実装・査読・最終判断で最大 3 回の Codex 呼び出しがある |
| `--verify-only` | 既存のコードを保存して再ビルド・試験し、査読・最終判断を行う。未完成でも push。`--no-push` と併用可 |

```bash
bash pc88vaport.sh romset.zip --prepare
bash pc88vaport.sh romset.zip --no-push --passes 2
bash pc88vaport.sh romset.zip --verify-only
```

## NES とその他の MAME 対応機種

移植元の実行と照合は MAME に統一する。NES は展開済みの単体ファイルを指定する。

```bash
bash pc88vaport.sh game.nes --inspect
bash pc88vaport.sh game.nes --id demo --prepare
bash pc88vaport.sh game.nes --id demo --no-push
# 途中から private に保存する場合
bash pc88vaport.sh game.nes --id demo
```

`.nes` は自動で `--machine nes --slot cart` を選ぶ。地域や機種が違う場合は明示する。
iNES / NES 2.0 のヘッダーと必要容量を調べ、マッパー、SHA-256、装着先を
`reference.json` に記録する。MAME で作業用コピーを 1 秒起動する。
この検査ではプレイの可否やマッパーの完全な対応までは判定できない。

上の `--id demo` の作業先は `build/ports/nes-demo/project/`、送信先は `pc88va-nes-demo`。
省略時は拡張子を除いた小文字のファイル名を使い、使えない文字や長さの場合は SHA-256 の先頭 16 桁を使う。
再開時は同じ ID を指定する。別の媒体に替える場合は別の ID を使う。

他の機種は `mame 機種名 -listmedia` でスロットと拡張子を確認する。
追加の媒体は入力順に `--media` と `--slot` を指定する。必要な BIOS は先頭媒体と同じディレクトリに用意する。

```bash
mame pc88va -listmedia
bash pc88vaport.sh disk1.d88 --machine pc88va --slot flop1 --media disk2.d88 --slot flop2 --inspect
```

## どこに何ができるか

以下はキット内の `build/ports/<セット名または作品 ID>/` からの相対パス。
**ここに作業中のソースがあるので、まとめて削除しない。** バックアップは ROM を含めずに行う。

- `machine.xml`、`verify.log`、`AGENTS.md` は検査結果と設定案。
- `project/` は継続する実装。専用の `AGENTS.md` と `build/input.json`、`build/machine.xml` は再生成される。
  指示の変更はキット側の `tools/port-task.md` に記す。進捗は `project/docs/port.md`。
- `run-*/source/` は `sources.txt` の送信候補だけをコピーしたもの。
  `run-*/linux/game`、`run-*/windows/game.exe`、`run-*/linux/disks/boot.d88` が所定の成果物。
  複数枚のときは続いて `data-001.d88` 以降を使う。配布対象は手書きソースと文書だけ。
- `run-*/commands.log`、`dlls.txt`、`results.xml`、`implementation.md`、`review.md`、`decision.md` は各段階の記録。
  実行できた段階のファイルだけが残る。失敗した場合は `next.txt` を確認し、同じコマンドで続きを実行する。
- `published.txt` は前回送信を照合できたリポジトリ名とコミット ID。更新時に必要。

## 合格と停止の条件

1. セット ZIP では MAME の対象定義、ZIP のサイズ・CRC の候補一致、`-verifyroms` を確認する。
   検査用の親 ZIP 等は指定した ZIP のディレクトリから検索する。
2. `codex exec` を作品別作業先で workspace-write にして実装する。
   目標は単一 CPU 向けの可読 C によるゲーム本体、SDL3 の入出力、VA の直接 256 色二面と起動ディスク。
   製作側に GitHub の操作は任せない。
3. ランチャーが許可されたテキストを空の作業先にコピーし、Linux Release、MinGW、D88 をビルドする。
   Windows の DLL 依存と D88 のセクター構造を確認し、全入力ファイルを読み戻して照合する。
4. CTest の gameplay、sdl、comparison、boot_va、boot_va2 の 5 件を含むテストが必要。
   comparison では Linux・MinGW の両版を実行し、通常・無敵・デモ・開始後無操作の各 10,000 フレームで
   MAME と画面 RGB、音声 PCM、音源書き込み、RAM を比較する。MinGW 版の実行には Windows または Wine を使う。
   複数 CPU・補助 MCU では、割り込みと共有メモリの平滑化について docs/port.md の依存関係表、
   gameplay の境界試験、MAME と受信値や受付時刻を照合した記録もレビューする。
   未登録やスキップは合格にならない。別の読み取り専用 Codex が共通 C 実装の可読性、比較記録、動作試験、
   送信内容を点検する。人間の評価や実機試験を代替する保証はない。
5. 全試験に合格し、査読が APPROVED、最終判断が ACCEPT で、ソースが検査中に変わっていない場合に限り完成とする。
   宛先は github.com で認証中の個人アカウントの `pc88va-<セット名または作品 ID>`。API の 404 だけを新規作成の候補とし、
   private を確認する。既存 main は前回照合した ID と同じ場合だけ更新する。
   違う履歴、公開リポジトリ、認証失敗では強制送信しない。送信後に main の ID を再照合する。

オフラインの動作試験は `python3 -I tools/test_automation.py`。
合成入力、模擬の MAME・Codex・GitHub CLI、ローカル Git を使い、実際のコンパイラーで小さな試験用プログラムを作る。
ゲーム自体の移植精度はこの試験では評価しない。

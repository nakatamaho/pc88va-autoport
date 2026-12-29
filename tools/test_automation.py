"""Offline integration test. No account, real game, or external Git remote."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
(ROOT / "build").mkdir(exist_ok=True)


def program(path, body):
    path.write_text("#!/usr/bin/env bash\nset -eu\n" + body)
    path.chmod(0o755)


with tempfile.TemporaryDirectory(dir=ROOT / "build") as tmp:
    test = Path(tmp)
    dest = test / "kit"
    dest.mkdir()
    for name in ("AGENTS.md", "pc88vaport.sh", "tools/port.py", "tools/automate.py", "tools/frame_budget.py", "tools/frame_compare.py", "tools/scroll_compare.py", "tools/COMPARE.md", "tools/port-task.md"):
        (dest / name).parent.mkdir(exist_ok=True)
        shutil.copy(ROOT / name, dest / name)
    with zipfile.ZipFile(test / "example.zip", "w") as z:
        z.writestr("sample.txt", "synthetic input")
    env = dict(os.environ, PATH=f"{test}:/usr/bin:/bin", TEST=str(test),
               GIT_CONFIG_GLOBAL=str(test / "gitconfig"), GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", MAME=str(test / "mame"))
    for key in ("GH_TOKEN", "GITHUB_TOKEN", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "BIOS", "VAEG", "MSDOS"):
        env.pop(key, None)
    def git(*args):
        return subprocess.check_output(["/usr/bin/git", *args], cwd=test, env=env, text=True).strip()
    git("init", "-q", "--bare", "-b", "main", "origin.git")
    git("config", "--global", "user.name", "Test")
    git("config", "--global", "user.email", "test@example.invalid")
    git("config", "--global", f"url.{test}/origin.git.insteadOf", "https://github.com/test/pc88va-example.git")
    program(test / "git", r'''
if [[ "$1" == remote && "${2:-}" == get-url ]]; then
    echo https://github.com/test/pc88va-example.git
else
    exec /usr/bin/git "$@"
fi
''')
    program(test / "gh", r'''
echo "$*" >> "$TEST/gh.log"
case "$1 $2" in
  'api user') echo test ;;
  'api repos/test/pc88va-example')
    if [[ ! -f "$TEST/private" ]]; then echo 'HTTP 404' >&2; exit 1; fi
    echo "test/pc88va-example ${VISIBILITY:-private}" ;;
  'repo create') test "$3" = test/pc88va-example && test "$4" = --private && touch "$TEST/private" ;;
  *) exit 7 ;;
esac
''')
    program(test / "mame", r'''
if [[ $1 == -listxml && $2 == nes ]]; then
    echo '<mame build="test"><machine name="nes"><description>Fixture NES</description><device type="cartridge"><instance briefname="cart"/><extension name="nes"/></device></machine></mame>'
elif [[ $1 == nes ]]; then
    test "$4" = -cart
    test -f "$5"
    test "$5" != "$TEST/sample.nes"
elif [[ $1 == -listxml ]]; then
    echo '<mame build="test"><machine name="example" cloneof="base"><description>Fixture</description><display rotate="90"/></machine></mame>'
else
    test "$3" = -verifyroms
    test -f "${2%%;*}/example.zip"
fi
''')
    program(test / "codex", r'''
test "$1" = exec
if [[ -n "${EXPECT_PRIVATE:-}" ]]; then
    test -f "$TEST/private"
    /usr/bin/git --git-dir="$TEST/origin.git" show main:PROGRESS.md | grep 未完成 >/dev/null
fi
prompt=$(cat)
grep -F "公用語は日本語" <<<"$prompt" >/dev/null
while [[ $# -gt 0 ]]; do
    case $1 in
        --model) model=$2; shift ;;
        --effort) effort=$2; shift ;;
        --ephemeral) ephemeral=yes ;;
        --json) json=yes ;;
        resume) session=$2; shift ;;
        --sandbox) mode=$2; shift ;;
        --output-last-message) report=$2; shift ;;
    esac
    shift
done
test "$model/$effort" = gpt-6.3-astra/medium
if [[ $mode == read-only ]]; then
    test "$ephemeral" = yes
    test -z "${session:-}"
    if [[ $report == */decision.md ]]; then
        test -s review.md
        grep -F "最終判断を独立" <<<"$prompt" >/dev/null
        echo "${DECISION:-ACCEPT}" > "$report"
        exit
    fi
    test "$report" = "$PWD/review.md"
    grep -F "割り込みと共有メモリの平滑化を監査" <<<"$prompt" >/dev/null
    echo "${REVIEW:-APPROVED}" > "$report"
    exit
fi
test "$mode" = workspace-write
test "$json" = yes
test -z "${ephemeral:-}"
id=12345678-1234-4321-8123-123456789012
if [[ -f attempt ]]; then test "$session" = "$id"; else test -z "${session:-}"; fi
echo '{"type":"thread.started","thread_id":"12345678-1234-4321-8123-123456789012"}'
echo fixture > "$report"
if [[ ! -f attempt ]]; then touch attempt; exit; fi
mkdir -p src docs tools
echo 'int main(void){return 0;}' > src/main.c
echo fixture > README.md
echo test > docs/port.md
echo '# synthetic disk writer' > tools/disk.py
cat >>tools/disk.py <<'END'
from pathlib import Path
import sys, struct
data = (b"IPL"+Path(sys.argv[1]).read_bytes()).ljust(154*8192, b"\0")
d = bytearray(688)
d[27] = 32
for t in range(154):
    struct.pack_into("<I",d,32+4*t,len(d))
    for r in range(8):
        start = (t*8+r)*1024
        d.extend(struct.pack("<4BH8xH",t//2,t%2,r+1,3,8,1024))
        d.extend(data[start:start+1024])
struct.pack_into("<I",d,28,len(d))
Path("disks").mkdir()
Path("disks/boot.d88").write_bytes(d)
END
cat > CMakeLists.txt <<'END'
cmake_minimum_required(VERSION 3.21)
project(test C)
add_executable(game src/main.c)
enable_testing()
foreach(t gameplay sdl comparison boot_va boot_va2)
    add_test(NAME ${t} COMMAND game)
endforeach()
add_custom_target(disk COMMAND python3 -I "${CMAKE_SOURCE_DIR}/tools/disk.py" "${ROM}")
END
printf '%s\n' AGENTS.md README.md docs/port.md CMakeLists.txt src/main.c tools/disk.py >sources.txt
''')
    project = test / "pc88va-example"
    project.mkdir()
    (test / "example.zip").rename(project / "example.zip")
    launcher = test / "pc88vaport.sh"
    launcher.symlink_to(dest / "pc88vaport.sh")
    def launch(*args, fail=None, image=None, cwd=project, **extra):
        inputs = [image] if image else []
        result = subprocess.run([launcher, *inputs, *args],
                                cwd=cwd, env=dict(env, **extra), text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if (fail is None and result.returncode) or (fail and (not result.returncode or fail not in result.stdout)):
            raise RuntimeError(result.stdout)
    nes = test / "pc88va-nes-sample"
    nes.mkdir()
    launch("--inspect", cwd=nes, fail="カレントに ZIP")
    sample = nes / "sample.nes"
    sample.write_bytes(bytes(16))
    launch("--inspect", cwd=nes, fail="ヘッダー")
    header = b"NES\x1a" + bytes([1, 1]) + bytes(10)
    sample.write_bytes(header)
    launch("--inspect", cwd=nes, fail="容量")
    sample.write_bytes(header + bytes(16384 + 8192))
    launch("--inspect", "--slot", "flop1", cwd=nes, fail="対応していません")
    launch("--no-push", "--passes", "1", cwd=nes, fail="sources.txt")
    launch("--no-push", "--persistent", "--passes", "2", cwd=nes)
    config = json.loads((nes / "build/input.json").read_text())
    assert config["MAME_SYSTEM"] == "nes" and config["media"][0]["slot"] == "cart"
    assert "mapper 0" in (nes / "AGENTS.md").read_text()
    for filename in ("frame_budget.py", "frame_compare.py", "scroll_compare.py", "COMPARE.md"):
        assert (nes / "tools" / filename).read_bytes() == (dest / "tools" / filename).read_bytes()
    assert Path(config["ROM"]).read_bytes() == sample.read_bytes()
    sample.write_bytes(header + bytes(16384 + 8192) + b"x")
    launch("--prepare", cwd=nes, fail="異なる媒体")
    base = project / "build/ports/example"
    other = test / "other"
    other.mkdir()
    shutil.copy(project / "example.zip", other)
    shutil.copy(project / "example.zip", other / "parent.zip")
    launch("--inspect", cwd=other, fail="入力候補が複数")
    launch("--inspect", cwd=other, image="example.zip")
    launch("--prepare", cwd=dest, image=project / "example.zip", fail="キット内")
    launch("--inspect")
    assert not (project / "AGENTS.md").exists()
    sentinel = other / "AGENTS.md"
    sentinel.write_text("既存の指針")
    launch("--prepare", cwd=other, image="example.zip", fail="上書きを停止")
    assert sentinel.read_text() == "既存の指針"
    shutil.copy(project / "example.zip", project / "parent.zip")
    launch("--prepare")
    assert not (base / "project").exists()
    assert not (project / "pc88va-example").exists()
    assert not (dest / "build").exists()
    assert json.loads((project / "build/input.json").read_text())["ROM"] == str(project / "example.zip")
    cache = project / "build/linux/CMakeCache.txt"
    cache.parent.mkdir()
    cache.write_text(f"VAEG:FILEPATH={test}/mame\nBIOS:PATH={test}\nMSDOS:FILEPATH={test}/mame\n")
    launch("--prepare")
    saved = json.loads((project / "build/input.json").read_text())
    assert saved["MSDOS"] == str(test / "mame")
    assert saved["VAEG"] == str(test / "mame") and saved["BIOS"] == str(test)
    launch("--prepare", VAEG=str(test), fail="実行可能なファイル")
    launch("--prepare", BIOS=str(test / "mame"), fail="ディレクトリ")
    launch("--prepare", VAEG=str(test / "codex"), BIOS=str(project))
    saved = json.loads((project / "build/input.json").read_text())
    assert saved["VAEG"] == str(test / "codex") and saved["BIOS"] == str(project)
    assert "公用語は日本語" in (project / "AGENTS.md").read_text()
    assert "面選択・無敵モードとスクリーンバジェット" in (project / "AGENTS.md").read_text()
    guide = (project / "AGENTS.md").read_text()
    assert "最重要リファレンス" in guide
    assert "Linux・MinGW 共通の SDL3/C 版の可読性" in guide
    assert "各条件の先頭から 10,000 フレーム" in guide and "音声 PCM" in guide
    assert "複数 CPU の統合に伴う変更の分類" in guide
    assert "共有値の可視時刻を境界の前後で試験" in guide
    assert "rotate=90" in (project / "AGENTS.md").read_text()
    assert not (test / "gh.log").exists()
    def progress():
        return git("--git-dir=origin.git", "show", "main:PROGRESS.md")
    budget = project / "tools/frame_budget.py"
    budget.write_text("# 作品独自の計測器\n")
    launch("--passes", "1", EXPECT_PRIVATE="yes", fail="sources.txt")
    assert budget.read_text() == "# 作品独自の計測器\n"
    assert "ソース検査未合格" in progress(), progress()
    assert (base / "implementation.id").is_file()
    assert not (test / "implementation.id").exists()
    launch(EXPECT_PRIVATE="yes")
    assert progress().startswith("# 完成")
    assert "実装後・検証前" in git("--git-dir=origin.git", "log", "--format=%s")
    first = git("--git-dir=origin.git", "rev-parse", "main")
    cmake = project / "CMakeLists.txt"
    original = cmake.read_text()
    cmake.write_text(original.replace("COMMAND game)", 'COMMAND game --vaeg VAEG-NOTFOUND --bios "")'))
    launch("--verify-only", "--no-push", fail="設定不足 BIOS, VAEG")
    cmake.write_text(original.replace(" boot_va2)", ")"))
    launch("--verify-only", "--no-push", fail="必須試験が未合格")
    assert git("--git-dir=origin.git", "rev-parse", "main") == first
    cmake.write_text(original.replace("enable_testing()", "enable_testing()\nadd_test(NAME extra COMMAND ${CMAKE_COMMAND} -E false)"))
    launch("--verify-only", fail="失敗 ctest")
    assert "ビルド・試験未合格" in progress() and "全 6 件" in progress()
    assert git("--git-dir=origin.git", "show", "main:CMakeLists.txt") == cmake.read_text().strip()
    cmake.write_text(original)
    writer = project / "tools/disk.py"
    program_text = writer.read_text()
    writer.write_text(program_text.replace("Path(sys.argv[1]).read_bytes()", "b'wrong'"))
    launch("--verify-only", "--no-push", fail="元 ZIP の照合に失敗")
    writer.write_text(program_text)
    launch("--verify-only", REVIEW="REJECT", fail="レビュー未承認")
    launch("--verify-only", DECISION="REJECT", fail="最終判断未承認")
    assert "最終判断未合格" in progress()
    assert "全試験合格・査読待ち" in git("--git-dir=origin.git", "log", "--format=%s")
    assert "査読未合格" in git("--git-dir=origin.git", "log", "--format=%s")
    assert "comparison　合格" in progress()
    manifest = project / "sources.txt"
    files = manifest.read_text()
    manifest.write_text(files + "rom.zip\n")
    launch("--verify-only", fail="送信対象外")
    assert "rom.zip" not in git("--git-dir=origin.git", "show", "main:sources.txt")
    assert "ソース検査未合格" in progress()
    manifest.write_text(files)
    launch("--verify-only", VISIBILITY="public", fail="非公開設定")
    launch("--verify-only")
    head = git("--git-dir=origin.git", "rev-parse", "main")
    assert progress().startswith("# 完成")
    assert head in (base / "published.txt").read_text()
    assert set(git("--git-dir=origin.git", "ls-tree", "-r", "--name-only", "main").splitlines()) == set(files.splitlines()) | {"sources.txt", "PROGRESS.md"}
    (project / "README.md").write_text("changed\n")
    launch("--verify-only")
    assert git("--git-dir=origin.git", "show", "main:README.md") == "changed"
    (base / "published.txt").write_text("other repository")
    launch("--verify-only", fail="前回の送信記録")
    print("合格　実装前の非公開作成、途中保存、失敗報告、完成判定、日本語設定、準備、セッション再開、再試行、送信抑止、試験不足、ディスク異常、査読、最終判断、除外、非公開設定、初回送信、更新、履歴不一致")

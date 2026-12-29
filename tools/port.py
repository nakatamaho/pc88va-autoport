"""MAME セットまたはエミュレーター用イメージから移植作業を開始する。"""
import hashlib
import json
import argparse
import runpy
import fcntl
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def setting(name, project=None):
    """明示指定を優先し、VA 起動試験には対象作品の設定も利用する。"""
    def valid(path):
        if name == "VAEG":
            return path.is_file() and os.access(path, os.X_OK)
        if name == "MSDOS":
            return path.is_file()
        return path.is_dir()

    if os.environ.get(name):
        value = os.environ[name]
        if name == "VAEG":
            value = shutil.which(value) or value
        path = Path(value).expanduser().resolve()
        if name in ("VAEG", "BIOS", "MSDOS") and not valid(path):
            kind = {"VAEG": "実行可能なファイル", "BIOS": "ディレクトリ", "MSDOS": "起動媒体"}[name]
            raise ValueError(f"{name} に有効な{kind}を指定してください {path}")
        return path
    build = "windows" if name == "SDL3_WIN_DIR" else "linux"
    roots = [] if name == "MSDOS" else [ROOT]
    if project is not None and name in ("VAEG", "BIOS", "MSDOS"):
        roots.insert(0, project)
    key = "SDL3_DIR" if name == "SDL3_WIN_DIR" else name
    for root in roots:
        cache = root / "build" / build / "CMakeCache.txt"
        if not cache.is_file():
            continue
        for line in cache.read_text().splitlines():
            if line.startswith(key + ":") and "=" in line:
                value = Path(line.split("=", 1)[1])
                if value.is_absolute() and valid(value):
                    return value.resolve()
    if name == "VAEG" and (binary := shutil.which("vaeg")):
        return Path(binary).resolve()
    return None


def inspect(mame, rom, name, out):
    xml = subprocess.check_output([mame, "-listxml", name], cwd=out)
    root = ET.fromstring(xml)
    machine = next((m for m in root.findall("machine") if m.get("name") == name), None)
    if machine is None or machine.get("isdevice") == "yes":
        sys.exit(f"MAME のゲームセットを確認できません。 {name}")
    (out / "machine.xml").write_bytes(xml)
    with zipfile.ZipFile(rom) as z:
        contents = {(i.file_size, f"{i.CRC:08x}") for i in z.infolist() if not i.is_dir()}
    expected = {(int(r.get("size")), r.get("crc")) for r in machine.findall("rom")
                if r.get("size") and r.get("crc")}
    if expected and not contents.intersection(expected):
        sys.exit("指定 ZIP に対象セットと一致するサイズ・CRC の ROM がありません。")

    # Give MAME the exact input under its canonical name. Sibling archives
    # remain available for parent sets and BIOS dependencies.
    with tempfile.TemporaryDirectory(dir=out) as slot:
        (Path(slot) / (name + ".zip")).symlink_to(rom)
        paths = f"{slot};{rom.parent}"
        result = subprocess.run([mame, "-rompath", paths, "-verifyroms", name],
                                cwd=out, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True)
    (out / "verify.log").write_text(result.stdout)
    print(result.stdout, end="", flush=True)
    if result.returncode:
        sys.exit(f"検査失敗。親セット・BIOS・CHD などを確認してください。 {out/'verify.log'}")

    def items(tag):
        return machine.findall(tag)

    def describe(tag, keys):
        return "、".join(" ".join(f"{k}={node.get(k)}" for k in keys if node.get(k))
                         for node in items(tag)) or "記載なし"

    rows = [
        ("作品・版", machine.findtext("description", name)),
        ("作業先・GitHub・ブランチ", "要調査（private）"),
        ("MAME・セット・入力", f"{root.get('build', '')} / {name} / ローカル ZIP"),
        ("依存先", "、".join(f"{k}={machine.get(k)}" for k in ("cloneof", "romof", "sampleof")
                          if machine.get(k)) or "親の記載なし。デバイス依存は XML で確認"),
        ("追加素材", f"disk {len(items('disk'))}、sample {len(items('sample'))}、BIOS 選択肢 {len(items('biosset'))}"),
        ("基板・チップ", machine.get("sourcefile", "") + " / " + describe("chip", ("type","name","clock"))),
        ("映像", describe("display", ("type","rotate","width","height","refresh"))),
        ("操作・試験", describe("input/control", ("player","type","ways","buttons")) + "。実操作は要調査"),
        ("VA の指定・実装", "要調査"),
        ("実装・ビルド", "要調査"),
        ("起動媒体", "要調査"),
        ("登録手順", "要調査。旧作品の宛先を使わない"),
        ("現状・未確認事項", "MAME ROM 検査のみ。動作・移植状況は別途確認"),
    ]
    print(rows[0][1], flush=True)
    write_guide(out, rows)


def write_guide(out, rows):
    guide = (ROOT / "AGENTS.md").read_text()
    header, rest = guide.split("| 項目 | 今回の対象 |", 1)
    _, body = rest.split("## 共通方針", 1)
    table = "| 項目 | 今回の対象 |\n|---|---|\n"
    for key, value in rows:
        value = value.replace("|", "&#124;").replace("\n", " ")
        table += f"| {key} | {value} |\n"
    (out / "AGENTS.md").write_text(header + table + "\n## 共通方針" + body)
    print(f"調査用の設定案 {out/'AGENTS.md'}", flush=True)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def nes_header(path):
    """iNES / NES 2.0 のヘッダーが示す最小ファイル長を検査する。"""
    with path.open("rb") as f:
        header = f.read(16)
    if len(header) != 16 or header[:4] != b"NES\x1a":
        raise ValueError("iNES / NES 2.0 ヘッダーが不正です")
    extended = (header[7] & 12) == 8

    def capacity(low, high, unit):
        if not extended:
            return low * unit
        if high == 15:
            return (1 << (low >> 2)) * (2 * (low & 3) + 1)
        return (high * 256 + low) * unit

    prg = capacity(header[4], header[9] & 15, 16384)
    chr_rom = capacity(header[5], header[9] >> 4, 8192)
    trainer = 512 if header[6] & 4 else 0
    if not prg or path.stat().st_size < 16 + trainer + prg + chr_rom:
        raise ValueError("NES の PRG・CHR・トレーナーの容量とファイル長が一致しません")
    mapper = (header[6] >> 4) | (header[7] & 240)
    if extended:
        mapper |= (header[8] & 15) << 8
    return dict(format="NES 2.0" if extended else "iNES", mapper=mapper,
                prg=prg, chr=chr_rom, trainer=trainer)


def inspect_media(mame, args, paths, name, out):
    system = args.machine
    xml = subprocess.check_output([mame, "-listxml", system], cwd=out)
    root = ET.fromstring(xml)
    machine = root.find(f"machine[@name='{system}']")
    if machine is None or machine.get("isdevice") == "yes":
        raise ValueError(f"MAME の機種を確認できません。 {system}")
    devices = {}
    for device in machine.findall("device"):
        instance = device.find("instance")
        if instance is not None:
            devices[instance.get("briefname")] = {e.get("name") for e in device.findall("extension")}
    slots = args.slot or (["cart"] if paths[0].suffix.lower() == ".nes" else [])
    if len(slots) != len(paths) or len(set(slots)) != len(slots):
        raise ValueError("媒体ごとに異なる --slot を指定してください。mame 機種名 -listmedia で確認できます")
    if len(set(p.name.casefold() for p in paths)) != len(paths):
        raise ValueError("媒体のファイル名が重複しています")

    media = []
    for path, slot in zip(paths, slots):
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"空または存在しないイメージです。 {path}")
        ext = path.suffix.lower().lstrip(".")
        if ext not in devices.get(slot, set()):
            raise ValueError(f"{system} の -{slot} は .{ext} に対応していません。mame {system} -listmedia で確認してください")
        item = dict(slot=slot, size=path.stat().st_size, sha256=digest(path), format=ext)
        if ext == "nes":
            item.update(nes_header(path))
        media.append(item)
    identity = out / "media-id.json"
    if identity.exists() and json.loads(identity.read_text()) != media:
        raise ValueError("同じ作品 ID に異なる媒体が登録されています。別の --id を指定してください")

    # MAME には作業用コピーだけを渡す。設定や NVRAM も毎回初期化する。
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        command = [mame, system, "-rompath", str(paths[0].parent)]
        for i, (path, slot) in enumerate(zip(paths, slots)):
            copy = Path(tmp) / f"media{i}{path.suffix.lower()}"
            shutil.copyfile(path, copy)
            command += ["-" + slot, str(copy)]
        command += ["-video", "none", "-sound", "none", "-nothrottle", "-skip_gameinfo",
                    "-seconds_to_run", "1", "-noreadconfig"]
        result = subprocess.run(command, cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=90, env=dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"))
    (out / "verify.log").write_bytes(result.stdout)
    if result.returncode:
        raise ValueError(f"MAME 起動試験に失敗しました。BIOS と媒体を確認してください。 {out/'verify.log'}")
    (out / "machine.xml").write_bytes(xml)
    (out / "reference.json").write_text(json.dumps(dict(machine=system, media=media), indent=2))
    machine_name = machine.findtext("description", system)
    rows = [
        ("作品・版", f"{name}（版は要確認）"),
        ("作業先・GitHub・ブランチ", "要調査（private）"),
        ("MAME・機種", f"{root.get('build', '')} / {system} / {machine_name}"),
        ("入力媒体", "、".join(f"-{m['slot']} {m['format']} {m['size']} バイト" for m in media)),
        ("基板・チップ", "、".join(c.get("name","") for c in machine.findall("chip"))),
        ("映像", "、".join(f"{d.get('width')}×{d.get('height')} {d.get('refresh')} Hz" for d in machine.findall("display"))),
        ("操作・試験", "機種定義と実際のソフトの操作を確認"),
        ("VA の指定・実装", "要調査"), ("実装・ビルド", "要調査"),
        ("起動媒体", "要調査"), ("登録手順", "要調査。旧作品の宛先を使わない"),
        ("現状・未確認事項", "MAME の短時間起動のみ。実装状況は docs/port.md に記録"),
    ]
    if "mapper" in media[0]:
        rows.insert(4, ("NES ヘッダー", f"mapper {media[0]['mapper']}、PRG {media[0]['prg']}、CHR {media[0]['chr']} バイト"))
    print(f"MAME {system} {' '.join('-' + s for s in slots)} の短時間起動に成功。作品 ID {name}", flush=True)
    write_guide(out, rows)
    if args.inspect:
        return
    copies = []
    for path, item in zip(paths, media):
        dest = out / "input" / item["sha256"] / path.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            shutil.copyfile(path, dest)
        if dest.is_symlink() or digest(dest) != item["sha256"]:
            raise ValueError(f"作業用コピーを確認してください。 {dest}")
        copies.append(str(dest))
    identity.write_text(json.dumps(media))
    return dict(INPUT_KIND="mame_media", MAME=mame, MAME_SYSTEM=system, ROMSET=name,
                ROM=copies[0], ROMDIR=str(paths[0].parent), MEDIA=copies, media=media)


def local_input(project, selected):
    """親セットが同居するときは、指定セットまたは作品名と一致する ZIP を優先する。"""
    candidates = sorted(p for p in project.iterdir()
                        if p.suffix.lower() in (".zip", ".nes") and p.is_file())
    if not candidates:
        raise ValueError("カレントに ZIP または .nes を置くか、入力ファイルを指定してください")
    if len(candidates) == 1:
        return candidates[0]
    key = selected or (project.name[7:] if project.name.startswith("pc88va-") else None)
    if key:
        matches = [p for p in candidates if p.name.lower() == f"{key.lower()}.zip"]
        if len(matches) == 1:
            return matches[0]
    raise ValueError("入力候補が複数あります。ファイル名を指定してください " +
                     "、".join(p.name for p in candidates))


def check_project(project, name):
    if project.name.startswith("pc88va-") and project.name != f"pc88va-{name}":
        raise ValueError(f"作品ディレクトリ名と対象が一致しません {project.name} / {name}")
    info = project / "build/input.json"
    if info.exists():
        if not info.is_file() or json.loads(info.read_text()).get("ROMSET") != name:
            raise ValueError("前回と作品 ID が異なります。別のディレクトリで実行してください")
    elif any((project / f).exists() for f in ("AGENTS.md", "CMakeLists.txt", "sources.txt")):
        raise ValueError("既存のプロジェクトへの上書きを停止しました。作品専用のディレクトリで実行してください")
    for path in (info, project / "AGENTS.md", project / "build/machine.xml", project / "build/reference.json"):
        if path.is_symlink():
            raise ValueError(f"作業ファイルのリンクは使用できません {path}")


def main():
    parser = argparse.ArgumentParser(prog="pc88vaport.sh", description=
        "既定は Codex による移植、Linux・Windows・D88 の検証と GitHub private push")
    parser.add_argument("input", nargs="?", type=Path, help="入力媒体（省略時はカレントの ZIP または .nes）")
    parser.add_argument("--id", help="媒体用の作品 ID。例 demo")
    parser.add_argument("--machine", help="MAME 機種名。.nes は既定で nes")
    parser.add_argument("--slot", action="append", help="MAME 媒体名。.nes は既定で cart")
    parser.add_argument("--media", action="append", default=[], type=Path, help="追加媒体。対応する --slot も指定")
    parser.add_argument("--set", dest="name", help="ZIP 名と異なる MAME セット名")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--inspect", action="store_true", help="検査と設定案の生成のみ")
    mode.add_argument("--prepare", action="store_true", help="Codex の作業先を用意して終了")
    mode.add_argument("--verify-only", action="store_true", help="既存の実装を再ビルド・レビュー")
    adapter = ROOT / "tools/prototype.py"
    parser.set_defaults(prototype=False, desktop=False)
    if adapter.exists():
        mode.add_argument("--prototype", action="store_true", help="既存の試作だけをビルド")
        mode.add_argument("--desktop", action="store_true", help="既存の試作と Linux SDL3・CTest のみ")
    parser.add_argument("--no-push", action="store_true", help="GitHub に接続しない")
    parser.add_argument("--new-session", action="store_true", help="実装の会話を新しくする。作業ファイルは維持")
    parser.add_argument("--persistent", action="store_true", help="試験・査読・判断の不合格時に再試行を続ける（--passes で上限指定）")
    parser.add_argument("--passes", type=int, help="実装・修正の最大回数（既定 3）")
    args = parser.parse_args()
    if (args.new_session or args.persistent) and (args.prepare or args.inspect or args.verify_only or args.desktop or args.prototype):
        parser.error("--persistent と --new-session は実装時専用です")
    if args.passes is None and not args.persistent:
        args.passes = 3
    if args.passes is not None and args.passes < 1:
        parser.error("--passes は 1 以上")
    project = Path.cwd()
    rom = args.input.absolute() if args.input else local_input(project, args.name)
    if not rom.is_file():
        parser.error(f"入力が見つかりません。 {rom}")
    mame = shutil.which(os.environ.get("MAME", "mame"))
    if not mame:
        parser.error("MAME が必要です。MAME に実行ファイルのパスを指定できます。")
    mame = str(Path(mame).resolve())
    if rom.suffix.lower() == ".nes" and not args.machine:
        args.machine = "nes"
    if args.machine:
        if args.name or args.prototype or args.desktop:
            parser.error("機種と媒体を指定するときは --set や試作オプションを使えません")
        if not re.fullmatch(r"[a-z0-9_]+", args.machine):
            parser.error("MAME の機種名を指定してください")
        key = args.id or rom.stem.lower()
        if not args.id and not re.fullmatch(r"[a-z0-9_][a-z0-9_.-]{0,59}", key):
            key = digest(rom)[:16]
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,59}", key):
            parser.error("有効な --id を指定してください")
        name = f"{args.machine}-{key}"
    else:
        if args.id or args.media or args.slot or rom.suffix.lower() != ".zip":
            parser.error("ZIP と .nes 以外は --machine と --slot を指定してください")
        if not zipfile.is_zipfile(rom):
            parser.error(f"読み取り可能な ZIP を指定してください。 {rom}")
        name = args.name or rom.stem.lower()
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,79}", name):
        parser.error("有効な作品 ID または MAME セット名を指定してください")
    out = project / "build/ports" / name
    if out.resolve() != out:
        parser.error(f"管理ディレクトリのリンクは使用できません {out}")
    if not args.inspect and project == ROOT:
        parser.error("キット内では実装できません。作品用ディレクトリに移動して実行してください")
    out.mkdir(parents=True, exist_ok=True)
    with (project / "build/ports/.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not args.inspect:
            check_project(project, name)
        if args.machine:
            paths = [rom, *(p.absolute() for p in args.media)]
            inputs = inspect_media(mame, args, paths, name, out)
        else:
            inspect(mame, rom, name, out)
            if args.prototype or args.desktop:
                return runpy.run_path(str(adapter))["build"](out, name, rom, mame, args.desktop, setting)
            inputs = dict(INPUT_KIND="mame", MAME_SYSTEM=name, ROM=str(rom), ROMSET=name, ROMDIR=str(rom.parent), MAME=mame)
        if args.inspect:
            return
        for key in ("WATCOM", "SDL3_DIR", "SDL3_WIN_DIR", "VAEG", "BIOS", "MSDOS", "MAME_SRC"):
            value = setting(key, project)
            if value:
                inputs[key] = str(value)
        driver = runpy.run_path(str(ROOT / "tools/automate.py"))
        driver["automate"](out, project, inputs, args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile, ET.ParseError) as exc:
        sys.exit(str(exc))

"""2つの採取ディレクトリの frames.jsonl と連続 RGB24 の screen.rgb を照合する。"""
import argparse
from contextlib import ExitStack
from decimal import Decimal, DecimalException, localcontext
import json
from pathlib import Path
import sys
import tempfile


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('項目名が重複しています')
    return obj


def finite(value):
    number = Decimal(value)
    if not number.is_finite():
        raise ValueError('有限の数値が必要です')
    return number


def difference(a, b):
    if type(a) not in (int, Decimal) or type(b) not in (int, Decimal):
        return 1
    if type(a) is type(b) is int:
        return abs(a - b)
    a, b = Decimal(a), Decimal(b)
    # 最上位から最下位までと繰り上がりの1桁を確保する。
    digits = max(a.adjusted(), b.adjusted()) - min(a.as_tuple().exponent, b.as_tuple().exponent) + 2
    with localcontext() as ctx:
        if digits > ctx.Emax:
            raise ValueError('小数の桁の範囲が広すぎます')
        ctx.prec = digits
        return abs(a - b)


def read_rows(path, limit, scroll):
    rows = {}
    previous = 0
    if path.exists():
        with path.open(encoding='utf-8') as source:
            for line, text in enumerate(source, 1):
                try:
                    obj = json.loads(text, object_pairs_hook=unique_object,
                                     parse_float=finite, parse_constant=finite)
                    if not isinstance(obj, dict):
                        raise ValueError('オブジェクトが必要です')
                    number = obj.pop('frame', None)
                    if type(number) is not int or number <= previous:
                        raise ValueError('frame は1以上の整数で昇順に指定してください')
                    previous = number
                    if scroll:
                        obj = obj.get('scroll', {})
                        if not isinstance(obj, dict):
                            raise ValueError('scroll はオブジェクトで指定してください')
                    if number <= limit:
                        rows[number] = obj
                except ValueError as exc:
                    raise ValueError(f'{path} の {line} 行目で {exc}') from exc
    return rows


def same(a, b):
    # Python では真偽値と 0 / 1 が等しくなるため入れ子でも型を調べる。
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(
            same(v, b[k]) for k, v in a.items())
    if isinstance(a, list):
        return isinstance(b, list) and len(a) == len(b) and all(
            same(x, y) for x, y in zip(a, b))
    return isinstance(a, bool) == isinstance(b, bool) and a == b


def compare_rgb(a, b, width):
    if a == b:
        return {}
    pixels = 0
    result = {}
    for i in range(0, len(a), 3):
        if a[i:i+3] == b[i:i+3]:
            continue
        y, x = divmod(i // 3, width)
        if not pixels:
            result = dict(x=x, y=y, reference=list(a[i:i+3]), target=list(b[i:i+3]))
            left = right = x
            top = y
        left, right = min(left, x), max(right, x)
        bottom = y
        pixels += 1
    result.update(pixels=pixels, bbox=[left, top, right, bottom])
    return result


def counts():
    return dict(matched=0, different=0, missing=0, first_missing=None,
                first_difference=None, max_difference=None)


def summary(start, names, rgb):
    return dict(counts(), start=start, fields={k: counts() for k in names},
                rgb=counts() if rgb else None)


def record(stats, number, detail, metric):
    if not detail:
        stats['matched'] += 1
        return
    if detail.get('missing'):
        stats['missing'] += 1
        if not stats['first_missing']:
            stats['first_missing'] = dict(frame=number, missing=detail['missing'])
    if metric in detail:
        stats['different'] += 1
        event = dict(frame=number, **detail)
        if not stats['first_difference']:
            stats['first_difference'] = event
        maximum = stats['max_difference']
        if not maximum or detail[metric] > maximum[metric]:
            stats['max_difference'] = event


def accumulate(stats, row):
    number = stats['end'] = row['frame']
    missing, changed = {}, {}
    for key, detail in row['fields'].items():
        record(stats['fields'][key], number, detail, 'delta')
        if 'missing' in detail:
            missing.setdefault('fields', {})[key] = detail['missing']
        elif detail:
            changed[key] = detail
    rgb = row['rgb']
    if rgb is not None:
        record(stats['rgb'], number, rgb, 'pixels')
        if 'missing' in rgb:
            missing['rgb'] = rgb['missing']
    if row.get('missing'):
        missing['frames.jsonl'] = row['missing']
    detail = {}
    if missing:
        detail['missing'] = missing
    count = len(changed) + int(bool(rgb and 'pixels' in rgb))
    if count:
        detail.update(count=count, fields=changed)
        if rgb and 'pixels' in rgb:
            detail['rgb'] = rgb
    record(stats, number, detail, 'count')


def compare(args, scroll, stack):
    sides = {'reference': args.reference, 'target': args.target}
    size = args.width * args.height * 3
    rows, screens, incomplete = {}, {}, []
    need_rows = scroll
    for side, directory in sides.items():
        if not directory.is_dir():
            raise ValueError(f'採取ディレクトリがありません {directory}')
        path = directory / 'frames.jsonl'
        need_rows |= path.exists()
        rows[side] = read_rows(path, args.frames, scroll)
        path = directory / 'screen.rgb'
        if path.exists():
            if path.stat().st_size % size:
                incomplete.append(side)
                print(f'RGB 画像の末尾が不完全です {path}', file=sys.stderr)
            screens[side] = stack.enter_context(path.open('rb'))

    # 後から出現する項目も先頭から検査し、両側同時の欠測も数える。
    names = sorted({k for data in rows.values() for row in data.values() for k in row})
    overall = summary(1, names, screens)
    intervals = []
    if args.out:
        out = args.out
        out.mkdir(parents=True)
    else:
        build = Path(__file__).resolve().parents[1] / 'build'
        build.mkdir(exist_ok=True)
        out = Path(tempfile.mkdtemp(dir=build, prefix='scroll-' if scroll else 'frame-'))
    print(f'比較記録 {out}')
    with (out / 'details.jsonl').open('w', encoding='utf-8') as log:
        for number in range(1, args.frames + 1):
            if (number - 1) % args.interval == 0:
                intervals.append(summary(number, names, screens))
            values = {s: data.get(number, {}) for s, data in rows.items()}
            row = dict(frame=number, fields={}, rgb=None)
            if need_rows or not screens:
                row['missing'] = [s for s in sides if not values[s]]
            for name in names:
                missing = [s for s in sides if name not in values[s]]
                detail = {}
                if missing:
                    detail['missing'] = missing
                else:
                    a, b = values['reference'][name], values['target'][name]
                    if not same(a, b):
                        detail.update(reference=a, target=b, delta=difference(a, b))
                row['fields'][name] = detail
            if screens:
                images = {s: stream.read(size) for s, stream in screens.items()}
                missing = [s for s in sides if len(images.get(s, b'')) != size]
                row['rgb'] = dict(missing=missing) if missing else compare_rgb(
                    images['reference'], images['target'], args.width)
            accumulate(overall, row)
            accumulate(intervals[-1], row)
            print(json.dumps(row, default=str, allow_nan=False), file=log)
    report = dict(overall=overall, intervals=intervals, mode='scroll' if scroll else 'frame',
                  options=vars(args), incomplete_rgb=incomplete)
    with (out / 'summary.json').open('w', encoding='utf-8') as dest:
        json.dump(report, dest, default=str, indent=2, allow_nan=False)
    for stats in intervals + [overall]:
        label = '全体' if stats is overall else '区間'
        print(f"{label} {stats['start']}-{stats['end']} 一致 {stats['matched']} "
              f"差分 {stats['different']} 欠測 {stats['missing']}")
        if stats['different']:
            print(f"  初差 {stats['first_difference']['frame']} "
                  f"最大 {stats['max_difference']['count']} 項目 "
                  f"更新 {stats['max_difference']['frame']}")
        if stats['rgb'] and stats['rgb']['different']:
            peak = stats['rgb']['max_difference']
            print(f"  RGB 最大 {peak['pixels']} 画素 更新 {peak['frame']} 範囲 {peak['bbox']}")
    return 2 if incomplete or overall['missing'] else int(bool(overall['different']))


def main(scroll=False):
    parser = argparse.ArgumentParser(description='スクロールと画面を比較' if scroll else __doc__)
    for side in ('reference', 'target'):
        parser.add_argument('--' + side, required=True, type=Path)
    for name, default in [('width', 256), ('height', 240), ('frames', 4000), ('interval', 1000)]:
        parser.add_argument('--' + name, type=int, default=default)
    parser.add_argument('--out', type=Path, help='新規出力ディレクトリ。省略時は build 内に作成')
    args = parser.parse_args()
    if min(args.width, args.height, args.frames, args.interval) <= 0:
        parser.error('寸法、更新数、区間長は正の整数で指定してください')
    try:
        with ExitStack() as stack:
            return compare(args, scroll, stack)
    except (OSError, ValueError, DecimalException, OverflowError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    sys.exit(main())

"""VA・VA2 の版間比較。作品別の採取器を起動し、集計と比較をローカルで行う。

採取器との受け渡し
  python3 -I tools/budget_capture.py /絶対パス/request.json で呼び出す。
  要求には version, model, stage（文字列）, height, invincible, frames（更新数）,
  keys（入力ファイルの絶対パスか null）が入る。指定面で操作できる最初の更新を
  1 とし、面終了で止める。指定条件を実測で確認し、失敗時は非ゼロで終了する。
  同じフォルダに capture.json を保存する。各フィールドは次のとおり。

  version, model, stage, height, invincible  確認した版と実行条件
  binary       実行ファイルの SHA-256（小文字）
  reason       採取を終えた理由
  conditions   両版で一致すべき条件の辞書。clock は動作 Hz、period は実周期の
               クロック数、first は開始番号、keys は入力列の識別子。sound,
               draw に音源・描画条件を入れ、必要なら乱数の初期値なども加える。
  frames       更新ごとの辞書の配列。index は連番、state はゲーム状態の比較用
               識別子、total は待ち込みクロック数、published と skipped は公開数と
               見送り数。parts は排他的な内訳の辞書。wait を含め合計を total に
               合わせる。転送量などは parts の外に置く。回数と時間は非負整数。
"""
import argparse
import json
import math
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def check(ok, message):
    if not ok:
        raise ValueError(message)


def validate(record, req):
    for key in ('version','model','stage','height','invincible'):
        check(record[key]==req[key],f'条件の不一致 {key}')
    check(re.fullmatch('[0-9a-f]{64}',record['binary']), '実行ファイルの SHA-256 が不正')
    cond = record['conditions']
    for key in ('keys','sound','draw','first','clock','period'):
        check(cond.get(key) not in (None,''), f'計測条件が不足 {key}')
    for key in ('clock','period'):
        check(type(cond[key]) is int and cond[key]>0, '時計の設定が不正')
    rows = record['frames']
    check(rows and record['reason'], '採取結果または終了理由がありません')
    names = set(rows[0]['parts'])
    check('wait' in names and len(names)>1, '処理と待ち時間の記録が必要です')
    for i,r in enumerate(rows,1):
        check(r['index']==i and r['state'], f'更新番号または状態が不正 {i}')
        check(names==set(r['parts']),f'時間区分の不一致 {i}')
        values = [r['total'],r['published'],r['skipped'],*r['parts'].values()]
        check(all(type(x) is int and x>=0 for x in values),f'負の時間または不正な回数 {i}')
        check(0<r['total']==sum(r['parts'].values()),f'時間の合計が不一致 {i}')


def excess(work, scale, limit):
    run = longest = count = 0
    for x in work:
        run = run+1 if x*scale>limit else 0
        longest = max(longest,run)
        count += int(run>0)
    return count,100*count/len(work),longest


def stats(rows,conditions):
    hz,period = conditions['clock'],conditions['period']
    work = [r['total']-r['parts']['wait'] for r in rows]
    seconds = sum(r['total'] for r in rows)/hz
    published = sum(r['published'] for r in rows)
    n = len(rows)
    worst = rows[work.index(max(work))]
    count,ratio,run = excess(work,60,hz)
    native,pct,span = excess(work,1,period)
    metrics = dict(mean=sum(work)/n,p95=sorted(work)[math.ceil(.95*n)-1],maximum=max(work),
        fps=n/seconds,display_fps=published/seconds,published=published,
        skipped=sum(r['skipped'] for r in rows),over60=count,over60_pct=ratio,run60=run,
        over_native=native,over_native_pct=pct,run_native=span)
    parts = {k:sum(r['parts'][k] for r in rows)/n for k in rows[0]['parts']}
    return dict(metrics=metrics,parts=parts,worst=worst)


def delta(a,b):
    return {k:b[k]-a[k] for k in a}


def window(a,b,lo,hi,top):
    left,right = [stats(x['frames'][lo:hi],x['conditions']) for x in (a,b)]
    check(left['parts'].keys()==right['parts'].keys(),'版間の時間区分が異なります')
    diff = delta(left['parts'],right['parts'])
    work = [k for k in diff if k!='wait']
    growing = [k for k in work if diff[k]>0]
    current = right['parts']
    order = sorted(growing or work,key=(diff if growing else current).get,reverse=True)
    return dict(first=lo+1,last=hi,base=left,target=right,delta=delta(left['metrics'],right['metrics']),
        parts_delta=diff,largest=sorted(work,key=current.get,reverse=True)[:top],
        increases=bool(growing),focus=order[:top])


def compare(a,b,frames,interval,top):
    check(a['conditions']==b['conditions'],'入力・開始点・時計・音源・描画などの計測条件が異なります')
    length = min(frames,len(a['frames']),len(b['frames']))
    mismatch = next((i for i in range(length) if a['frames'][i]['state']!=b['frames'][i]['state']),None)
    n = mismatch if mismatch is not None else length
    summary = dict(common=n,first_difference=None if mismatch is None else mismatch+1,
        requested=frames,conditions=a['conditions'],sources=[{k:v for k,v in d.items()
        if k not in ('frames','conditions')} | {'count':len(d['frames'])} for d in (a,b)])
    summary['blocks'] = [window(a,b,i,min(n,i+interval),top) for i in range(0,n,interval)]
    if n:
        summary['all'] = window(a,b,0,n,top)
    return summary


def display(model,result):
    c = result['conditions']
    print(f"{model}  共通 {result['common']}/{result['requested']} 更新  "
          f"60 Hz 予算 {c['clock']/60:.1f}  実周期 {c['period']} クロック")
    for src in result['sources']:
        print(src['version'],src['binary'][:12],src['count'],src['reason'])
    if result['first_difference']:
        print('最初の状態差',result['first_difference'])
    if 'all' not in result:
        return
    print('区間  版  平均  p95  最大  最大位置  更新FPS  公開FPS  見送り  超過率%/最長(60Hz)  超過率%/最長(実周期)')
    for w in (result['blocks'] if len(result['blocks'])>1 else [])+[result['all']]:
        name = '全体' if w is result['all'] else f"{w['first']}-{w['last']}"
        for tag,src in zip(('base','target','delta'),[s['version'] for s in result['sources']]+['差']):
            m = w[tag] if tag=='delta' else w[tag]['metrics']
            at = '-' if tag=='delta' else w[tag]['worst']['index']
            print(f"{name} {src} {m['mean']:.1f} {m['p95']} {m['maximum']} {at} "
                  f"{m['fps']:.2f} {m['display_fps']:.2f} {m['skipped']} "
                  f"{m['over60_pct']:.2f}/{m['run60']} {m['over_native_pct']:.2f}/{m['run_native']}")
    w = result['all']
    print('対象版の負荷上位',*w['largest'])
    print('増加への寄与順' if w['increases'] else '増加なし、負荷順','  基準  対象  差  対象の最大更新時')
    for k in w['focus']:
        print(f"{k} {w['base']['parts'][k]:.1f} {w['target']['parts'][k]:.1f} "
              f"{w['parts_delta'][k]:+.1f} {w['target']['worst']['parts'][k]}")


def collect(args, out, model, version):
    req = dict(version=version,stage=args.stage,invincible=args.invincible,model=model,
               height=args.height,frames=args.frames,keys=str(args.keys.resolve()) if args.keys else None)
    folder = (args.records or out)/version/model
    if not args.records:
        folder.mkdir(parents=True)
        request = folder/'request.json'
        request.write_text(json.dumps(req,ensure_ascii=False,indent=2))
        log = folder/'capture.log'
        with log.open('w') as f:
            code = subprocess.run([sys.executable,'-I',args.adapter.resolve(),request],
                                  cwd=ROOT,stdout=f,stderr=subprocess.STDOUT).returncode
        if code:
            tail = log.read_text(errors='replace').splitlines()[-1:]
            raise ValueError(f'採取失敗 {log} {" ".join(tail)[:240]}')
    record = json.loads((folder/'capture.json').read_text())
    validate(record,req)
    return record


def main():
    p = argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--versions',nargs=2,required=True,metavar=('BASE','TARGET'))
    p.add_argument('--stage',required=True)
    p.add_argument('--invincible',action='store_true')
    p.add_argument('--models',nargs='+',choices=['va','va2'],default=['va','va2'])
    p.add_argument('--height',type=int,default=224)
    p.add_argument('--frames',type=int,default=4000)
    p.add_argument('--interval',type=int,default=1000)
    p.add_argument('--top',type=int,default=5)
    p.add_argument('--keys',type=Path)
    p.add_argument('--records',type=Path,help='採取済みの出力先から再集計')
    default = ROOT/'tools/budget_capture.py'
    if not default.exists():
        default = ROOT/'pc88va/budget_capture.py'
    p.add_argument('--adapter',type=Path,default=default)
    args = p.parse_args()
    if min(args.frames,args.interval,args.height,args.top)<1:
        p.error('数値は正数で指定してください')
    if any(not re.fullmatch('[a-zA-Z0-9_][a-zA-Z0-9_.-]*',s) for s in args.versions):
        p.error('版名には英数字と _ . - を使用してください')
    if len(set(args.versions))!=2 or len(set(args.models))!=len(args.models):
        p.error('版または機種が重複しています')
    if args.records and args.keys:
        p.error('再集計で入力列は変更できません')
    if not args.records and not args.adapter.is_file():
        p.error('作品の採取器を --adapter で指定するか、--records で既存の記録を指定してください')
    parent = ROOT/'build/frame-budget'
    parent.mkdir(parents=True,exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix='run-',dir=parent))
    (out/'command.txt').write_text(shlex.join(['python3','-I',*sys.argv])+'\n')
    print('保存先',out,flush=True)
    results={}
    status=0
    for model in args.models:
        try:
            a,b = (collect(args,out,model,v) for v in args.versions)
            result=compare(a,b,args.frames,args.interval,args.top)
            results[model]=result
            display(model,result)
            if result['common']!=args.frames:
                status=status or 2
        except (KeyError,OSError,ValueError,TypeError,AttributeError) as e:
            print(model,'未測定',e,file=sys.stderr)
            results[model]=dict(error=str(e))
            status=1
        (out/'report.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n')
    return status


if __name__=='__main__':
    sys.exit(main())

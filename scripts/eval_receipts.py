"""領収書のページの対応づけ（receipts.py）の正しさを測る。

領収書の番号が機械で読める綴りでは、番号の札（3けた以上で1ページにしか出てこず、前後の札とも近いもの）を「正解」にできる。
番号を使わせずに対応づけた結果をこの正解と比べると、番号が読めない綴りでどのくらい当たっているかの目安になる。

使い方（リポジトリ直下で）:
  python3 scripts/eval_receipts.py            # 番号を使わない（金額と日付だけ）
  python3 scripts/eval_receipts.py -L         # 番号も使う（本番と同じ。番号のある綴りでは正解と同じ手がかりになるので参考）
  python3 scripts/eval_receipts.py 公明党 "桃野 芳文"   # 名前で絞る
同=正解と同じページ / 隣=1ページちがい / 遠=2ページ以上ちがい / 推定=範囲で示した行（内=正解が範囲の中）
"""
import json,sys,collections
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import receipts
def ents_of(m,d):
    FL={'d':'date_uncertain','y':'day_unknown','x':'date_missing'}
    cats=[c['name'] for c in d['meta']['categories']]
    return [{"no":e[6],"amount":e[3],"text":e[4],"cat":cats[e[2]] if e[2]>=0 else None,"kind":"expense" if e[1]==0 else "income","date":e[0],"flags":[FL[f] for f in e[8] if f in FL]} for e in m['entries']]
def truth_from(det):
    """確かめた番号の札（3けた以上・1ページだけ）を正解にする。前後の札と近いページにあるものだけ"""
    rows=det['rows']; st=det['strict']
    t={i:next(iter(st[r['no']])) for i,r in enumerate(rows) if r['no']>=100 and len(st.get(r['no'],()))==1}
    keys=sorted(t); out={}
    for k,i in enumerate(keys):
        nb=[t[j] for j in keys[max(0,k-3):k+4] if j!=i and abs(j-i)<=6]
        if len(nb)>=2 and sorted(abs(x-t[i]) for x in nb)[len(nb)//2]<=2: out[i]=t[i]
    return out
if __name__=='__main__':
    targets=[a for a in sys.argv[1:] if not a.startswith('-')]
    T=collections.Counter(); TT=collections.Counter()
    for y in ['r5','r6','r7']:
        d=json.load(open(f'site/data/seimu-{y}.json',encoding='utf-8'))
        for m in d['members']:
            if not m['files']['receipts'] or (targets and m['name'] not in targets): continue
            out,st,det=receipts.build_map(f'data/{y}',[r['file'] for r in m['files']['receipts']],ents_of(m,d),use_labels='-L' in sys.argv,detail=True)
            tr=truth_from(det)
            idx={(pg['fi'],pg['page']):pi for pi,pg in enumerate(det['pages'])}
            c=collections.Counter(); e=collections.Counter()
            for i,t in tr.items():
                o=out.get(det['rows'][i]['k'])
                if o and o[3] in (1,2,3):
                    q=idx[(o[0],o[1])]; c['same' if q==t else 'near' if abs(q-t)==1 else 'far']+=1
                elif o:
                    a,b=idx[(o[0],o[1])],idx.get((o[0],o[2]),idx[(o[0],o[1])]); e['in' if a<=t<=b else 'near' if a-1<=t<=b+1 else 'far']+=1
                else: c['none']+=1
            kinds=collections.Counter(v[3] for v in out.values())
            T.update(c); T.update({'est_'+k:v for k,v in e.items()}); TT.update({'rows':st['numbered'],'page':kinds[1]+kinds[2]+kinds[3],'est':kinds[0]})
            if len(tr)>=20 or targets:
                print(f"{y} {m['name']:<10} {st['order']:<8} pin {st['pinned']:>4}/{st['numbered']:<4} lab={int(st['byLabel'])} | 正解{len(tr):>4}: 同{c['same']:>4} 隣{c['near']:>3} 遠{c['far']:>3} 推定(内{e['in']:>3} 隣{e['near']:>2} 外{e['far']:>2}) 無{c['none']:>4} | 全体: ページ {kinds[1]+kinds[2]+kinds[3]:>4} 推定 {kinds[0]:>4} なし {st['numbered']-len(out):>4}")
    print(dict(T)); print(dict(TT))

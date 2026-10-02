"""領収書のページの対応づけを目で確かめるための小道具。

使い方: python3 scripts/check_receipts.py <年度> <名前> <ファイル番号(0始まり)> <ページ> [...ページ]
指定したページに対応づけた明細を一覧にし、そのページを .build/chk/ に画像で書き出す（.build/ocr が必要）。
"""
import json,sys,subprocess,os
y,name,fi=sys.argv[1],sys.argv[2],int(sys.argv[3])
S=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','.build','chk')
os.makedirs(S,exist_ok=True)
d=json.load(open(f'site/data/seimu-{y}.json',encoding='utf-8'))
m=[m for m in d['members'] if m['name']==name][0]
f=m['files']['receipts'][fi]['file']
K={0:'推定',1:'金額',2:'按分',3:'番号'}
for pg in map(int,sys.argv[4:]):
    print(f'--- {y} {name} {f} p.{pg}')
    for e in m['entries']:
        if len(e)>10 and e[10] and e[10][0]==fi and e[10][1]<=pg<=e[10][2]:
            print(f"   No.{e[6]:>5} ¥{e[3]:>7,} {K[e[10][3]]} {'p'+str(e[10][1])+('〜'+str(e[10][2]) if e[10][2]!=e[10][1] else '')}  {e[4][:30]}")
    env=dict(os.environ,OCR_SCALE='1.25')
    subprocess.run(['.build/ocr','--png',S,f'data/{y}/raw/receipts/{f}',str(pg)],env=env,capture_output=True)
    print('   image:',f"{S}/{f.replace('.pdf','')}_p{pg}.png")

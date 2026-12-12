#!/usr/bin/python3
"""Scan the biggest Hyperliquid accounts and bucket their liquidation prices.
Writes hl_liq.json next to this file and pushes it to a secret GitHub gist
(id in gist_id.txt) so the live page can read it through /api/liq.
Usage: hl_liq_scan.py [N accounts]   |   hl_liq_scan.py --from positions.json
"""
import shutil,json,sys,time,os,subprocess,urllib.request,concurrent.futures as cf
HERE=os.path.dirname(os.path.abspath(__file__))
COINS=('ETH','SOL','BTC');STEP={'ETH':25,'SOL':1,'BTC':500}
INFO='https://api.hyperliquid.xyz/info'
def post(body,timeout=20):
    req=urllib.request.Request(INFO,data=json.dumps(body).encode(),headers={'content-type':'application/json'})
    with urllib.request.urlopen(req,timeout=timeout) as r: return json.load(r)
def venue():
    m,c=post({"type":"metaAndAssetCtxs"});out={}
    for i,u in enumerate(m['universe']):
        if u['name'] in COINS: out[u['name']]={'mark':float(c[i]['markPx']),'oi':float(c[i]['openInterest']),'funding':float(c[i]['funding'])*100}
    return out
def leaderboard(n):
    with urllib.request.urlopen('https://stats-data.hyperliquid.xyz/Mainnet/leaderboard',timeout=60) as r: rows=json.load(r)['leaderboardRows']
    rows.sort(key=lambda r:-float(r['accountValue']));return [r['ethAddress'] for r in rows[:n]],len(rows)
def state(a):
    for k in range(4):
        try: return a,post({"type":"clearinghouseState","user":a},15)
        except Exception: time.sleep(2+3*k)
    return a,None
def scan(n):
    addrs,total=leaderboard(n);pos=[];fails=0
    with cf.ThreadPoolExecutor(6) as ex:
        for a,s in ex.map(state,addrs):
            if s is None: fails+=1;continue
            for p in s.get('assetPositions',[]):
                q=p['position']
                if q['coin'] in COINS:
                    pos.append({'coin':q['coin'],'szi':float(q['szi']),'liq':float(q['liquidationPx']) if q.get('liquidationPx') else None,'lev':q['leverage']['value']})
            time.sleep(0.05)
    return pos,fails,total
def aggregate(pos,n,fails,total,V):
    out={'ts':int(time.time()*1000),'accounts':n,'ofAccounts':total,'fails':fails,'coins':{}}
    for c in COINS:
        ps=[p for p in pos if p['coin']==c];v=V.get(c,{});st=STEP[c]
        L=[p for p in ps if p['szi']>0];S=[p for p in ps if p['szi']<0]
        longT=sum(p['szi'] for p in L);shortT=sum(-p['szi'] for p in S)
        lb={};sb={}
        for p in L:
            if p['liq']: k=int(p['liq']//st)*st;lb[k]=lb.get(k,0)+p['szi']
        for p in S:
            if p['liq']: k=int(p['liq']//st)*st;sb[k]=sb.get(k,0)+(-p['szi'])
        out['coins'][c]={'step':st,'mark':v.get('mark'),'venueOi':v.get('oi'),'funding':v.get('funding'),
            'coverage':(longT+shortT)/2/v['oi'] if v.get('oi') else None,
            'longTotal':round(longT,2),'longNoLiq':round(sum(p['szi'] for p in L if not p['liq']),2),'shortTotal':round(shortT,2),
            'positions':len(ps),'longHiLev':round(sum(p['szi'] for p in L if p['lev']>=10)/longT,3) if longT else None,
            'long':sorted([[k,round(x,2)] for k,x in lb.items()],reverse=True),'short':sorted([[k,round(x,2)] for k,x in sb.items()])}
    return out
def publish(path):
    gid_file=os.path.join(HERE,'gist_id.txt');gh=shutil.which('gh') or '/opt/homebrew/bin/gh'
    if os.path.exists(gid_file):
        gid=open(gid_file).read().strip()
        subprocess.run([gh,'gist','edit',gid,'-f','hl_liq.json',path],check=True,capture_output=True,timeout=60)
    else:
        r=subprocess.run([gh,'gist','create','-f','hl_liq.json',path],check=True,capture_output=True,text=True,timeout=60)
        gid=r.stdout.strip().rstrip('/').split('/')[-1];open(gid_file,'w').write(gid);print('gist created',gid)
if __name__=='__main__':
    t0=time.time();V=venue()
    if len(sys.argv)>2 and sys.argv[1]=='--from':
        D=json.load(open(sys.argv[2]));pos=D['pos'];n=D['n'];fails=D['fails'];total=47552
    else:
        n=int(sys.argv[1]) if len(sys.argv)>1 else 4000;pos,fails,total=scan(n)
    out=aggregate(pos,n,fails,total,V)
    if len(sys.argv)>2 and sys.argv[1]=='--from': out['ts']=int(D['ts']*1000)
    path=os.path.join(HERE,'hl_liq.json');json.dump(out,open(path,'w'),separators=(',',':'))
    publish(path)
    print(time.strftime('%Y-%m-%d %H:%M UTC',time.gmtime()),'ok',len(pos),'positions',fails,'fails',round(time.time()-t0),'s',{c:round(out['coins'][c]['coverage'] or 0,2) for c in COINS})

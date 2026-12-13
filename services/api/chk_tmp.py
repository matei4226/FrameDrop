import json, urllib.request
b='http://localhost:8000/api/v1'
d=json.load(urllib.request.urlopen(b+'/clips?include_demo=false&limit=100'))
bad=0; mx=0; npv=0
for i in d['items']:
    for k,ct in (('thumb_url','image/jpeg'),('video_url','video/mp4'),('preview_url','video/mp4')):
        u=i[k]
        if not u: bad+=1; print('missing',i['id'],k); continue
        r=urllib.request.urlopen(urllib.request.Request(u,method='HEAD'))
        if r.status!=200 or r.headers['Content-Type']!=ct: bad+=1; print('BAD',i['id'],k)
        if k=='preview_url': mx=max(mx,int(r.headers['Content-Length'])); npv+=1
print('total',d['total'],'bad',bad,'previews',npv,'max preview bytes',mx)
v=int(urllib.request.urlopen(urllib.request.Request(d['items'][0]['video_url'],method='HEAD')).headers['Content-Length'])
print('video bytes',v)
x=d['items'][0]; x['signal_breakdown']=dict(list(x['signal_breakdown'].items())[:3]); print(json.dumps(x,ensure_ascii=True))
cid=x['id']; before=json.load(urllib.request.urlopen(b+'/clips/'+cid))['download_count']
print('HEAD download', urllib.request.urlopen(urllib.request.Request(b+'/clips/'+cid+'/download',method='HEAD')).status, before, json.load(urllib.request.urlopen(b+'/clips/'+cid))['download_count'])
print('archived',json.load(urllib.request.urlopen(b+'/clips?status=archived'))['total'])

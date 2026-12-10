import base64, os, json, re, subprocess, urllib.request, urllib.error, xml.etree.ElementTree as ET, hashlib, runpy, uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
channels = {
    'G2 VALORANT': ('UCjG6Re8vWGPJ_W0xJ7J72kg', 'Americas', True),
    'Sentinels': ('UCNcWiCgpHVctNxLr3FD04PA', 'Americas', False),
    'FNATIC Valorant': ('UCY2Mt2Aa95FP3-F6_9aQm5w', 'EMEA', True),
    'Team Liquid VALORANT': ('UCE5oMiJ540R4BwnlEKf93SQ', 'EMEA', True),
    'Paper Rex': ('UCwlKnVP2b9m2riIqBFrAUfw', 'Pacific', False),
    'EDWARD Gaming': ('UCk3CnidZdYE_b67RL2Uq1cA', 'China', False),
}

ns = {'a':'http://www.w3.org/2005/Atom','yt':'http://www.youtube.com/xml/schemas/2015','m':'http://search.yahoo.com/mrss/'}

positive = re.compile(r'\broster\b|\bsign(?:s|ing|ed)\b|\bwelcome\b|\bfarewell\b|\bgoodbye\b|\bdeparture\b|\bjoins\b|阵容|加盟|离队|官宣', re.I)

negative = re.compile(r'highlights?|voice comms|watch party|montage|vlog|crosshair|guide|reaction|prank|rumou?r|leak|reportedly|league of legends|\blol\b|fortnite|counter.strike|\bcs2\b|call of duty', re.I)

valorant = re.compile(r'valorant|无畏契约|\bvct\b',re.I)

def eligible(title, description, dedicated):
    return bool(positive.search(title) and not negative.search(title) and (dedicated or valorant.search(title+' '+description)))

def post_json(url, data, headers=None):
    req=urllib.request.Request(url,data=json.dumps(data).encode(),headers={'Content-Type':'application/json', 'User-Agent':'RadiantAutopilot/1.6.2', **(headers or {})},method='POST')
    with urllib.request.urlopen(req,timeout=25) as response:
        return response.read()

def draft(text, image_path):
    key = os.environ['BUFFER_MEDIA_API_KEY']
    if not key:
        raise SystemExit('Missing BUFFER_MEDIA_API_KEY')
    channel = '6b16ca665ead0a865d45ea0c'
    def request(url, data, headers):
        req = urllib.request.Request(url, data=data, headers={
            'Authorization': 'Bearer ' + key,
            'User-Agent': 'RadiantAutopilot/1.7', **headers}, method='POST')
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            raise SystemExit(f'Buffer HTTP {exc.code}: {exc.read(1000).decode(errors="replace").replace(key, "[redacted]")}')
    def gql(query):
        result = request('https://api.buffer.com', json.dumps({'query': query}).encode(), {'Content-Type': 'application/json'})
        if result.get('errors'):
            raise SystemExit(json.dumps(result['errors']).replace(key, '[redacted]'))
        return result['data']
    orgs = gql('query { account { organizations { id } } }')['account']['organizations']
    if len(orgs) != 1:
        raise SystemExit('Expected one Buffer organization; cannot safely select an upload destination')
    org = orgs[0]['id']
    file = image_path
    png = file.read_bytes()
    def b64(value):
        return base64.b64encode(value.encode()).decode()
    asset = request('https://uploads.buffer.com/uploads', png, {
        'Tus-Resumable': '1.0.0',
        'Content-Type': 'application/offset+octet-stream',
        'Upload-Length': str(len(png)),
        'Upload-Metadata': 'filename ' + b64(file.name) + ',organizationId ' + b64(org)})
    if asset.get('status') != 'ready' or not asset.get('id'):
        raise SystemExit('Buffer did not return a ready image asset')
    print('Image uploaded successfully')
    query = '''mutation { createPost(input: {
        text: POST_TEXT
        channelId: CHANNEL_ID
        schedulingType: automatic
        mode: addToQueue
        saveToDraft: true
        assets: [{image: {id: ASSET_ID}}]
    }) { ... on PostActionSuccess { post { id status assets { id mimeType } } }
         ... on MutationError { message } } }'''
    result = gql(query.replace('POST_TEXT', json.dumps(text)).replace('CHANNEL_ID', json.dumps(channel)).replace('ASSET_ID', json.dumps(asset['id'])))['createPost']
    post = result.get('post')
    if not post or str(post.get('status','')).lower() != 'draft':
        raise SystemExit('Draft creation failed: ' + str(result.get('message', 'Unknown error')))
    print('Post ID:', post['id'], 'status:', post['status'])
    if not post.get('assets'):
        raise SystemExit('Post returned without assets; inspect Buffer before retrying')
    print('Graphic attached. Inspect the draft in Buffer.')
    return post['id']

NOW=datetime.now(timezone.utc)
TEST=os.environ.get('RR_TEST','false')=='true'
STATE=Path('autopilot-unified-state.json')
OUT=Path('autopilot-inbox'); OUT.mkdir(exist_ok=True)
TRUSTED={'vlr.gg','sheep esports','valo2asia','pley.gg','talkesport','valorant esports','riot games','valorant'}
route=runpy.run_path('radiant-smart-router.py')['route']
lib=json.loads(Path('radiant-studio-assets.json').read_text())

def age(date): return (NOW-datetime.fromisoformat(date.replace('Z','+00:00'))).total_seconds()/3600

def digest(s): return hashlib.sha256(s.encode()).hexdigest()[:24]

def norm(s): return re.sub(r'[^\w]+',' ',s.casefold()).strip()

def leads():
    rows=[]
    feed=Path('studio-news.json')
    if feed.exists():
        for item in json.loads(feed.read_text())['items']:
            try:
                if item['publisher'].casefold() not in TRUSTED: continue
                u=urlsplit(item['url'])
                if u.scheme!='https' or not u.hostname or u.username or u.password: continue
                if not 0<=age(item['date'])<=24: continue
                if re.search(r'crosshair codes|redeem codes|best settings|how to|\bmobile\b',item['title'],re.I): continue
                rows.append(dict(title=item['title'],source=item['publisher'],url=item['url'],date=item['date'],video=None))
            except (KeyError,ValueError,TypeError): continue
    for name,(cid,region,dedicated) in channels.items():
        try:
            with urllib.request.urlopen('https://www.youtube.com/feeds/videos.xml?channel_id='+cid,timeout=15) as response: root=ET.fromstring(response.read())
            feed_id=root.findtext('yt:channelId','',ns) or root.findtext('a:id','',ns).removeprefix('yt:channel:')
            if feed_id.strip().removeprefix('UC')!=cid.removeprefix('UC'): raise ValueError('Channel mismatch')
            for e in root.findall('a:entry',ns):
                title=e.findtext('a:title','',ns); desc=e.findtext('m:group/m:description','',ns); date=e.findtext('a:published','',ns); vid=e.findtext('yt:videoId','',ns)
                if e.findtext('yt:channelId','',ns).removeprefix('UC')!=cid.removeprefix('UC'): continue
                if not re.fullmatch(r'[\w-]{11}',vid) or not eligible(title,desc,dedicated) or not 0<=age(date)<=24: continue
                rows.append(dict(title=title,source=name,url='https://www.youtube.com/watch?v='+vid,date=date,video=vid))
            print('Feed checked:',name)
        except Exception as e: print('Feed unavailable:',name,type(e).__name__)
    return sorted(rows,key=lambda r:r['date'],reverse=True)

def logo(t):
    u=t['logo_url']; parsed=urlsplit(u)
    if parsed.scheme!='https' or parsed.hostname!='static.lolesports.com' or not parsed.path.startswith('/teams/'): return None
    try:
        with urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'RadiantReportPreview/1.0'}),timeout=20) as r:
            if urlsplit(r.geturl()).hostname!='static.lolesports.com': return None
            b=r.read(5_000_001); mime=r.headers.get_content_type()
        if len(b)>5_000_000 or mime not in ('image/png','image/jpeg','image/webp'): return None
        return 'data:'+mime+';base64,'+base64.b64encode(b).decode()
    except Exception: return None

def classify(item):
    r=route(item['title'],item['source'],lib)
    # Don't turn a general publisher headline into a confirmed roster action.
    if r['story_type'] in ('signing','departure') and (not r['player_candidates'] or len(r['teams'])!=1): r['story_type']='general_news'
    if re.search(r'\breport(?:s|ed|edly)?\b|rumou?r|leak|alleged|\bexpected\b',item['title'],re.I): r['story_type']='general_news'
    if r['story_type']=='match_result':
        # Match template requires full team names and an unambiguous winning score.
        m=re.search(r'(\d+)\s*[-–:]\s*(\d+)',item['title']); h=item['title'].casefold()
        if not m or int(m[1]) not in (1,2,3) or int(m[1])<=int(m[2]) or not all(t['name'].casefold() in h for t in r['teams']): r['story_type']='general_news'
    return r

def make_project(item,r,imgs,art,caption,key):
    kind=r['story_type']; t=r['teams'][0] if r['teams'] else None; region=t['region'] if t else 'GLOBAL'; title=item['title'][:100]
    f=dict(edStatus='Unverified',edSource=item['source'],edURL=item['url'],edCredit='Team logo / Radiant Report artwork',edInclude=True,postTone='Professional',postTags=True,postMvp=False,postDraft=caption)
    if kind in ('signing','departure','roster_reveal') and t:
        k='roster'; snap=dict(k=k,fields=f,key='',extra=dict(art=art,region=region,showRegion=False,team=t['name'],teamName=t['name'],teamImage=imgs[0],showTeam=bool(imgs[0]),player=' / '.join(p['name'] for p in r['player_candidates'])[:100] or 'ROSTER UPDATE',action={'signing':'SIGNED','departure':'DEPARTED','roster_reveal':'ROSTER REVEAL'}[kind],detail=title))
    elif kind=='match_result':
        k='match'; ordered=sorted(range(2),key=lambda i:item['title'].casefold().index(r['teams'][i]['name'].casefold())); score=re.search(r'(\d+)\s*[-–:]\s*(\d+)',item['title']); f.update(matchRegion=region,matchShowLogo=False,matchEvent='SOURCE: '+item['source'],format=score[1],team1='custom',team2='custom',name1=r['teams'][ordered[0]]['name'],name2=r['teams'][ordered[1]]['name'],score1=score[1],score2=score[2],mvpType='Off',mvpName=''); snap=dict(k=k,fields=f,key='',images=[imgs[i] for i in ordered]+[None])
    else:
        k='news'; f.update(category='GAME UPDATE' if kind in ('patch','bundle') else 'GENERAL NEWS',region=region,headline=title,description='Source: '+item['source']+' • Verify before publishing',zoom='1',px='0',py='0',logoRegion='none',showLogo=False); snap=dict(k=k,fields=f,key='',real=True,photo=art,organization=dict(team=t['name'] if t else 'none',teamName=t['name'] if t else '',teamImage=imgs[0] if imgs else None,showTeam=bool(imgs and imgs[0])))
    return dict(id='rr-'+key,title=('TEST ONLY — ' if TEST else '')+title,kind=k,status='Draft',date='',time='',platform='X',notes='Autopilot review required. '+item['url'],url='',created=NOW.isoformat(),snapshot=snap)

def render(page,item,r,imgs):
    # Branded neutral artwork, not a photograph. Make a full-size background so Studio can edit it.
    art=page.evaluate('''async (src)=>{const cv=document.createElement('canvas');cv.width=1080;cv.height=640;const x=cv.getContext('2d');x.fillStyle='#202127';x.fillRect(0,0,1080,640);const im=new Image();im.src=src||logo.src;await im.decode();const s=Math.min(750/im.width,560/im.height);x.drawImage(im,(1080-im.width*s)/2,(640-im.height*s)/2,im.width*s,im.height*s);return cv.toDataURL('image/png')}''',imgs[0] if imgs else None)
    # Match graphic requires two actual logos; otherwise use neutral news.
    if r['story_type']=='match_result' and not all(imgs): r['story_type']='general_news'
    if r['story_type'] in ('signing','departure','roster_reveal') and not (imgs and imgs[0]): r['story_type']='general_news'
    data=page.evaluate('''async ([r,assets,art,test])=>{const imgs=await Promise.all(assets.map(v=>v?image(v):null));const artwork=await image(art);const t=r.teams[0],kind=r.story_type;const set=(id,v)=>$(id).value=v;const region=t?.region||'GLOBAL';let canvas=c;if(kind==='match_result'){let score=r.headline.match(/(\\d+)\\s*[-–:]\\s*(\\d+)/);let ordered=[...r.teams].sort((a,b)=>r.headline.toLowerCase().indexOf(a.name.toLowerCase())-r.headline.toLowerCase().indexOf(b.name.toLowerCase()));for(let i=1;i<=2;i++){set('name'+i,ordered[i-1].name);set('score'+i,score[i]);slots[i].image=imgs[r.teams.indexOf(ordered[i-1])]}set('format',Number(score[1]));set('matchRegion',region);set('matchEvent',test?'TEST ONLY':'SOURCE: '+r.source);set('mvpType','Off');drawMatch();canvas=mc;}else if(['signing','departure','roster_reveal'].includes(kind)&&t){mode='roster';state={art:artwork,action:kind==='signing'?'SIGNED':kind==='departure'?'DEPARTED':'ROSTER REVEAL',player:r.player_candidates.map(p=>p.name).join(' / ')||'ROSTER UPDATE',team:t.name,teamName:t.name,teamImage:imgs[0],showTeam:true,region,showRegion:false,detail:(test?'TEST ONLY — ':'')+r.headline};drawExtra();canvas=ec;}else{photo=artwork;newsOrg={team:t?.name||'none',teamImage:imgs[0],showTeam:!!imgs[0]};set('region',region);set('category',kind==='patch'?'PATCH NEWS':kind==='bundle'?'BUNDLE NEWS':'NEWS UPDATE');set('headline',r.headline);set('description',(test?'TEST ONLY — ':'')+'Source: '+r.source+' • Review before publishing');draw();}return canvas.toDataURL('image/png')}''',[r,imgs,art,TEST])
    return base64.b64decode(data.split(',',1)[1]),art

def persist(records):
    STATE.write_text(json.dumps(records,indent=2)+'\n')
    for cmd in [['git','config','user.name','radiant-radar[bot]'],['git','config','user.email','radiant-radar@users.noreply.github.com'],['git','add',str(STATE)],['git','commit','-m','Update unified draft reservations'],['git','push']]: subprocess.run(cmd,check=True)

def notify(msg):
    try: post_json(os.environ['DISCORD_WEBHOOK_URL'],{'content':msg[:1900],'allowed_mentions':{'parse':[]}})
    except Exception as e: print('Discord notification failed:',type(e).__name__)

def main():
    from playwright.sync_api import sync_playwright
    records=json.loads(STATE.read_text()) if STATE.exists() else {}
    if not isinstance(records,dict): raise ValueError('Invalid history')
    if TEST:
        items=[dict(title='G2 roster announcement — layout test',source='G2 VALORANT',url='https://www.youtube.com/@G2VALORANT',date=NOW.isoformat(),video=None)]
    else: items=leads()
    old=Path('autopilot-roster-state.json'); old_vids=json.loads(old.read_text()) if old.exists() else {}
    sent=0
    limit=max(1,min(10,int(os.environ.get('RR_DAILY_LIMIT') or '6')))
    with sync_playwright() as p:
        browser=p.chromium.launch(args=['--no-sandbox']);page=browser.new_page();page.set_content(Path('radiant-studio-preview.html').read_text());page.evaluate('()=>logo.decode()')
        for item in items:
            key=digest(('test:' if TEST else '')+item['url']+'|'+norm(item['title']))
            if not TEST and (key in records or any(v.get('url')==item['url'] or v.get('title_norm')==norm(item['title']) for v in records.values()) or (item['video'] and 'live:'+item['video'] in old_vids)): continue
            if TEST and key in records: raise SystemExit('Test already attempted; inspect Buffer and artifacts from prior run.')
            if sent>=(1 if TEST else 2): break
            if not TEST and sum(not v.get('test') and v['date'][:10]==NOW.date().isoformat() for v in records.values())>=limit: break
            r=classify(item); imgs=[logo(t) for t in r['teams']]; png,art=render(page,item,r,imgs)
            img=OUT/(key+'.png'); img.write_bytes(png)
            caption=('TEST ONLY — DO NOT PUBLISH\n\n' if TEST else '')+item['title'][:140]+'\n\nSource: '+item['source'][:40]+'\n'+item['url']+'\n#VALORANT'
            project=make_project(item,r,imgs,art,caption,key); (OUT/(key+'.json')).write_text(json.dumps({'format':'radiant-autopilot-projects-v1','projects':[project]},ensure_ascii=False))
            records[key]=dict(date=NOW.isoformat(),status='reserved',url=item['url'],title_norm=norm(item['title']),test=TEST);persist(records)
            postid=draft(caption,img);records[key]['status']='draft_created';records[key]['post_id']=postid;persist(records);sent+=1
            notify('Radiant Report — draft ready for review\n'+item['title']+'\nBuffer: https://publish.buffer.com/\nEditable project: '+os.environ.get('GITHUB_SERVER_URL','https://github.com')+'/'+os.environ.get('GITHUB_REPOSITORY','')+'/actions/runs/'+os.environ.get('GITHUB_RUN_ID','')+'\nNothing publicly posted.')
        browser.close()
    print('Drafts created:',sent)
    if TEST and sent!=1: raise SystemExit('Test did not create a draft')

if __name__=='__main__': main()

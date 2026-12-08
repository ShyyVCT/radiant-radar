import base64
import os, json, re, subprocess, urllib.request, urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

# Last three entries are newly added; their live feeds need verification.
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

def notify(message):
    try:
        post_json(os.environ['DISCORD_WEBHOOK_URL'], {'content':message[:1900],'allowed_mentions':{'parse':[]}})
        print('Discord notification delivered')
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f'Discord notification failed: HTTP {exc.code}') from None
    except Exception as exc:
        raise RuntimeError('Discord notification failed: '+type(exc).__name__) from None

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

def render(item):
    import base64, struct
    from playwright.sync_api import sync_playwright
    age, vid, title, name, region = item
    source = Path('radiant-cloud-renderer.html').read_text(encoding='utf-8')
    # Remove fixed demonstration labels; keep existing Studio canvas layout.
    source = source.replace("text('RADIANT AUTOPILOT',540", "text('ROSTER WATCH',540").replace("text('INTERNAL GRAPHICS TEST',540", "text('VERIFY BEFORE PUBLISHING',540")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.route('**/*', lambda route: route.abort() if route.request.url.startswith(('http:', 'https:')) else route.continue_())
        page.set_content(source)
        data = page.evaluate("""(v) => { for (const [k,x] of Object.entries(v)) document.getElementById(k).value=x; return window.renderTest(); }""", {'region':region.upper(), 'category':'TEST ONLY', 'headline':name, 'description':title[:125]})
        browser.close()
    png = base64.b64decode(data.split(',',1)[1])
    assert png[:8] == b'\x89PNG\r\n\x1a\n' and struct.unpack('>II',png[16:24]) == (1080,1350)
    image_path=Path('roster-graphic-test.png')
    image_path.write_bytes(png)
    return image_path

now=datetime.now(timezone.utc)
test=True
candidates=[]; failures=[]
for name,(cid,region,dedicated) in channels.items():
    try:
        with urllib.request.urlopen('https://www.youtube.com/feeds/videos.xml?channel_id='+cid,timeout=20) as response:
            root=ET.fromstring(response.read())
        # YouTube Atom IDs may use a channel: prefix and omit UC.
        feed_id=root.findtext('yt:channelId','',ns) or root.findtext('a:id','',ns).removeprefix('yt:channel:')
        def normalize_channel(value):
            return value.strip().removeprefix('UC')
        if not feed_id or normalize_channel(feed_id)!=normalize_channel(cid):
            raise ValueError('Feed channel identity missing or mismatched')
        author=root.findtext('a:author/a:name','Unknown',ns)
        entries=root.findall('a:entry',ns)
        print(name,'actual feed author:',author,'videos:',len(entries))
        for entry in entries:
            title=' '.join(entry.findtext('a:title','',ns).split())
            description=entry.findtext('m:group/m:description','',ns)
            vid=entry.findtext('yt:videoId','',ns)
            try: age=(now-datetime.fromisoformat(entry.findtext('a:published','',ns).replace('Z','+00:00'))).total_seconds()/3600
            except (ValueError,TypeError): continue
            entry_cid=entry.findtext('yt:channelId','',ns)
            if not entry_cid or normalize_channel(entry_cid)!=normalize_channel(cid): continue
            if not re.fullmatch(r'[A-Za-z0-9_-]{11}',vid) or not eligible(title,description,dedicated): continue
            if age<0 or (not test and age>2): continue
            candidates.append((age,vid,title,name,region))
    except Exception as exc:
        print(name,'feed failed:',type(exc).__name__, str(exc) if isinstance(exc, ValueError) else getattr(exc,'code','')); failures.append(name)
candidates.sort()
print('Matching candidates:',len(candidates))
if not candidates:
    notify('Roster graphics test: no matching video found. No draft created.')
    raise SystemExit('No candidate available for test')
item=candidates[0]
age,vid,title,name,region=item
image_path=render(item)
text=f'TEST ONLY — DO NOT PUBLISH\n\nROSTER WATCH — {region}\n{name}: {title[:100]}\n\nhttps://www.youtube.com/watch?v={vid}'
draft(text,image_path)
print('Drafts created: 1')
notify(f'Roster graphics test: draft created with image. {name}: {title[:140]}\nNothing publicly posted.')

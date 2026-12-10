"""Manual layout test. No publishing. Optional local-only workspace photos."""
import argparse, base64, json, runpy, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
from html import escape

route=runpy.run_path('radiant-smart-router.py')['route']
lib=json.loads(Path('radiant-studio-assets.json').read_text())
photo_map=json.loads(Path('assets/player-photo-map.json').read_text())['players']
root=Path('assets/player-photos').resolve()
out=Path('live-photo-previews');out.mkdir(exist_ok=True)

def portrait(name):
    matches=[v for k,v in photo_map.items() if name.casefold() in {str(x).casefold() for x in [k,v['display_name'],*v.get('aliases',[])]}]
    if len(matches)!=1:return None
    path=Path(matches[0]['photo_path']).resolve()
    if not path.is_relative_to(root) or not path.is_file():return None
    from PIL import Image
    from io import BytesIO
    with Image.open(path) as im:
        im.load()
        im.thumbnail((1800,1800))
        buf=BytesIO();im.convert('RGBA').save(buf,format='PNG')
    return 'data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode()

for name in ('kiNgg','Sato','Hyunmin','Boaster'):
    assert portrait(name), f'Missing mapped portrait: {name}'
assert portrait('unknown player') is None

cases=[('G2 welcomes kiNgg',1),('G2 announces kiNgg and Sato',2),('G2 announces kiNgg, Sato and Hyunmin',3),('Our 2027 VALORANT Roster',0),('FNATIC parts ways with Boaster',1)]
with sync_playwright() as p:
    browser=p.chromium.launch(args=['--no-sandbox']);page=browser.new_page()
    page.set_content(Path('radiant-studio-photo-live.html').read_text())
    for i,(headline,expected) in enumerate(cases):
        r=route(headline,'FNATIC Valorant' if headline.startswith('FNATIC') else 'G2 VALORANT',lib)
        names=[v['name'] for v in r['player_candidates']];assert len(names)==expected,(headline,names)
        assets=[]
        for t in r['teams']:
            url=t['logo_url'];assert url.startswith('https://static.lolesports.com/teams/')
            with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'RadiantReportPreview/1.0'}),timeout=25) as response:
                data=response.read(5_000_001);mime=response.headers.get_content_type()
            if len(data)>5_000_000 or mime not in ('image/png','image/jpeg','image/webp'):raise ValueError('Unexpected logo response')
            assets.append('data:'+mime+';base64,'+base64.b64encode(data).decode())
        photos=[{'name':n,'data':d} for n in names if (d:=portrait(n))]
        # Avoid depicting a partial lineup as complete.
        if len(photos)!=len(names):photos=[]
        assert len(photos)==expected, (headline, 'missing photos')
        encoded=page.evaluate('([r,a,p])=>window.renderPreview(r,a,p)',[r,assets,photos])
        (out/f'{i+1}-{r["story_type"]}.png').write_bytes(base64.b64decode(encoded.split(',',1)[1]))
        print(headline, 'portrait slots:',len(photos),'team logo fallback:',not photos)
    browser.close()

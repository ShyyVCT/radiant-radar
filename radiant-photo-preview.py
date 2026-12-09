"""Manual layout test. No publishing. Optional local-only workspace photos."""
import argparse, base64, json, runpy, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
from html import escape

ap=argparse.ArgumentParser()
ap.add_argument('--private-workspace', type=Path, help='Local preview only; do not upload workspace or output publicly')
args=ap.parse_args()
route=runpy.run_path('radiant-smart-router.py')['route']
lib=json.loads(Path('radiant-studio-assets.json').read_text())
workspace=json.loads(args.private_workspace.read_text()) if args.private_workspace else None
out=Path('photo-previews');out.mkdir(exist_ok=True)

def fixture(name):
    # A deliberately non-photographic test tile; never a real player likeness.
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="400" height="600"><rect width="400" height="600" fill="#34343e"/><rect x="24" y="24" width="352" height="552" rx="16" fill="none" stroke="#d4af37" stroke-width="5"/><text x="200" y="260" font-size="28" text-anchor="middle" fill="white">PHOTO SLOT</text><text x="200" y="315" font-size="25" text-anchor="middle" fill="#eac45e">{escape(name)}</text></svg>'
    return 'data:image/svg+xml;base64,'+base64.b64encode(svg.encode()).decode()

def portrait(name):
    if not workspace:return fixture(name)
    matches=[p for p in workspace['players'] if p['name'].casefold()==name.casefold()]
    if len(matches)!=1 or not matches[0].get('photos'):return None
    data=matches[0]['photos'][0].get('data','')
    return data if data.startswith(('data:image/png;base64,','data:image/jpeg;base64,','data:image/webp;base64,','data:image/avif;base64,')) else None

cases=[('G2 welcomes kiNgg',1),('G2 announces kiNgg and Sato',2),('G2 announces kiNgg, Sato and Hyunmin',3),('Our 2027 VALORANT Roster',0),('FNATIC parts ways with Boaster',1)]
with sync_playwright() as p:
    browser=p.chromium.launch(args=['--no-sandbox']);page=browser.new_page()
    page.set_content(Path('radiant-studio-photo-preview.html').read_text())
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
        encoded=page.evaluate('([r,a,p])=>window.renderPreview(r,a,p)',[r,assets,photos])
        (out/f'{i+1}-{r["story_type"]}.png').write_bytes(base64.b64decode(encoded.split(',',1)[1]))
        print(headline, 'portrait slots:',len(photos),'team logo fallback:',not photos)
    browser.close()

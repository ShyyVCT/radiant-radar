import base64, json, runpy, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
route=runpy.run_path('radiant-smart-router.py')['route']
lib=json.loads(Path('radiant-studio-assets.json').read_text())
out=Path('studio-previews');out.mkdir(exist_ok=True)
cases=[('G2 welcomes kiNgg','G2 VALORANT'),('FNATIC parts ways with Boaster','FNATIC Valorant'),('Our 2027 VALORANT Roster','G2 VALORANT'),('FNATIC defeats Team Heretics 2-1',''),('VALORANT Patch 12.01','')]
with sync_playwright() as p:
    browser=p.chromium.launch(args=['--no-sandbox'])
    page=browser.new_page()
    page.set_content(Path('radiant-studio-preview.html').read_text())
    for i,(headline,source) in enumerate(cases):
        r=route(headline,source,lib); assets=[]
        for t in r['teams']:
            url=t['logo_url']
            if not url.startswith('https://static.lolesports.com/teams/'):
                raise ValueError('Unexpected logo origin')
            with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'RadiantReportPreview/1.0'}),timeout=25) as response:
                data=response.read(5_000_001)
                mime=response.headers.get_content_type()
            if len(data)>5_000_000 or mime not in ('image/png','image/jpeg','image/webp'):
                raise ValueError('Unexpected logo response')
            assets.append('data:'+mime+';base64,'+base64.b64encode(data).decode())
        encoded=page.evaluate('([r,a])=>window.renderPreview(r,a)',[r,assets])
        (out/f'{i+1}-{r["story_type"]}.png').write_bytes(base64.b64decode(encoded.split(',',1)[1]))
        print(headline, r['story_type'], 'logos:',len(assets))
    browser.close()

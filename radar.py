"""Radiant Radar: dependency-free RSS discovery, no paid APIs."""
import concurrent.futures, datetime as dt, email.utils, hashlib, json, os, re, sys, time, urllib.request, urllib.parse, urllib.error, xml.etree.ElementTree as ET
from pathlib import Path
from difflib import SequenceMatcher
from html import unescape

ROOT = Path(__file__).resolve().parent
STATE = ROOT / 'state.json'
UTC = dt.timezone.utc
QUERIES = {
 'Americas': 'VALORANT (VCT Americas OR Brazil OR LATAM OR North America) when:3d',
 'EMEA': 'VALORANT (VCT EMEA OR Europe OR Turkey) when:3d',
 'Pacific': 'VALORANT (VCT Pacific OR Korea OR Japan OR Philippines OR Thailand) when:3d',
 'China': 'VALORANT (VCT China OR EDward Gaming OR Bilibili OR China) when:3d',
 'Roster': 'VALORANT (roster OR signing OR departure OR disband OR free agent OR benched OR transfer) when:3d',
 'Results': 'VALORANT (VCT OR Challengers OR Game Changers) (wins OR defeat OR results OR qualifies OR eliminated) when:3d',
 'Game': 'VALORANT (patch notes OR skin bundle OR agent OR Night Market OR update OR leaks) when:3d',
 'Tier 2': 'VALORANT (Challengers OR Game Changers OR Ascension OR open qualifiers) when:3d',
 'Specialist outlets': 'VALORANT (site:vlr.gg OR site:sheepesports.com OR site:valo2asia.com OR site:valorantesports.com OR site:playvalorant.com) when:3d',
}
SOURCES = [(name, 'https://news.google.com/rss/search?' + urllib.parse.urlencode({'q':q,'hl':'en-US','gl':'US','ceid':'US:en'})) for name,q in QUERIES.items()]
SOURCES += [('Riot news mirror','https://data.rito.news/val/en-us/news.rss')]
MAX_ALERTS = 12

def clean(s): return ' '.join(unescape(re.sub(r'<[^>]+>', ' ', s or '')).split())
def norm(s): return ' '.join(re.findall(r'\w+', s.casefold()))
def digest(s): return hashlib.sha256(s.encode()).hexdigest()[:24]
def now(): return dt.datetime.now(UTC)
def parse_date(s):
    try:
        d = email.utils.parsedate_to_datetime(s)
        return (d if d.tzinfo else d.replace(tzinfo=UTC)).astimezone(UTC)
    except (TypeError, ValueError, OverflowError): return None

def parse_feed(raw, label):
    root=ET.fromstring(raw); out=[]
    for node in root.findall('./channel/item'):
        title=clean(node.findtext('title')); link=(node.findtext('link') or '').strip()
        publisher=clean(node.findtext('source')) or ('Riot Games (mirror)' if label=='Riot news mirror' else label)
        if title.endswith(' - '+publisher): title=title[:-len(publisher)-3]
        date=parse_date(node.findtext('pubDate'))
        if not title or urllib.parse.urlsplit(link).scheme!='https' or not date: continue
        if label!='Riot news mirror' and not re.search(r'valorant|\bvct\b|game changers|challengers|\b(?:vlr|edg)\b',title,re.I):
            # Trusted specialist query may return headlines omitting game name.
            if not any(x in publisher.lower() for x in ('vlr.gg','sheep esports','valo2asia','valorant')): continue
        if not now()-dt.timedelta(days=3) <= date <= now()+dt.timedelta(hours=2): continue
        if re.search(r'crosshair codes|daily wordle|redeem codes|best settings|how to download|best gaming',title,re.I): continue
        out.append(dict(title=title,url=link,publisher=publisher,feed=label,date=date.isoformat()))
    return out

def fetch(source):
    label,url=source
    try:
        req=urllib.request.Request(url,headers={'User-Agent':'RadiantRadar/1.0 RSS reader'})
        with urllib.request.urlopen(req,timeout=15) as r: data=r.read(3_000_000)
        return label,parse_feed(data,label),True
    except Exception as e:
        print(f'Feed failed: {label}: {type(e).__name__}',flush=True)
        return label,[],False

def category(item):
    t=item['title'].lower()
    if re.search(r'roster|signs|signing|departure|parts ways|free agent|bench|disband|retires|transfer|joins|leaves',t): return 'Roster / organization'
    if re.search(r'patch|bundle|skin|night market|agent|update|leak',t): return 'Game / cosmetics'
    if re.search(r'wins|defeat|results|qualif|eliminat|champion|beats|victory',t): return 'Competition / results'
    return 'General news'

def priority(item):
    return 2 if re.search(r'disband|shuts down|signs|parts ways|patch notes|champion|wins|qualifies|official',item['title'],re.I) else 1

def unique_key(item): return digest(norm(item['title']))
def duplicate(item, records):
    title=norm(item['title']); urlhash=digest(item['url'])
    for record in records:
        if record['key']==unique_key(item) or record['url']==urlhash: return True
        # Very conservative fuzzy check; preserve changed numeric scores.
        old=record['title']
        if len(title)>35 and re.findall(r'\d+',title)==re.findall(r'\d+',old) and SequenceMatcher(None,title,old).ratio()>=.94: return True
    return False

def remember(item): return {'key':unique_key(item),'url':digest(item['url']),'title':norm(item['title']),'date':now().isoformat()}
def save(records):
    temp=STATE.with_suffix('.tmp'); temp.write_text(json.dumps(records,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); temp.replace(STATE)

def webhook(payload):
    url=os.environ.get('DISCORD_WEBHOOK_URL','')
    if not re.fullmatch(r'https://(?:discord\.com|discordapp\.com)/api/webhooks/\d+/[\w-]+',url): raise RuntimeError('Missing or invalid Discord webhook secret')
    payload['allowed_mentions']={'parse':[]}
    req=urllib.request.Request(url,data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','User-Agent':'RadiantRadar/1.0'},method='POST')
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req,timeout=15) as r: return
        except urllib.error.HTTPError as e:
            if e.code==429 and attempt<2:
                try: delay=float(json.loads(e.read()).get('retry_after',2))
                except Exception: delay=2
                time.sleep(min(30,max(1,delay))); continue
            raise RuntimeError(f'Discord HTTP {e.code}') from None
        except Exception: raise RuntimeError('Discord delivery failed; check connection') from None

def send(item):
    region=item['feed'] if item['feed'] in ('Americas','EMEA','Pacific','China') else 'Not assigned'
    webhook({'username':'Radiant Radar','embeds':[{'title':item['title'][:256],'url':item['url'],'color':0xE9C66B,'description':'**Research lead — verify before posting.** Open the article and locate the original announcement or reporting.','fields':[{'name':'Publisher','value':item['publisher'][:200],'inline':True},{'name':'Category','value':category(item),'inline':True},{'name':'Region (search hint)','value':region,'inline':True},{'name':'Priority (keyword estimate)','value':'High' if priority(item)==2 else 'Normal','inline':True}],'timestamp':item['date'],'footer':{'text':'Radiant Radar • Not a confirmed report'}}]})

def main():
    if '--test-webhook' in sys.argv:
        webhook({'content':'✅ Radiant Radar is connected. This is a test; no news has been published.'}); return
    dry='--dry-run' in sys.argv
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool: results=list(pool.map(fetch,SOURCES))
    count=sum(ok for _,_,ok in results)
    print(f'Feeds reachable: {count}/{len(SOURCES)}',flush=True)
    if not count: raise RuntimeError('All feeds failed')
    records=json.loads(STATE.read_text(encoding='utf-8')) if STATE.exists() else []
    records=[r for r in records if dt.datetime.fromisoformat(r['date'])>now()-dt.timedelta(days=7)]
    candidates=sorted((i for _,items,_ in results for i in items),key=lambda i:(priority(i),i['date']),reverse=True)
    sent=0
    for item in candidates:
        if duplicate(item,records): continue
        if sent>=MAX_ALERTS: break
        print(f"{category(item)} | {item['publisher']} | {item['title']}",flush=True)
        if not dry: send(item)
        records.append(remember(item)); sent+=1
        if not dry: save(records); time.sleep(.5)
    print(f'New leads: {sent}; remaining candidates revisited next run.',flush=True)
    if not dry and STATE.exists(): save(records)
    if count<len(SOURCES): print('::warning::Some feeds unavailable; coverage incomplete.')

if __name__=='__main__': main()

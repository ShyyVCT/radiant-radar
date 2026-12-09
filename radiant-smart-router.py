"""Offline headline routing preview. No publishing or network access."""
import json, re, argparse
from pathlib import Path

def match(text, value):
    return bool(re.search(r'(?<!\w)'+re.escape(value)+r'(?!\w)',text,re.I))

def route(headline, source, library):
    teams=library['teams']; players=library['players']
    def aliases(t): return [t['name'],t['tag'],*t.get('aliases',[])]
    # Short tags are ambiguous in normal prose: require exact uppercase spelling.
    def team_hit(text,t):
        return any(match(text,a) if len(a)>3 else bool(re.search(r'(?<!\w)'+re.escape(a)+r'(?!\w)',text)) for a in aliases(t))
    found=[t for t in teams if team_hit(headline,t)]
    origins=[t for t in teams if any(source.casefold()==a.casefold() for a in aliases(t))]
    h=headline.lower()
    if re.search(r'\b(rumou?r|reportedly|rumou?red|leak(?:ed)?|expected|could|may|might|in talks)\b',h): kind='general_news'
    elif re.search(r'\b(roster reveal|roster announcement|(?:our|full|new|\d{4}) (?:\d{4} )?(?:valorant )?roster|reveals? (?:its |their )?(?:\d{4} )?(?:valorant )?roster)\b',h): kind='roster_reveal'
    elif re.search(r'\b(parts? ways|depart(?:s|ure)?|farewell|goodbye|leaves|released|benched)\b',h): kind='departure'
    elif re.search(r'\b(signs?|signed|announces?|welcomes?|joins?|recruits?|acquires?)\b',h): kind='signing'
    elif re.search(r'\b(defeats?|beats?|wins?|sweeps?)\b',h) and re.search(r'\b\d+\s*[-–:]\s*\d+\b',h) and len(found)==2: kind='match_result'
    elif re.search(r'\bpatch\s+\d',h): kind='patch'
    elif re.search(r'\b(skin bundle|bundle|collection)\b',h): kind='bundle'
    else: kind='general_news'
    if kind!='match_result':
        if len(found)==0: found=origins
        elif len(found)>1: found=origins if len(origins)==1 else found
    hits=[]
    for p in players:
        name=p['name']; pat=r'(?<!\w)'+re.escape(name)+r'(?!\w)'
        # Common words and short handles need exact casing; even matches are candidates only.
        if len(name)<3: continue
        if re.search(pat,headline,0 if name.islower() or len(name)<=4 else re.I): hits.append(p)
    # Never infer a complete roster from historical affiliations.
    hits=hits if kind in ('signing','departure','roster_reveal') else []
    template={'signing':'roster','departure':'roster','roster_reveal':'roster','match_result':'result','patch':'patch','bundle':'bundle','general_news':'news'}[kind]
    return {'headline':headline,'source':source,'story_type':kind,'studio_template':template,'teams':[{'name':t['name'],'tag':t['tag'],'region':t['region'],'logo_url':t['url']} for t in found], 'player_candidates':[{'name':p['name'],'historical_team':p['team']} for p in hits], 'approved_portraits':[], 'layout':'two_team' if kind=='match_result' else 'team_logo' if len(found)==1 else 'generic', 'review_required':True,'notes':'Headline-only classification; verify story, identities and asset permissions before publication. No portraits approved in current export.'}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--assets',default='radiant-studio-assets.json'); ap.add_argument('--headline'); ap.add_argument('--source',default=''); args=ap.parse_args()
    lib=json.loads(Path(args.assets).read_text())
    cases=[('G2 announces kiNgg, Sato and Hyunmin','G2 VALORANT'),('G2 welcomes kiNgg','G2 VALORANT'),('FNATIC parts ways with Boaster','FNATIC Valorant'),('Our 2027 VALORANT Roster','G2 VALORANT'),('FNATIC defeats Team Heretics 2-1',''),('VALORANT Patch 12.01',''),('New skin bundle revealed',''),('G2 reportedly signs Sato','')]
    if args.headline: cases=[(args.headline,args.source)]
    for h,s in cases:
        result=route(h,s,lib); print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__': main()

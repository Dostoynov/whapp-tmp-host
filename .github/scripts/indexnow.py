"""Notify IndexNow only after Pages deploys. No visitor URLs or credentials are read."""
import argparse
import json
import re
import subprocess
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

HOST = 'texttothem.com'
ORIGIN = 'https://' + HOST
ENDPOINT = 'https://api.indexnow.org/indexnow'

class Signals(HTMLParser):
    """Compare indexable text, links and search metadata, not Next build IDs."""
    def __init__(self):
        super().__init__()
        self.values = []
        self.hidden = 0
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ('script','style'):
            self.hidden += 1
        if tag in ('h1','h2','title','form'):
            self.values.append(tag)
        if tag == 'a' or tag == 'link' and a.get('rel') in ('canonical','alternate'):
            self.values.append((tag,a.get('rel'),a.get('href'),a.get('hreflang')))
        if tag == 'meta' and a.get('name') in ('description','robots'):
            self.values.append((a['name'],a.get('content')))
    def handle_endtag(self, tag):
        if tag in ('script','style'):
            self.hidden = max(0,self.hidden-1)
    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.values.append(' '.join(data.split()))

def page_signals(html):
    p = Signals()
    p.feed(html)
    return p.values

def snapshot(read):
    urls = [e.text for e in ET.fromstring(read('sitemap.xml')).findall('{*}url/{*}loc')]
    result = {}
    for url in urls:
        if not url or not re.fullmatch(re.escape(ORIGIN) + r'/(?:[a-z0-9-]+/)*',url):
            raise ValueError('Unexpected URL in sitemap')
        result[url] = page_signals(read(url[len(ORIGIN)+1:]+'index.html'))
    return result

def changed(before, now):
    return sorted(url for url in before.keys() | now.keys() if before.get(url) != now.get(url))

def published_get(url):
    with urllib.request.urlopen(url,timeout=20) as r:
        if r.geturl() != url:
            raise ValueError('Unexpected redirect: '+url)
        return r.read()

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--before',required=True)
    p.add_argument('--site',type=Path,default=Path('site'))
    p.add_argument('--send',action='store_true')
    args=p.parse_args()
    if not re.fullmatch('[0-9a-f]{40}',args.before) or not args.before.strip('0'):
        raise ValueError('Need an existing previous Pages revision')
    def old(path):
        return subprocess.check_output(['git','show',args.before+':site/'+path]).decode()
    now=snapshot(lambda path:(args.site/path).read_text())
    urls=changed(snapshot(old),now)
    print('Changed URLs:', urls,flush=True)
    if not urls or not args.send:
        return
    keys=[f for f in args.site.glob('*.txt') if re.fullmatch('[a-f0-9]{32}',f.stem)]
    if len(keys)!=1: raise ValueError('Expected exactly one public IndexNow key')
    key=keys[0]
    key_url=ORIGIN+'/'+key.name
    if key.read_text().strip()!=key.stem or published_get(key_url).decode().strip()!=key.stem:
        raise ValueError('Published key mismatch')
    if published_get(ORIGIN+'/sitemap.xml')!=(args.site/'sitemap.xml').read_bytes():
        raise ValueError('Live sitemap differs from release; retry after Pages cache updates')
    for u in urls:
        if u in now and page_signals(published_get(u).decode())!=now[u]:
            raise ValueError('Page not deployed yet: '+u)
    data=json.dumps(dict(host=HOST,key=key.stem,keyLocation=key_url,urlList=urls)).encode()
    req=urllib.request.Request(ENDPOINT,data=data,headers={'Content-Type':'application/json; charset=utf-8'})
    with urllib.request.urlopen(req,timeout=30) as r:
        if r.status not in (200,202):
            raise ValueError('Unexpected IndexNow status '+str(r.status))
        print('IndexNow received batch:',r.status,'(not proof of indexing)')

if __name__=='__main__':
    main()

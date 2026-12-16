import os,re,json,time,threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
import requests
from bs4 import BeautifulSoup
from flask import Flask,render_template_string,jsonify
app=Flask(__name__)
sources={'Krisha':'krisha.kz','OLX':'olx.kz','Korter':'korter.kz','TikTok':'tiktok.com','Instagram':'instagram.com','Threads':'threads.com','Telegram':'t.me','Facebook':'facebook.com'}
state={'items':[],'status':{},'updated':None}
lock=threading.Lock()
def direct(u,s):
 p=urlparse(u); h=p.hostname or ''; d=sources[s]
 if p.scheme not in ('http','https') or not(h==d or h.endswith('.'+d) or (s=='Threads' and h in ('threads.net','www.threads.net'))):return False
 patterns={'Krisha':r'/a/show/\d+','OLX':r'/d/obyavlenie/','Korter':r'/.*(?:квартир|apartments|flat).*\d','TikTok':r'/@[^/]+/video/\d+','Instagram':r'/(p|reel)/[^/]+','Threads':r'/@[^/]+/post/','Telegram':r'/[^/]+/\d+','Facebook':r'/(posts|reel|videos|marketplace/item)/'}
 return bool(re.search(patterns[s],p.path))
def public_search(s):
 from urllib.parse import parse_qs
 q=f'site:{sources[s]} Астана продам квартира'
 r=requests.get('https://html.duckduckgo.com/html/',params={'q':q},headers={'User-Agent':'AstanaSocialHunter/0.2'},timeout=15)
 r.raise_for_status()
 soup=BeautifulSoup(r.text,'html.parser')
 if soup.select_one('form#challenge-form, .anomaly-modal'):return [],'Поисковик ограничил автоматический доступ'
 items=[]
 for a in soup.select('a.result__a'):
  u=a.get('href','')
  if u.startswith('//'):u='https:'+u
  u=parse_qs(urlparse(u).query).get('uddg',[u])[0]
  if not direct(u,s):continue
  parent=a.find_parent(class_='result')
  snippet=parent.select_one('.result__snippet') if parent else None
  t=a.get_text(' ',strip=True)+' '+(snippet.get_text(' ',strip=True) if snippet else '')
  items.append({'url':u,'text':t,'source':s,'status':'Индексированная публикация; дата, параметры и доступность не подтверждены'})
 return items,('Публичный индекс: '+str(len(items))+' кандидатов') if soup.select('a.result__a') else 'Нет читаемой выдачи; доступ или результаты не подтверждены'
def direct_search(s):
 from urllib.parse import urljoin
 urls={'Krisha':'https://krisha.kz/prodazha/kvartiry/astana/?das[live.rooms]=2,3&das[price][to]=40000000&das[live.square][to]=100','OLX':'https://www.olx.kz/nedvizhimost/kvartiry/prodazha-kvartir/astana/','Korter':'https://korter.kz/продажа-квартир-астана'}
 if s not in urls:return [],'Прямой поиск требует доступного API или публичного индекса'
 r=requests.get(urls[s],timeout=(8,15),headers={'User-Agent':'AstanaSocialHunter/0.3'})
 r.raise_for_status()
 soup=BeautifulSoup(r.text,'html.parser')
 items={}
 for a in soup.select('a[href]'):
  u=urljoin(r.url,a['href']).split('?')[0]
  if not direct(u,s):continue
  t=a.get_text(' ',strip=True)
  if not t:continue
  items[u]={'url':u,'text':t,'source':s,'status':'Кандидат с сайта; цена, адрес, площадь и наличие требуют проверки'}
 return list(items.values())[:40],f'Прямой источник: {len(items)} ссылок; соответствие не проверено'
def scan_source(s):
 key=os.getenv('BRAVE_API_KEY')
 if not key:
  errors=[]
  if s in ('Krisha','OLX','Korter'):
   try:
    a,b=direct_search(s)
    if a:return a,b
    errors.append(b)
   except Exception as e:errors.append('Сайт: '+type(e).__name__)
  try:
   a,b=public_search(s)
   return a,'; '.join(errors+[b])
  except Exception as e:return [],'; '.join(errors+['Индекс: '+type(e).__name__])
 try:
  r=requests.get('https://api.search.brave.com/res/v1/web/search',headers={'X-Subscription-Token':key,'Accept':'application/json'},params={'q':f'site:{sources[s]} Астана продам квартира 2 3 комнатная тенге','count':20,'freshness':'pw'},timeout=15);r.raise_for_status()
  items=[]
  for x in r.json().get('web',{}).get('results',[]):
   u=x.get('url','')
   if not direct(u,s):continue
   t=BeautifulSoup(x.get('title','')+' '+x.get('description',''),'html.parser').get_text(' ')
   items.append({'url':u,'text':t,'source':s,'status':'Кандидат из поискового индекса; параметры и доступность не подтверждены'})
  return items,f'Кандидатов: {len(items)}'
 except Exception as e:return [],'Ошибка источника: '+type(e).__name__
def scan():
 if not lock.acquire(False):return
 try:
  with ThreadPoolExecutor(max_workers=4) as pool: results=list(pool.map(scan_source,sources))
  state.update(items=list({x['url']:x for a,b in results for x in a}.values()),status={s:r[1] for s,r in zip(sources,results)},updated=time.strftime('%Y-%m-%d %H:%M UTC',time.gmtime()))
 finally:lock.release()
def loop():
 while True:
  scan();time.sleep(900)
@app.get('/healthz')
def health():return 'ok'
@app.get('/api/status')
def status():return jsonify(state)
@app.get('/')
def home():
 return render_template_string('''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="60"><title>Astana Social Hunter</title><style>body{background:#101827;color:#e8eef8;font:16px system-ui;margin:0;padding:20px;max-width:800px;margin:auto}article{background:#1c293b;border-radius:15px;padding:16px;margin:12px 0}a{color:#7dd3fc}small{color:#aabbd0}h1{font-size:24px}p{line-height:1.5}</style><h1>ASTANA SOCIAL HUNTER PRO</h1><article>2–3 комнаты · до 100 м² · до 40 млн ₸<p>Центр обоих берегов · вторичное жильё</p><small>Последний цикл: {{s.updated or 'ещё не завершён'}}</small></article><h2>Источники</h2>{% for k,v in s.status.items() %}<article>{{k}} — {{v}}</article>{% endfor %}<h2>Кандидаты на проверку</h2><p>Это не подтверждённые квартиры. Требуется проверка адреса, цены, площади и продавца.</p>{% for x in s['items'] %}<article><a href="{{x.url}}" rel="noopener noreferrer">{{x.source}} — открыть публикацию</a><p>{{x.text}}</p><small>{{x.status}}</small></article>{% else %}<p>Нет полученных кандидатов.</p>{% endfor %}</html>''',s=state)
if __name__=='__main__':
 threading.Thread(target=loop,daemon=True).start()
 app.run(host='0.0.0.0',port=int(os.getenv('PORT','10000')))

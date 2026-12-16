"""Public asking prices of direct property sales, never bids or Avito data."""
from crawl import s,time,root,save
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'publish'))
from evidence import comparable_sales

def is_land_sale(x):
    category=x.get('category')
    if isinstance(category,dict):category=category.get('slug')
    return x.get('auctionForm')=='direct_sale' and category=='land'

def main():
    cards={}
    total=None
    for page in range(1,51):
        response=s.get('https://torgiopen.ru/api/lots',params=dict(category='land',form='direct_sale',pageSize=100,page=page),timeout=(10,28))
        response.raise_for_status()
        d=response.json()
        m=d['meta']
        if page!=m['page'] or (total is not None and total!=m['total']):raise ValueError('catalogue changed')
        total=m['total']
        for x in d['items']:
            if not is_land_sale(x):raise ValueError('wrong form')
            keys='id transactionType cadastralNumber lat lng cadastralAreaSqm areaSqm currentPrice auctionForm status encumbrances'
            card={k:x.get(k) for k in keys.split()}
            card['desc']=(x.get('description') or x.get('title') or '')[:400]
            cards[card['id']]=card
        if page>=m['totalPages']:break
        time.sleep(1.3)
    if not total or len(cards)!=total:raise ValueError('incomplete catalogue')
    values=list(cards.values())
    save(root/'direct.feed',values)
    print(total,len(comparable_sales(values)),flush=True)

if __name__=='__main__':main()

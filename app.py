import sqlite3, re, json, hashlib, os, hmac, base64
from pathlib import Path
from datetime import date, datetime, timedelta
import requests
import streamlit as st
import streamlit.components.v1 as components
from PIL import Image, ImageOps

st.set_page_config(page_title='Smart Fridge V5',page_icon='🧊',layout='wide')
ROOT=Path(__file__).resolve().parent
DB=ROOT/'smart_fridge.db'
PHOTOS=ROOT/'food_photos'
PHOTOS.mkdir(exist_ok=True)
CATEGORIES={
 'Vegetables':['Tomato','Potato','Onion','Carrot','Cucumber','Spinach','Cabbage','Cauliflower','Capsicum','Brinjal'],
 'Fruits':['Apple','Banana','Orange','Grapes','Mango','Strawberry','Watermelon','Papaya','Guava'],
 'Biscuits & Snacks':['Biscuits','Cookies','Crackers','Chips','Rusk','Namkeen'],
 'Dairy & Eggs':['Milk','Curd','Yogurt','Cheese','Butter','Paneer','Egg'],
 'Bakery':['Bread','Bun','Cake','Muffin'],
 'Grains & Staples':['Rice','Wheat Flour','Pasta','Oats','Dal'],
 'Meat & Seafood':['Chicken','Fish','Mutton'],
 'Beverages':['Juice','Water','Soft Drink'],
 'Other':[]}
RECIPES={'Tomato curry':['Tomato','Onion'],'Potato fry':['Potato'],'Vegetable soup':['Carrot','Tomato'],'Fruit salad':['Apple','Banana'],'Omelette':['Egg']}

def connect():return sqlite3.connect(DB,timeout=10)
def setup():
 with connect() as db:
  db.execute('CREATE TABLE IF NOT EXISTS inventory (id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT,quantity INTEGER,expiry TEXT,added TEXT,image_path TEXT,category TEXT)')
  cols={r[1] for r in db.execute('PRAGMA table_info(inventory)')}
  if 'name' not in cols and 'food_name' in cols:db.execute('ALTER TABLE inventory RENAME COLUMN food_name TO name')
  if 'expiry' not in cols and 'expiry_date' in cols:db.execute('ALTER TABLE inventory RENAME COLUMN expiry_date TO expiry')
  cols={r[1] for r in db.execute('PRAGMA table_info(inventory)')}
  for col in ['added','image_path','category','user_id']:
   if col not in cols:db.execute(f'ALTER TABLE inventory ADD COLUMN {col} TEXT')
  db.execute("UPDATE inventory SET added=date('now') WHERE added IS NULL")
  db.execute("UPDATE inventory SET category='Other' WHERE category IS NULL OR category='' ")
  db.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL)")
def rows():
 with connect() as db:return db.execute('SELECT id,name,quantity,expiry,added,image_path,category FROM inventory WHERE user_id=? ORDER BY category,expiry,id',(st.session_state['user_id'],)).fetchall()
def store_photo(upload):
 raw=upload.getvalue()
 if len(raw)>12000000:raise ValueError('Photo exceeds 12 MB')
 img=ImageOps.exif_transpose(Image.open(upload)).convert('RGB');img.thumbnail((1000,1000))
 photo=hashlib.sha256(raw).hexdigest()[:24]+'.jpg';img.save(PHOTOS/photo)
 return photo

def add(name,qty,expiry,category,upload=None):
 photo=store_photo(upload) if upload else None
 with connect() as db:db.execute('INSERT INTO inventory(name,quantity,expiry,added,image_path,category,user_id) VALUES (?,?,?,?,?,?,?)',(name.strip(),int(qty),expiry.isoformat(),date.today().isoformat(),photo,category,st.session_state['user_id']))
def remove(id):
 with connect() as db:db.execute('DELETE FROM inventory WHERE id=? AND user_id=?',(id,st.session_state['user_id']))
def days(row):return (date.fromisoformat(row[3])-date.today()).days
def status(row):return '🔴 Past entered date' if days(row)<0 else '🟡 Due soon' if days(row)<=3 else '🟢 Within date'

@st.cache_data(ttl=86400,show_spinner=False)
def find_photo(food):
 try:
  resp=requests.get('https://commons.wikimedia.org/w/api.php',params={'action':'query','generator':'search','gsrsearch':f'{food} food photograph','gsrnamespace':6,'gsrlimit':12,'prop':'imageinfo','iiprop':'url|mime|extmetadata','iiurlwidth':320,'format':'json','formatversion':2},headers={'User-Agent':'SmartFridgeStudentPrototype/1.0 (educational demo)'},timeout=8)
  resp.raise_for_status()
  for p in resp.json().get('query',{}).get('pages',[]):
   info=(p.get('imageinfo') or [{}])[0]
   if info.get('mime') not in ('image/jpeg','image/png','image/webp'):continue
   license=info.get('extmetadata',{}).get('LicenseShortName',{}).get('value','')
   if not any(x in license.lower() for x in ('cc','public domain','pd-')):continue
   url=info.get('thumburl') or info.get('url')
   if url and url.startswith('https://'):return (url,info.get('descriptionurl',''),license)
 except (requests.RequestException,ValueError,KeyError):pass
 return None

def show(row,online):
 a,b=st.columns([1,5]);local=PHOTOS/row[5] if row[5] else None
 with a:
  if local and local.exists():st.image(str(local),width=115)
  elif online:
   found=find_photo(row[1])
   if found:
    st.image(found[0],width=115)
    st.caption(f'[Photo source ({found[2]})]({found[1]})')
   else:st.caption('No verified image found')
  else:st.caption('No photo')
 with b:st.write(f'**{row[1]}** · {row[6]} · Qty {row[2]} · Date {row[3]}');st.caption(status(row))
def groups(data,online,delete=False):
 if not data:st.info('No items in this category.')
 for cat in CATEGORIES:
  subset=[r for r in data if r[6]==cat]
  if not subset:continue
  st.subheader(f'{cat} ({len(subset)})')
  for row in subset:
   if delete:
    a,b=st.columns([5,1])
    with a:show(row,online)
    with b:
     with st.popover('📷 Photo'):
      replacement=st.file_uploader('Upload a photo of this item',type=['jpg','jpeg','png'],key=f'pic_{row[0]}')
      if st.button('Save photo',key=f'savepic_{row[0]}') and replacement:
       try:
        photo=store_photo(replacement)
        with connect() as db:db.execute('UPDATE inventory SET image_path=? WHERE id=? AND user_id=?',(photo,row[0],st.session_state['user_id']))
        st.rerun()
       except Exception as ex:st.error(str(ex))
     if st.button('Delete',key=f'del_{row[0]}'):remove(row[0]);st.rerun()
   else:show(row,online)

@st.cache_resource(show_spinner='Loading OCR model...')
def ocr():
 import easyocr
 return easyocr.Reader(['en'],gpu=False)
def dates_from(text):
 found=[]
 for m in re.finditer(r'(?<!\d)(?:\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}[./-]\d{1,2}[./-]\d{1,2})(?!\d)',text):
  for fmt in ['%d/%m/%Y','%d-%m-%Y','%Y/%m/%d','%Y-%m-%d']:
   try:
    d=datetime.strptime(m.group().replace('.','/'),fmt).date()
    if 2020<=d.year<=2100 and d not in found:found.append(d)
    break
   except ValueError:pass
 return found

def voice(text):
 safe=json.dumps(text)
 components.html(f'''<button id="s" style="background:#087c8c;color:white;padding:12px;border:0;border-radius:8px">🔊 Play voice alerts</button><script>document.getElementById('s').onclick=()=>{{if(!('speechSynthesis' in window))return alert('Speech unavailable');speechSynthesis.cancel();let x=new SpeechSynthesisUtterance({safe});x.lang='en-US';speechSynthesis.speak(x);}};</script>''',height=60)

def hash_password(password,salt):
 return hashlib.pbkdf2_hmac('sha256',password.encode('utf-8'),base64.b64decode(salt),260000).hex()

def login_page():
 st.markdown('<div class="hero"><h1>🧊 Welcome to Smart Fridge</h1><p>Keep food fresh, organized and easy to find.</p></div>',unsafe_allow_html=True)
 sign_in,sign_up=st.tabs(['🔑 Log in','✨ Sign up'])
 with sign_in:
  with st.form('login'):
   username=st.text_input('Username').strip().lower()
   password=st.text_input('Password',type='password')
   if st.form_submit_button('Log in',type='primary'):
    with connect() as db:record=db.execute('SELECT id,salt,password_hash FROM users WHERE username=?',(username,)).fetchone()
    if record and hmac.compare_digest(hash_password(password,record[1]),record[2]):
     st.session_state['user_id']=record[0];st.session_state['username']=username;st.rerun()
    else:st.error('Incorrect username or password.')
 with sign_up:
  with st.form('signup'):
   username=st.text_input('Choose username').strip().lower()
   password=st.text_input('Create password (at least 8 characters)',type='password')
   confirm=st.text_input('Confirm password',type='password')
   if st.form_submit_button('Create account',type='primary'):
    if not re.fullmatch(r'[a-z0-9_]{3,30}',username):st.error('Use 3–30 lowercase letters, numbers or underscores.')
    elif len(password)<8:st.error('Use a password of at least 8 characters.')
    elif password!=confirm:st.error('Passwords do not match.')
    else:
     salt=base64.b64encode(os.urandom(16)).decode('ascii')
     try:
      with connect() as db:
       cursor=db.execute('INSERT INTO users(username,salt,password_hash) VALUES (?,?,?)',(username,salt,hash_password(password,salt)))
       user_id=cursor.lastrowid
      st.session_state['user_id']=user_id;st.session_state['username']=username;st.rerun()
     except sqlite3.IntegrityError:st.error('That username is already taken.')

st.markdown("""<style>
.stApp{background:linear-gradient(145deg,#fff7f4 0%,#f2fbf6 45%,#f3f2ff 100%);color:#263449}
[data-testid="stSidebar"]{background:#eaf5f4}
.hero{background:linear-gradient(110deg,#e2f4ed,#fbe8f0,#ece8ff);padding:26px 30px;border-radius:22px;margin-bottom:18px;box-shadow:0 8px 25px #657b891c}
.hero h1{color:#30436a;margin:0;font-size:2rem}.hero p{color:#52617b}
div.stButton>button[kind="primary"],div.stFormSubmitButton>button[kind="primary"]{background:#5c8f92;color:white;border:0;border-radius:12px}
[data-testid="stMetric"]{background:#ffffffbb;padding:18px;border-radius:16px;border:1px solid #dce8e8}
[data-testid="stVerticalBlockBorderWrapper"]{border-radius:16px}
</style>""",unsafe_allow_html=True)
setup()
if 'user_id' not in st.session_state:
 login_page()
 st.stop()
st.sidebar.success('Signed in: '+st.session_state.get('username','user'))
if st.sidebar.button('Log out'):
 st.session_state.pop('user_id',None);st.session_state.pop('username',None);st.rerun()
data=rows()
st.markdown('<div class="hero"><h1>🧊 Smart Fridge AI V6</h1><p>Your colorful, organized kitchen companion</p></div>',unsafe_allow_html=True)
st.caption('Personal account • food categories • internet photos or your own uploads • expiry chart • scanner • alerts')
st.info('Internet images may not match the exact product. Upload your own photo if needed. Expiry reminders are not food-safety guarantees.')
page=st.sidebar.radio('Menu',['Dashboard & expiry chart','Add food by category','Inventory by category','Scan expiry label','Expiry & voice','Recipes','Shopping list','Fridge assistant'])
online=st.sidebar.toggle('Find food photos on internet',value=True)

if page=='Dashboard & expiry chart':
 a,b,c=st.columns(3);a.metric('Food items',len(data));b.metric('Due within 3 days',sum(0<=days(r)<=3 for r in data));c.metric('Past date',sum(days(r)<0 for r in data))
 if data:
  import pandas as pd
  st.bar_chart(pd.DataFrame([{'Food':f'{r[1]} #{r[0]}','Days until date':days(r)} for r in data]).set_index('Food'),horizontal=True)
  groups(data,online)
 else:st.info('Add food to display your chart.')
elif page=='Add food by category':
 st.header('➕ Add food continuously')
 st.info('Select a category, type ANY food name, then choose an internet photo or upload your own. All other features remain unchanged.')
 with st.form('add',clear_on_submit=True):
  cat=st.selectbox('Choose category',list(CATEGORIES))
  options=CATEGORIES[cat]
  st.caption('Suggestions: ' + (', '.join(options) if options else 'Any food item'))
  name=st.text_input('Food item name (type ANY item)',placeholder='Example: Green peas, Oreo biscuits, Kiwi, or homemade pickle')
  qty=st.number_input('Quantity',min_value=1,max_value=999,value=1)
  expiry=st.date_input('Expiry / use-by date',value=date.today()+timedelta(days=5))
  image_choice=st.radio('Food picture', ['Find a matching photo on the internet', 'Upload my own photo'],horizontal=True)
  photo=st.file_uploader('Choose a photo from your computer (JPG or PNG)',type=['jpg','jpeg','png']) if image_choice=='Upload my own photo' else None
  if image_choice=='Find a matching photo on the internet':
   st.caption('The inventory will search Wikimedia Commons for a suggested photo using the exact name you entered. If no suitable image is found, you can upload one later in Inventory → 📷 Photo.')
  if st.form_submit_button('Add item'):
   if not name.strip():st.error('Enter a food name')
   else:
    try:add(name,qty,expiry,cat,photo);st.success(f'{name} saved. Enter the next item!')
    except Exception as ex:st.error(f'Saving failed: {ex}')
 st.subheader('Saved food by category');groups(rows(),online)
elif page=='Inventory by category':
 cat=st.selectbox('Filter category',['All']+list(CATEGORIES))
 groups(data if cat=='All' else [r for r in data if r[6]==cat],online,True)
elif page=='Scan expiry label':
 st.header('📷 Scan printed expiry date')
 st.write('Photograph the printed label close up. OCR reads possible dates; you must confirm which is the expiry date.')
 source=st.radio('Input',['Upload photo','Camera'],horizontal=True)
 uploaded=st.file_uploader('Choose photo',type=['jpg','jpeg','png']) if source=='Upload photo' else st.camera_input('Photograph label')
 if uploaded:
  st.image(uploaded,width=350)
  digest=hashlib.sha256(uploaded.getvalue()).hexdigest()
  if st.session_state.get('scan_digest')!=digest:
   st.session_state['scan_digest']=digest;st.session_state.pop('scan_text',None)
  if st.button('Read printed dates'):
   try:
    import numpy as np
    image=ImageOps.exif_transpose(Image.open(uploaded)).convert('RGB');image.thumbnail((1800,1800))
    with st.spinner('Reading label...'):
     text=' '.join(ocr().readtext(np.array(image),detail=0,paragraph=False))
     st.session_state['scan_text']=text
   except Exception as ex:st.error(f'OCR failed: {ex}. Check installation and first model download.')
  if 'scan_text' in st.session_state:
   st.write('Detected text:',st.session_state['scan_text'] or '(none)')
   candidates=dates_from(st.session_state['scan_text'])
   if candidates:chosen=st.selectbox('Possible printed dates',candidates)
   else:st.warning('No full date found. Enter it manually.');chosen=date.today()
   with st.form('scan_confirm',clear_on_submit=True):
    cat=st.selectbox('Category',list(CATEGORIES))
    name=st.text_input('Food name')
    qty=st.number_input('Quantity',min_value=1,max_value=999,value=1)
    expiry=st.date_input('Confirmed expiry date',value=chosen)
    checked=st.checkbox('I verified this is expiry/use-by, not manufacturing date')
    if st.form_submit_button('Save and scan next'):
     if not name.strip() or not checked:st.error('Enter name and confirm date')
     else:
      add(name,qty,expiry,cat,uploaded)
      st.session_state.pop('scan_text',None)
      st.success('Saved. Scan the next item!');st.rerun()
elif page=='Expiry & voice':
 alerts=[]
 for r in data:
  if days(r)<=3:
   message=f'{r[1]}: {days(r)} days until entered date' if days(r)>=0 else f'{r[1]}: entered date has passed'
   st.warning(message);alerts.append(message)
 if alerts:voice('. '.join(alerts))
 else:st.success('No expiry warnings')
elif page=='Recipes':
 names={r[1].lower() for r in data if days(r)>=0}
 for title,needed in RECIPES.items():
  missing=[x for x in needed if x.lower() not in names]
  st.write(('✅ ' if not missing else '🛒 ')+title+(' · Missing: '+', '.join(missing) if missing else ' · Ingredients available'))
elif page=='Shopping list':
 low=[r for r in data if r[2]<3]
 for r in low:st.warning(f'Buy {r[1]}: only {r[2]} left')
 if not low:st.success('No low-stock items')
elif page=='Fridge assistant':
 st.header('🤖 Fridge assistant')
 q=st.text_input('Ask about inventory, expiry, shopping, recipes or categories')
 if st.button('Ask'):
  q=q.lower()
  if not q.strip():st.warning('Enter a question')
  elif any(x in q for x in ['expir','due','old']):
   answer=[f'{r[1]} ({days(r)} days)' for r in data if days(r)<=3]
   st.write(', '.join(answer) if answer else 'No foods due soon')
  elif any(x in q for x in ['buy','shop','low']):
   answer=[r[1] for r in data if r[2]<3];st.write(', '.join(answer) if answer else 'No low-stock items')
  elif any(x in q for x in ['cook','recipe','meal']):
   names={r[1].lower() for r in data if days(r)>=0}
   answer=[title for title,needed in RECIPES.items() if all(x.lower() in names for x in needed)]
   st.write(', '.join(answer) if answer else 'No complete recipe matches')
  elif 'categor' in q:
   st.write(', '.join(f'{cat}: {sum(r[6]==cat for r in data)}' for cat in CATEGORIES))
  elif any(x in q for x in ['have','inventory','food','item']):
   st.write(', '.join(f'{r[1]} × {r[2]}' for r in data) if data else 'Inventory empty')
  else:st.info('Try: What food do I have? What is expiring? What can I cook? What should I buy? Show categories.')

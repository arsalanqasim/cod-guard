import base64
import io
import json
from pathlib import Path
import sys
from PIL import Image
here=Path(__file__).resolve().parent
repo=here.parents[1]
sys.path.insert(0,str(repo/'backend/app'))
from verification import CONFIRM_REPLIES,DENY_REPLIES
def data_uri(data,mime):
    return 'data:'+mime+';base64,'+base64.b64encode(data).decode('ascii')
def safe_json(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
shots={}
for f in sorted((here/'shots').glob('*.png')):
    im=Image.open(f).convert('RGB')
    buf=io.BytesIO()
    im.save(buf,format='WEBP',lossless=f.stem!='store',quality=88,method=4)
    shots[f.stem]={'src':data_uri(buf.getvalue(),'image/webp'),'r':round(im.width/im.height,5)}
assets=repo/'frontend/portal/dist/assets'
page=(here/'tour.html').read_text(encoding='utf8')
app=(here/'app.js').read_text(encoding='utf8')
builtin=next(assets.glob('index-*.js')).read_text(encoding='utf8')
css=next(assets.glob('index-*.css')).read_text(encoding='utf8')
for f in assets.glob('*.woff*'):
    css=css.replace('/assets/'+f.name,data_uri(f.read_bytes(),'font/'+f.suffix[1:]))
adapter=(here/'sandbox.js').read_text(encoding='utf8').replace('REPLY_CONFIRM',safe_json(sorted(CONFIRM_REPLIES))).replace('REPLY_DENY',safe_json(sorted(DENY_REPLIES)))
sandbox='<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; script-src &#39;unsafe-inline&#39;; style-src &#39;unsafe-inline&#39;; img-src data: blob:; font-src data:; form-action &#39;none&#39;"><title>COD Guard demo workspace</title><style>'+css+'</style><div id="root"></div><script>'+adapter+'</script><script type="module">'+builtin.replace('</script',r'<\/script')+'</script>'
page=page.replace('id="notesBtn">','id="appBtn">Open demo app</button><button class="tool" id="notesBtn">')
page=page.replace('<dialog class="notes"', '<dialog class="app-dialog" id="appDialog"><header><div><strong>Merchant portal</strong> · Synthetic workspace</div><button class="tool" data-close="appDialog">Return to tour</button></header><p>Explore the queue, search orders, or record a sample reply. Changes reset on close. Provider actions are simulated.</p><iframe title="Interactive COD Guard merchant portal" sandbox="allow-scripts allow-forms"></iframe></dialog><dialog class="notes"')
page=page.replace('</style></head>','.app-dialog{width:96vw;max-width:1600px;height:94svh;max-height:96svh;margin:auto;padding:0;border:1px solid #777;border-radius:10px;color:var(--ink);background:white}.app-dialog::backdrop{background:#141023c9}.app-dialog header{display:flex;justify-content:space-between;align-items:center;padding:9px 14px}.app-dialog p{font-size:.83rem;background:#efedf8;padding:5px 14px}.app-dialog[open]{display:flex;flex-direction:column}.app-dialog iframe{width:100%;flex:1;border:0}.zoom img{width:min(92vw,1400px)}@media(max-width:480px){.top .tool{font-size:.71rem;padding:5px}.brand{font-size:1.15rem}.mark{width:22px;height:26px}.top,.tools{gap:3px}}</style></head>')
app+="\nid('appBtn').onclick=()=>{id('appDialog').querySelector('iframe').srcdoc=offlinePortal;id('appDialog').showModal()};id('appDialog').addEventListener('close',()=>{id('appDialog').querySelector('iframe').removeAttribute('srcdoc')});"
page=page.replace('__APP__',app).replace('__IMAGES__',safe_json(shots)+';const points='+safe_json(json.loads((here/'points.json').read_text()))+';const offlinePortal='+safe_json(sandbox))
for tok,pattern in [('__BARLOW__','barlow-*-700-*.woff2'),('__SOURCE__','source-sans-3-*-400-*.woff2')]:
    page=page.replace(tok,data_uri(next(assets.glob(pattern)).read_bytes(),'font/woff2'))
for lib in ['barlow-semi-condensed','source-sans-3']:
    license=(repo/'frontend/portal/node_modules/@fontsource'/lib/'LICENSE').read_text(encoding='utf8')
    page=page.replace('</html>','<!-- Embedded font license\n'+license.replace('--','—')+'\n--></html>')
out=repo/'presentation/cod-guard-walkthrough.html'
out.write_text(page,encoding='utf8')
print(f'{out.name}: {len(shots)} real screen captures, {out.stat().st_size:,} bytes')


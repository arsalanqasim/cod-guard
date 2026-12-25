import base64
import io
import json
from pathlib import Path
import sys
import subprocess
from PIL import Image
here=Path(__file__).resolve().parent
repo=here.parents[1]
sys.path.insert(0,str(repo/'backend/app'))
from fixtures import examples
from verification import CONFIRM_REPLIES,DENY_REPLIES
def data_uri(data,mime):
    return 'data:'+mime+';base64,'+base64.b64encode(data).decode('ascii')
def safe_json(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
shots={}
# Keep a subset of captures. The original tour is independently backed up.
used={'shopify','authorize','synced','woo','erp','import','current','deliverylog','packing','risk','meta','voice','tracking'}
for f in sorted((here/'shots').glob('*.png')):
    if f.stem not in used:
        continue
    im=Image.open(f).convert('RGB')
    buf=io.BytesIO()
    im.save(buf,format='WEBP',lossless=f.stem!='store',quality=88,method=4)
    shots[f.stem]={'src':data_uri(buf.getvalue(),'image/webp'),'r':round(im.width/im.height,5)}
assets=repo/'.venv/walkthrough-ui/assets'
portal=repo/'frontend/portal'
sources=[here/'portal.mjs',portal/'package.json',portal/'vite.config.ts',*(portal/'src').rglob('*')]
bundle=next(assets.glob('index-*.js'),None)
if not bundle or any(p.stat().st_mtime>bundle.stat().st_mtime for p in sources):
    subprocess.run(['node',str(here/'portal.mjs')],cwd=portal,check=True)
page=(here/'tour.html').read_text(encoding='utf8')
page=page.replace('__CSS__',(here/'tour.css').read_text(encoding='utf8'))
app='\n'.join((here/f).read_text(encoding='utf8') for f in ['dives.js','scenes.js','app.js'])
builtin=next(assets.glob('index-*.js')).read_text(encoding='utf8')
css=next(assets.glob('index-*.css')).read_text(encoding='utf8')
for f in assets.glob('*.woff*'):
    css=css.replace('/assets/'+f.name,data_uri(f.read_bytes(),'font/'+f.suffix[1:]))
adapter=(here/'sandbox.js').read_text(encoding='utf8').replace('REPLY_CONFIRM',safe_json(sorted(CONFIRM_REPLIES))).replace('REPLY_DENY',safe_json(sorted(DENY_REPLIES)))
adapter=adapter.replace('OFFLINE_FIXTURES',safe_json(examples()))
sandbox='<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; script-src &#39;unsafe-inline&#39;; style-src &#39;unsafe-inline&#39;; img-src data: blob:; font-src data:; form-action &#39;none&#39;"><title>COD Guard demo workspace</title><style>'+css+'</style><div id="root"></div><script>'+adapter+'</script><script type="module">'+builtin.replace('</script',r'<\/script')+'</script>'
page=page.replace('__APP__',app).replace('__IMAGES__',safe_json(shots)+';const offlinePortal='+safe_json(sandbox))
for tok,pattern in [('__BARLOW__','barlow-*-700-*.woff2'),('__SOURCE__','source-sans-3-*-400-*.woff2')]:
    page=page.replace(tok,data_uri(next(assets.glob(pattern)).read_bytes(),'font/woff2'))
for lib in ['barlow-semi-condensed','source-sans-3']:
    license=(repo/'frontend/portal/node_modules/@fontsource'/lib/'LICENSE').read_text(encoding='utf8')
    page=page.replace('</html>','<!-- Embedded font license\n'+license.replace('--','—')+'\n--></html>')
out=repo/'presentation/cod-guard-walkthrough.html'
out.write_text(page,encoding='utf8')
print(f'{out.name}: {len(shots)} real screen captures, {out.stat().st_size:,} bytes')

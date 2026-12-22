const pwPath=process.env.PLAYWRIGHT_PATH||'playwright-core';
const {chromium}=require(pwPath);
const {pathToFileURL}=require('url'),path=require('path'),assert=require('assert/strict');
(async()=>{const b=await chromium.launch({channel:'chrome'});try{
const c=await b.newContext({offline:true,viewport:{width:1280,height:720}}),p=await c.newPage();p.setDefaultTimeout(5000);
const errors=[],net=[];p.on('pageerror',e=>errors.push(e.message));p.on('request',r=>{if(/^https?:/.test(r.url()))net.push(r.url())});
const presentationURL=pathToFileURL(path.resolve(process.argv[2]||'presentation/cod-guard-walkthrough.html')).href;
await p.goto(presentationURL);
await p.getByRole('heading',{name:'Will this parcel get paid for?'}).waitFor();
assert.equal(p.url(),presentationURL);
const act=(a,v)=>p.locator('main [data-act="'+a+'"]'+(v==null?'':'[data-value="'+v+'"]')).first().click();
const chapter=n=>p.getByRole('navigation').getByRole('button',{name:n,exact:true}).click();
const next=()=>p.locator('#next').click();
const title=()=>p.locator('main h1').innerText();
const overflow=[];
async function layout(){const r=await p.evaluate(()=>({w:document.documentElement.scrollWidth,h:document.documentElement.scrollHeight,x:innerWidth,y:innerHeight,ready:[...document.querySelectorAll('main img')].every(i=>i.complete&&i.naturalWidth>0)}));assert(r.ready);if(r.w>r.x||r.h>r.y+2)overflow.push([await title(),r]);}
await p.evaluate(()=>document.fonts.ready);await layout();
await chapter('Store setup');await layout();await act('zoom');await p.getByRole('button',{name:'Close screen'}).click();await next();await act('go','1,2');await act('go','1,3');await next();for(const v of ['woo','erp','daraz','import'])await act('source',v);
await chapter('Dispatch desk');await act('vote','Verify');assert.match(await title(),/flagged/);await layout();await next();for(const v of ['packing','conflicts','team','voice','finance','buyer','muse','recovery','import']){await act('feature',v);await layout()}
await chapter('WhatsApp');await act('go','3,1');await act('consent','1');await act('consent','2');await act('go','3,2');for(const v of ['review','declined','confirmed']){await act('reply',v);await layout();await act('step','2')}
await chapter('Confirmation call');await act('go','4,1');await act('go','4,2');await act('key','2');assert.equal(await title(),'Hold / cancel');await chapter('Couriers');await next();assert.match(await title(),/clearance/);await act('clear');await act('link');for(const v of ['delivered','returned','refused']){await act('outcome',v);await layout();await act('step','2')}
await chapter('Confirmation call');await act('step','2');await act('key','1');assert.equal(await title(),'Ship');
await chapter('Impact');assert.equal(await p.locator('#cash').innerText(),'PKR 750');await layout();await p.locator('#prevent').press('Home');assert.match(await p.locator('#cashLabel').innerText(),/loss/i);await next();assert.match(await title(),/Evidence/);await layout();await next();assert.match(await title(),/pilot/i);await layout();await p.getByRole('button',{name:'Presenter notes'}).click();await p.keyboard.press('Escape');
await p.locator('#appBtn').click();const f=p.frameLocator('iframe');await f.getByRole('heading',{name:'Dispatch queue'}).waitFor();await f.getByLabel('Search orders').fill('Everyday');await f.getByRole('button',{name:'#1042'}).waitFor();await f.getByText('Risk signals').click();await f.getByText(/Rules 40 \/ 100 points/).waitFor();await f.getByText('Profit-aware action comparison').click();await f.getByText(/Clarify address/).waitFor();await f.getByLabel('Record buyer reply').fill('Yes, send it.');await f.getByRole('button',{name:'Save buyer reply'}).click();await f.getByText('Customer confirmed the order',{exact:true}).waitFor();await f.getByRole('button',{name:'Ready to pack'}).click();await f.getByRole('button',{name:'#1042'}).waitFor();await f.getByRole('button',{name:'Buyer requests'}).click();await f.getByText('Public store lookup').waitFor();await p.keyboard.press('Escape');await f.getByRole('button',{name:'Finance'}).click();await f.getByText('Order economics').waitFor();await f.getByRole('button',{name:'Loss audit'}).click();await f.locator('a[download="loss-audit.csv"]').waitFor();await f.getByRole('button',{name:'Costs & usage'}).click();await f.getByRole('heading',{name:/Operational health/i}).waitFor();await p.keyboard.press('Escape');await f.getByRole('button',{name:'Connections'}).click();await f.getByRole('button',{name:'Couriers',exact:true}).click();await f.getByText('Forwarded courier events',{exact:true}).waitFor();await p.getByRole('button',{name:'Return to tour'}).click();
for(const ch of ['Briefing','Store setup','Dispatch desk','WhatsApp','Confirmation call','Couriers','Impact']){await chapter(ch);for(let i=0;i<await p.locator('.step').count();i++){await act('step',String(i));await layout()}}
await p.setViewportSize({width:375,height:812});for(const ch of ['Briefing','Store setup','Dispatch desk','WhatsApp','Couriers','Impact']){await chapter(ch);assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),ch)}
assert.deepEqual(errors,[]);assert.deepEqual(net,[]);console.log('Passed offline flows and real React sandbox. Layout:',JSON.stringify(overflow));await chapter('Briefing');
}finally{await b.close()}})().catch(e=>{console.error(e.message);process.exitCode=1})

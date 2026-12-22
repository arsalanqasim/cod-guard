const study='https://www.ordernation.com/blogs/research/state-of-online-shopping-pakistan-2026';
const shop='https://www.ordernation.com/';
const chapters=[
 {name:'Briefing',title:'The dispatch decision',steps:['The problem']},
 {name:'Store setup',title:'Connect a storefront',tone:'peach',steps:['Public store','Prepare','Authorize','First sync','Other sources']},
 {name:'Dispatch desk',title:'Work the order queue',tone:'blue',steps:['Queue','Risk check','Team tools']},
 {name:'WhatsApp',title:'Ask the buyer',tone:'mint',steps:['Sender setup','Order opt-in','Try a reply','Decision']},
 {name:'Confirmation call',title:'Confirm by phone',tone:'peach',steps:['Twilio setup','Trigger call','Try the keypad','Decision']},
 {name:'Couriers',title:'Follow the parcel',tone:'blue',steps:['Carrier setup','Link shipment','Doorstep result','Evidence']},
 {name:'Impact',title:'Economics & evidence',tone:'mint',steps:['Calculator','Evidence & status','Seller pilot']}
];
const initial=()=>({chapter:0,step:0,source:'woo',feature:'packing',vote:'',wa:'',consentStage:0,key:'',decision:'VERIFY_FIRST',result:'',linked:false,carrier:'tcs',volume:1000,prevent:10,fee:350,software:3000,lost:2});
let state=initial(), currentPhoto='', notesCopy='';
const id=s=>document.getElementById(s);
const money=n=>'PKR '+n.toLocaleString('en-US');
const num=n=>n.toLocaleString('en-US');
const link=(url,text)=>'<a href="'+url+'" target="_blank" rel="noopener noreferrer">'+text+'</a>';
function button(text,action,value='',selected=null,cls='pick'){
 return '<button class="'+cls+'" data-act="'+action+'" data-value="'+value+'"'+(selected===null?'':' aria-pressed="'+selected+'"')+'>'+text+'</button>';
}
const gotoBtn=(text,c,s=0,cls='light')=>button(text,'go',c+','+s,null,cls);
function choices(items,action,active){return '<div class="actions">'+items.map(([k,v])=>button(v,action,k,k===active)).join('')+'</div>'}
const targets={queue:['go','1,1','Open Connections'],shopify:['go','1,2','Prepare Shopify connection'],authorize:['go','1,3','Preview authorized store'],meta:['go','3,1','Save sample WhatsApp sender'],consent:['consent','1','Record buyer opt-in'],optin:['consent','2','Save sample opt-in'],twilio:['go','4,1','Save sample call settings'],couriers:['go','5,1','Continue to the shipment'],tracking:['link','','Link sample shipment']};
function frame(key,heading,caption,tone='blue',pin){
 currentPhoto=key;
 const im=images[key];
 const locations={store:'ordernation.com',shopify:'Connections / Storefronts',authorize:'Shopify / Authorization',synced:'Storefronts / Connected accounts',woo:'Connections / WooCommerce',erp:'Connections / ERP and webhooks',meta:'Buyer verification / WhatsApp Business',twilio:'Buyer verification / Twilio',couriers:'Connections / Couriers',tracking:'Order detail / Courier tracking',consent:'Order detail / Contact buyer',optin:'Contact buyer / Opt-in',contact:'Order detail / Contact buyer',risk:'Order detail / Risk signals',team:'Workspace / Invite staff',voice:'Order detail / Voice review',packing:'Workspace / Packing queue',import:'Workspace / Import orders',conflicts:'Dispatch queue / Store conflicts'};
 const location=locations[key]||(['returned','refused','delivered'].includes(key)?'Order detail / Shipment evidence':['key1','key2'].includes(key)?'Order detail / Buyer evidence':'Merchant portal / Dispatch queue');
 const target=key==='contact'?(state.chapter===4?null:['go','3,2','Send sample confirmation']):targets[key];
 const pt=points[key];
 const hotspot=pt&&target&&!(key==='tracking'&&state.linked)?'<button class="pin" style="left:'+pt.x+'%;top:'+pt.y+'%" data-act="'+target[0]+'" data-value="'+target[1]+'" title="'+target[2]+'" aria-label="'+target[2]+'">+</button>':'';
 return '<figure class="frame"><div class="fighead"><strong>'+location+'</strong>'+button('Enlarge screen','zoom','',null,'tool')+'</div><div class="canvas" data-tone="'+tone+'"><div class="capture" style="--ratio:'+im.r+'"><img alt="'+heading+'" src="'+im.src+'">'+hotspot+'</div></div><figcaption class="caption"><span>'+caption+'</span><span class="origin">'+(key==='store'?'PUBLIC STOREFRONT':'PORTAL CAPTURE')+'</span></figcaption></figure>';
}
function intro(){
 notesCopy='Start with one question. If a buyer never collects a parcel, who pays for the journey back? Explain how COD Guard lets the team verify an order while it is still on the packing bench. The figures below are from one retailer and describe different stages of the order lifecycle.';
 return '<div class="main-grid intro-grid"><section class="intro"><p class="kicker">Cash on delivery in Pakistan</p><h1 tabindex="-1">Will this parcel <em>get paid for?</em></h1><p class="desc">A refused delivery can cost the seller two courier trips. COD Guard helps a team decide what to ship, ask buyers to confirm, and see what happens at the door.</p><div class="actions">'+gotoBtn('Tour the store setup',1,0,'solid')+button('Explore the app','app','',null,'light')+'</div></section>'+frame('queue','Inside the merchant portal','Indus Supply · synthetic orders in the actual dispatch queue.','blue',{x:77,y:3.5,to:'1,1',label:'Explore Connections'})+'</div><div class="numbers"><div><strong>37.3%</strong><span>COD orders cancelled</span></div><div><strong>2.8%</strong><span>Prepaid orders cancelled</span></div><div><strong>19.4%</strong><span>Shipped order value returned</span></div></div><p class="source">One retailer in Pakistan · ≈170,000 placed orders and ≈127,000 shipment outcomes across two reporting windows. '+link(study,'OrderNation research, June 2026')+'</p>';
}
const sourceOptions={
 woo:['WooCommerce','Enter the HTTPS shop URL and approve access on the store’s own WooCommerce authorization page. Webhooks and catch-up polling bring eligible orders into the queue.','woo'],
 erp:['Custom site / ERP','Create an order intake key in ERP and webhooks. The store posts orders to /v1/orders with an idempotency key. A signed webhook can send decisions back.','erp'],
 import:['CSV / social','Export orders from your store or private sheet. Import the CSV in the portal and review row errors. The separate social intake flow also accepts seller-reviewed DM details.','import'],
 daraz:['Daraz','A read-only research client has been tested with synthetic responses. Live order sync and buyer-phone access still need validation with a Pakistan seller. Use a reviewed CSV for the demo.','import']
};
const features={
 packing:['Packing','A packer sees approved, conflict-free orders with products and quantities. Buyer contact and verification stay with operations.','packing'],
 conflicts:['Store conflicts','If the storefront cancels an order after a dispatch decision, operations opens Store conflicts and reconciles the source before packing.','conflicts'],
 voice:['Urdu voice','Upload a buyer’s voice note for offline transcription on the Celery voice worker. Merchant transcripts always stay in staff review before updating any decision.','voice'],
 finance:['Finance & loss audit','Store owners manage cost profiles, run 90-day historical loss audits, reconcile courier statements, inspect operational usage, compare trial groups, and model monthly or per-order economics.','queue'],
 buyer:['Buyer desk & badges','At /buyer, customers check opted-in Shopify or website URLs for transaction-backed report cards, view dynamic trust badges, or use 48-hour private order links with complaint categories and seller responses.','contact'],
 muse:['Muse AI agent (MCP)','Connect Muse from your phone over HTTPS MCP using a scoped agent:mcp key. Safe Urdu WhatsApp Q&A sends inside Meta’s 24h window; discounts, refunds, dispatch, and state changes require a 5-minute approval token.','meta'],
 recovery:['Recovery & couriers','Failed courier attempts record structured failure categories separate from buyer refusals, track approval and manual courier handoff, and surface Wilson 95% courier benchmarks.','tracking'],
 team:['Staff roles','The owner invites operations staff or packers by email. Operations reviews buyer evidence. Packers work from their approved queue.','team'],
 import:['CSV import','Import a file containing order ID, customer name, product and phone. Review any row-level errors before retrying.','import']
};
const replyOptions={confirmed:['Yes, send it.','Ship','The buyer confirmed the entire basket.'],review:['Send it without the cap.','Human review','A requested item change keeps this order in verification.'],declined:['Please cancel my order.','Hold / cancel','The buyer declined the entire order.']};
function screen(title,desc,shot,caption,extra='',aside='',pin=null){
 return {title,desc,extra,aside,visual:frame(shot,title,caption,chapters[state.chapter].tone,pin)};
}
function storeStep(s){
 switch(s){
 case 0:return screen('A real Shopify store','OrderNation sells mobile accessories in Pakistan and publishes its own COD research. Its storefront is the public example. The connection steps use Indus Supply, our synthetic merchant.','store','OrderNation · public storefront captured for this presentation.','<p class="source">'+link(shop,'Visit the store')+' · '+link(shop+'policies/terms-of-service','Shopify hosting disclosure')+'</p>');
 case 1:return screen('Prepare the connection','In the owner’s Connections panel, open Storefronts and expand Shopify. Enter the permanent shop domain and the exact COD payment method shown at checkout.','shopify','Connections / Storefronts / Shopify','', 'Demo domain: indus-supply-demo.myshopify.com. Enable buyer contact fields only when the shop has approved access.');
 case 2:return screen('Authorize the store','Prepare Shopify connection produces an authorization link. The owner follows it to Shopify and approves the requested access. The pairing code links the embedded Shopify Admin view.','authorize','Portal response after preparing the sample connection.','', 'The demo uses a fixture for this response. Production authorization is completed by the store owner in Shopify.');
 case 3:return screen('Check the first sync','The connection now reports its order sync status. Eligible COD orders arrive in the dispatch queue. Optional fulfillment holds are configured per store.','synced','Synthetic connected account in the portal.','<div class="actions">'+gotoBtn('Inspect a synced order',2,0,'solid')+'</div>');
 default:{const a=sourceOptions[state.source];return screen(a[0],a[1],a[2],state.source==='daraz'?'Available demo route · reviewed CSV import.':'Actual merchant setup screen.',choices(Object.entries(sourceOptions).map(([k,v])=>[k,v[0]]),'source',state.source));}
 }
}
function dispatchStep(s){
 if(s===0)return screen('Would you ship #1042?','A Lahore buyer ordered a tote and cap for PKR 6,450. Ask for a show of hands, then open the risk signals behind the queue decision.','queue','Active queue / selected Shopify order #1042.',choices([['Ship','Ship it'],['Verify','Verify first']],'vote',state.vote),'The queue combines storefronts and imports. Operations can search by order ID or product.',{x:77,y:3.5,to:'1,1',label:'Open storefront connections'});
 if(s===1)return screen('Why this order was flagged','Three merchant orders on one phone in 24h (+20), short address (+15), and missing landmark (+5) score 40 / 100 points. Standard storefront payloads lack synthetic-only fields, so ML probability stays unavailable.','risk','Expanded Risk signals panel (merchant-history example).','<div class="result">'+(state.vote?'Audience vote · '+state.vote+' · ':'')+'Rules 40 / 100 · ML: Unavailable (missing inputs) · Verify first</div>','Pipeline: Intake → Coverage → Rules (+ ML) → Verify → Review → Dispatch.');
 const a=features[state.feature];return screen(a[0],a[1],a[2],'Actual portal feature · synthetic merchant workspace.',choices(Object.entries(features).map(([k,v])=>[k,v[0]]),'feature',state.feature));
}
function phone(mode){
 currentPhoto='';
 const isCall=mode==='call';
 const inside=isCall?'<p class="bubble urdu" lang="ur" dir="rtl">انڈس سپلائی کی طرف سے کال ہے۔ آرڈر کی تصدیق کے لیے ایک دبائیں، منسوخ کرنے کے لیے دو دبائیں۔</p><small>Press 1 to confirm or 2 to decline.</small><div class="keys">'+button('1','key','1')+button('2','key','2')+'</div>':'<p class="bubble">Please confirm or cancel cash-on-delivery order #1042. To stop WhatsApp order messages, reply STOP.</p><div class="picks">'+Object.entries(replyOptions).map(([k,v])=>button(v[0],'reply',k)).join('')+'</div>';
 return '<figure class="frame"><div class="fighead"><strong>Buyer’s view</strong><span>Simulated '+(isCall?'call':'conversation')+'</span></div><div class="canvas" data-tone="'+(isCall?'peach':'mint')+'"><div class="phone"><small>Indus Supply · Order #1042</small><h3>'+(isCall?'Urdu confirmation call':'WhatsApp confirmation')+'</h3>'+inside+'</div></div><figcaption class="caption">'+(isCall?'Select a keypad response to see the recorded evidence.':'Choose a sample response to reveal the dispatch decision.')+'</figcaption></figure>';
}
function buyerStep(s,call){
 if(s===0)return call?screen('Connect the call provider','In Buyer verification, open Urdu calls through Twilio. Save the account SID, auth token, verified calling number and HTTPS URL for the recorded Urdu prompt.','twilio','Connections / Buyer verification / Urdu calls through Twilio.','', 'The recording names the merchant and explains the two keypad choices. The provider account must support calls to the intended buyers.'):screen('Connect WhatsApp Business','Open Connections, choose Buyer verification, then WhatsApp Business. Save the business account ID, phone number ID, approved utility template ID and credentials.','meta','Actual sender setup form · illustrative IDs and masked demo values.','', 'Subscribe the callback URL returned by COD Guard in Meta. Confirm the template is approved and test delivery before enabling live contact.');
 if(s===1){
 const n=state.consentStage;
 if(call)return screen('Trigger an Urdu call','Record a separate call opt-in with its evidence reference. Trigger confirmation call queues the request. The worker rechecks consent and the current order before dialing.','contact','Contact buyer / Trigger confirmation call.','<div class="actions">'+gotoBtn('Trigger sample call',4,2,'solid')+'</div>','This example uses a synthetic buyer who opted in to calls.');
 const copy=['Open Record buyer opt-in on the order. The seller needs evidence that this buyer agreed to WhatsApp order contact.','Enter the reference for the buyer’s recorded permission, then save the opt-in. The sample reference comes from a fictional checkout.','The opted-in buyer is eligible for the approved WhatsApp confirmation. Queue the sample message to explore the buyer’s response.'];
 return screen(['Record buyer consent','Save the evidence reference','Send the confirmation'][n],copy[n],['consent','optin','contact'][n],'Order #1042 / Contact buyer.','<div class="actions">'+(n===2?gotoBtn('Send sample message',3,2,'solid'):button(n?'Save sample opt-in':'Record buyer opt-in','consent',n+1,null,'solid'))+'</div>');
 }
 if(s===2)return {title:call?'Try the keypad':'Choose a buyer reply',desc:call?'Replay the flagged order with a call. The buyer hears the merchant’s Urdu prompt. Press a key to see the response staff can act on.':'Play the buyer. Try a whole-order confirmation, a request to change one item, or a cancellation. Each choice starts from the same flagged order.',visual:phone(call?'call':'wa')};
 const selected=call?state.key:state.wa;
 if(!selected)return {title:'Awaiting a buyer response',desc:'A clear response is needed to resolve this flagged order. Choose an example to see the resulting decision.',visual:phone(call?'call':'wa')};
 const answer=call?(selected==='1'?'confirmed':'declined'):selected;
 const v=replyOptions[answer];
 return screen(v[1],v[2],call?'key'+selected:answer,call?'Buyer evidence from the example call.':'Dispatch queue after the sample reply.','<div class="actions">'+gotoBtn(call?'Try the other key':'Try another reply',state.chapter,2)+'</div>','The team can trace the decision back to the buyer’s evidence.');
}
function courierStep(s){
 if(s===0)return screen(state.carrier==='tcs'?'Connect TCS tracking':'Connect a courier feed',state.carrier==='tcs'?'Under Connections → Couriers, expand TCS and save the merchant tracking token. Link each consignment to its order. The direct adapter recognizes delivered events.':'Create a courier event key for an authorized forwarder. PostEx, Leopards and other couriers can forward normalized delivered, returned or refused events for linked shipments. Courier CSV is another intake route.','couriers','Connections / Couriers · tracking and forwarded events.',choices([['tcs','TCS'],['feed','PostEx / other']],'carrier',state.carrier),'The merchant portal tracks shipments. The seller arranges courier pickup in their normal fulfillment workflow.');
 if(state.decision!=='SHIP')return screen('This order needs clearance','The current example has no approved shipment. Use a confirmed version of order #1042 to demonstrate linking a tracking number and recording the result.','queue','Synthetic queue · courier setup can be explored independently.','<div class="actions">'+button('Use a confirmed order','clear','',null,'solid')+'</div>');
 if(s===1)return screen('Link the consignment','Open Courier tracking in the approved order. Select the carrier, enter the tracking number and order date, then choose Link shipment.','tracking','Order #1042 / Courier tracking.','<div class="actions">'+button('Link sample shipment','link','',null,'solid')+'</div>','Example consignment DEMO-TCS-1042. The courier’s own system supplies the tracking number.');
 if(!state.linked)return screen('Link the sample shipment','A courier result needs a consignment reference. Link the example tracking number first.','tracking','Courier tracking / sample order.','<div class="actions">'+button('Link sample shipment','link','',null,'solid')+'</div>');
 if(s===2||!state.result)return screen('What happened at the door?','Choose a terminal courier event. The sample delivery can arrive through TCS. A return or refusal here represents a forwarded event or a courier CSV record.','tracking','Choose a synthetic courier result for the linked order.',choices([['delivered','Delivered'],['returned','Returned'],['refused','Refused']],'outcome',state.result));
 const r=state.result;return screen(r==='delivered'?'Cash collected':r==='refused'?'Buyer refused the parcel':'Parcel returned',r==='delivered'?'The courier reports delivery. For this synthetic order, the buyer pays PKR 6,450 at the door.':r==='refused'?'The seller collects PKR 0 in this example. Staff must independently corroborate a refusal before it becomes eligible for training.':'The parcel returns to the seller. An undelivered parcel can have several causes. Recording the terminal status keeps it distinct from an explicit refusal.',r,'Linked shipment / recorded courier outcome.','<div class="actions">'+gotoBtn('Try another outcome',5,2)+'</div>','Eligible records link the decision with courier evidence for evaluation and seller-specific model training.');
}
function evidencePanel(){
 currentPhoto='';
 const rows=[
  ['Merchant portal, RLS & cost profiles','Implemented'],['Shopify & WooCommerce OAuth / holds','Provider setup'],
  ['WhatsApp Cloud & Twilio keypad calls','Provider setup'],['Urdu Whisper voice transcription','Staff review'],
  ['Address parser, cohorts & profit advice','Heuristic prior'],['Loss audit & statement reconciliation','Implemented'],
  ['Recovery taxonomy & courier benchmarks','Implemented'],['Buyer desk, report cards & SVG badge','Implemented'],
  ['Seller-specific model training','Shadow mode'],['Muse MCP agent & WhatsApp Q&A','Implemented'],
  ['Live courier booking & Raast links','Planned'],['Public trust scores & real savings','Planned']
 ];
 return {
  title:'Evidence & platform status',
  desc:'Three pillars — Protect, Intelligence, and Trust — separate working engineering evidence from synthetic benchmarks and future commercial validation.',
  extra:'<div class="result"><strong>Why go beyond confirmation tools?</strong><br>Local offers advertise basic WhatsApp confirmation from PKR 949/month. COD-Guard focuses on verifiable order economics, delivery recovery, and buyer-side store trust.</div>',
  aside:'Synthetic metrics (6,000 orders, 1,184 locked test) do not establish Shopify or WooCommerce accuracy. No real merchant savings have been measured.',
  visual:'<section class="ev-panel" aria-label="Evidence and status summary"><div class="ev-pipe"><strong>Intelligence flow:</strong> Intake → Feature coverage → Rules (+ ML when complete) → Buyer verify / staff review → Delivery outcome &amp; statement</div><div class="ev-row"><div class="ev-stat"><strong>40.8%</strong><span>Synthetic recall (1,184 test)</span></div><div class="ev-stat"><strong>16.5%</strong><span>Synthetic false-positive rate</span></div><div class="ev-stat"><strong>PKR 274.6k</strong><span>Policy vs 390.7k ship-all*</span></div><div class="ev-stat"><strong>0 leaks</strong><span>RLS, idempotency &amp; DR checks</span></div></div><table class="ev-table"><thead><tr><th>Capability</th><th>Status</th><th>Capability</th><th>Status</th></tr></thead><tbody>'+
   Array.from({length:Math.ceil(rows.length/2)},(_,i)=>{const a=rows[i*2],b=rows[i*2+1];return '<tr><td>'+a[0]+'</td><td><strong>'+a[1]+'</strong></td><td>'+(b?b[0]:'')+'</td><td><strong>'+(b?b[1]:'')+'</strong></td></tr>'}).join('')+
  '</tbody></table><p class="source">*Illustrative synthetic cost scenario; aggressive block-any-signal models PKR 259.8k while flagging 71.5% of genuine orders. Verified locally on PostgreSQL 17, Redis 8, and SQLite fixtures.</p></section>'
 };
}
function impactStep(s){
 if(s===1)return evidencePanel();
 if(s===2)return screen('Run a seller pilot','Start with a free historical loss audit, run alongside the seller’s current workflow in shadow mode, then measure contribution per 100 eligible orders in a controlled trial after returns settle.','packing','The packing queue contains approved orders.','<div class="result">Break-even before savings claims: measure actual freight, contact costs, lost genuine sales, and subscription fee on every eligible order.</div>','Real merchant savings and time savings remain unmeasured until consenting pilot trials complete.');
 currentPhoto='';
 const field=(name,label,min,max,step)=>'<div><div class="labline"><label for="'+name+'">'+label+'</label><output id="'+name+'Val"></output></div><input type="range" id="'+name+'" data-input="'+name+'" min="'+min+'" max="'+max+'" step="'+step+'" value="'+state[name]+'"></div>';
 return {title:'What could a seller save?',desc:'Change volume, prevention rate, courier cost, subscription fee, and lost genuine sales. Defaults match docs/FINANCE.md.',extra:'<div class="divider small"><strong>Scenario assumptions</strong><p>20% baseline returns. 25% of orders receive a PKR 5 message. Each lost genuine sale costs PKR 1,000 in margin. Manual checks take 3 minutes each (20% still need review).</p></div>',aside:'Hypothetical scenario only. Live billing, messaging surcharges, and real prevention rates must be validated in a controlled pilot.',visual:'<section class="lab"><h2>Monthly merchant economics (PKR)</h2><div class="metrics" aria-live="polite"><div class="metric"><span id="cashLabel"></span><strong id="cash"></strong></div><div class="metric"><span>Break-even / time freed</span><strong id="hours"></strong></div></div><div class="lab-grid">'+field('volume','Monthly orders',100,10000,100)+field('prevent','Returns prevented (%)',0,50,1)+field('fee','Cost per failed parcel',0,1000,25)+field('software','Monthly software fee',0,15000,500)+field('lost','Genuine sales lost',0,20,1)+'</div><p class="formulas" id="math"></p></section>'};
}
function updateMath(){
 const {volume,fee,prevent,software,lost}=state,returns=Math.round(volume*.2),avoided=Math.round(returns*prevent/100),messages=volume*.25,reviews=messages*.2,burden=messages*5+software+lost*1000,net=avoided*fee-burden,breakeven=burden===0?0:fee>0?Math.ceil(burden/fee):Infinity;
 id('volumeVal').textContent=num(volume);id('preventVal').textContent=prevent+'%';id('feeVal').textContent=money(fee);id('softwareVal').textContent=money(software);id('lostVal').textContent=num(lost)+' (×1,000)';
 id('cashLabel').textContent=net<0?'Projected monthly loss':'Projected net benefit';id('cash').textContent=money(Math.abs(net));
 id('hours').textContent=(breakeven>returns?'Unreachable':breakeven+' returns')+' · '+num(Math.round((messages-reviews)*3/60))+'h';
 id('math').textContent=num(avoided)+' avoided × '+money(fee)+' − '+num(messages)+' msgs × PKR 5 − '+money(software)+' fee − '+money(lost*1000)+' lost margin.';
}
const sections=[null,storeStep,dispatchStep,s=>buyerStep(s,false),s=>buyerStep(s,true),courierStep,impactStep];
function render(focus=true){
 const c=chapters[state.chapter],s=state.step;currentPhoto='';
 id('nav').innerHTML=chapters.map((v,i)=>'<button data-act="go" data-value="'+i+',0"'+(state.chapter===i?' aria-current="step"':'')+'>'+v.name+'</button>').join('');
 if(state.chapter===0)id('main').innerHTML=intro();
 else{
 const view=sections[state.chapter](s);notesCopy=view.desc+' '+(view.aside||'');
 const tabs=c.steps.map((name,i)=>button(name,'step',i,i===s,'step')).join('');
 id('main').innerHTML='<div class="main-grid"><section class="side"><p class="kicker">'+c.name+' / '+(s+1)+' of '+c.steps.length+'</p><h1 class="chapter-title" tabindex="-1">'+view.title+'</h1><p class="desc">'+view.desc+'</p>'+(view.extra||'')+(view.aside?'<p class="small divider">'+view.aside+'</p>':'')+'<div class="steps" role="group" aria-label="Chapter steps">'+tabs+'</div></section>'+view.visual+'</div>';
 if(state.chapter===6&&s===0)updateMath();
 }
 id('notesText').textContent=notesCopy;id('progress').innerHTML='<b>'+c.name+'</b> · '+(state.chapter+1)+' / '+chapters.length;
 id('back').disabled=state.chapter===0;
 id('next').textContent=state.chapter===6&&s===2?'Restart tour':s<c.steps.length-1?'Next · '+c.steps[s+1]:'Next · '+chapters[state.chapter+1].name;
 if(focus){id('main').querySelector('h1').focus({preventScroll:true});window.scrollTo(0,0)}
}
function go(c,s){
 if(s===3&&(c===3||c===4)){
  const answer=c===3?state.wa:state.key;
  if(answer){const resolved=['confirmed','1'].includes(answer)?'SHIP':answer==='review'?'VERIFY_FIRST':'HOLD_CANCEL';if(state.decision!==resolved)decision(resolved)}
 }
 state.chapter=c;state.step=s;render();
}
function advance(d){
 const {chapter:c,step:s}=state,n=chapters[c].steps.length;
 if(d>0&&s===n-1&&c===chapters.length-1){state=initial();render();return}
 if(s+d>=0&&s+d<n)go(c,s+d);else if(c+d>=0&&c+d<chapters.length)go(c+d,d>0?0:chapters[c-1].steps.length-1);
}
function decision(value){state.decision=value;state.linked=false;state.result=''}
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return;
 if(b.dataset.close){id(b.dataset.close).close();return}
 const {act,value}=b.dataset;
 switch(act){
 case 'go':{const [c,s]=value.split(',').map(Number);go(c,s);break}
 case 'step':go(state.chapter,Number(value));break;
 case 'consent':state.consentStage=Number(value);render();break;
 case 'app':id('appBtn').click();break;
 case 'zoom':id('zoomImg').src=images[currentPhoto].src;id('zoomImg').alt=id('main').querySelector('.fighead strong').textContent;id('zoomTitle').textContent=id('zoomImg').alt;id('zoom').showModal();break;
 case 'vote':state.vote=value;state.wa='';state.key='';decision('VERIFY_FIRST');go(2,1);break;
 case 'reply':state.wa=value;decision(value==='confirmed'?'SHIP':value==='review'?'VERIFY_FIRST':'HOLD_CANCEL');go(3,3);break;
 case 'key':state.key=value;decision(value==='1'?'SHIP':'HOLD_CANCEL');go(4,3);break;
 case 'clear':decision('SHIP');go(5,1);break;
 case 'link':state.linked=true;go(5,2);break;
 case 'outcome':state.result=value;go(5,3);break;
 case 'source':case 'feature':case 'carrier':state[act]=value;render(false);id('main').querySelector('[data-act="'+act+'"][aria-pressed="true"]')?.focus({preventScroll:true});break;
 }
});
id('main').addEventListener('input',e=>{if(e.target.dataset.input){state[e.target.dataset.input]=Number(e.target.value);updateMath()}});
id('next').onclick=()=>advance(1);id('back').onclick=()=>advance(-1);id('notesBtn').onclick=()=>id('notes').showModal();
id('full').hidden=!document.fullscreenEnabled;id('full').onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen()}catch{id('full').textContent='Use browser full screen'}};
document.addEventListener('fullscreenchange',()=>{id('full').textContent=document.fullscreenElement?'Exit full screen':'Full screen'});
document.addEventListener('keydown',e=>{if(document.querySelector('dialog[open]')||e.target.matches('input,select,textarea')||e.altKey||e.ctrlKey||e.metaKey)return;if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();advance(e.key==='ArrowRight'?1:-1)}});
render(false);


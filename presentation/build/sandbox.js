(() => {
 const samples=OFFLINE_FIXTURES;
 document.addEventListener('keydown',e=>{
  if(e.key==='Escape' && !document.querySelector('[role=dialog],dialog[open]'))parent.postMessage('return-to-tour','*')
 },true)
 // Keep local files out of the walkthrough. Supply a fixed, fictional CSV to the portal form.
 new MutationObserver(()=>{
  for(const link of document.querySelectorAll('a.fin-download:not([data-sample])')){
   const audit=link.download.startsWith('loss-audit')
   const sample=audit?samples.audit:samples.statement
   const form=link.parentElement.querySelector('form')
   if(!form)continue
   link.dataset.sample='true'
   link.textContent=audit?'Run sample audit · 100 orders':'Run sample statement · settled #1042'
   link.setAttribute('role','button')
   link.addEventListener('click',e=>{
    e.preventDefault()
    const data=new DataTransfer()
    data.items.add(new File([sample.csv],link.download,{type:'text/csv'}))
    form.querySelector('input[type=file]').files=data.files
    form.requestSubmit()
   })
   form.hidden=true
  }
 }).observe(document.body,{childList:true,subtree:true})
 const merchant={tenant_id:'sample',name:'Indus Supply · Demo store',role:'owner'};
 const fixtures=[
 ['Everyday tote + cap','Amina','Lahore',6450,'SHOPIFY','VERIFY_FIRST'],
 ['Canvas weekender','Ahmed','Karachi',8900,'WOOCOMMERCE','SHIP'],
 ['Cotton overshirt','Fatima','Islamabad',3950,'SHOPIFY','SHIP'],
 ['Field notebook','Hassan','Multan',1250,'SHADOW','SHIP'],
 ['Linen trousers','Ali','Lahore',4650,'SHOPIFY','VERIFY_FIRST'],
 ['Zip pouch','Hina','Karachi',2200,'SHADOW','HOLD']
 ];
 const rows=fixtures.map(([product,name,city,amount_pkr,data_source,decision],i)=>({
  order_id:'CG-'+(1042-i),source_order_id:'#'+(1042-i),customer_name:name+' · demo buyer',product,city,amount_pkr,data_source,decision,decision_revision:1,
  queue_status:i===2?'closed_cancelled':'open',storefront_conflict:i===2,verified:decision==='SHIP',items_count:i?1:2,phone:'•••• 0100',messages:[],outcome:null,
  decision_why:decision==='VERIFY_FIRST'?'Verify the order with the buyer before dispatch.':decision==='SHIP'?'Buyer confirmed the order.':'Review the order before dispatch.',
  rule_score:i===0?40:decision==='HOLD'?65:decision==='VERIFY_FIRST'?30:5,
  ml_probability:null,
  coverage:{available:i===0?10:9,total:13,missing:i===0?['customer_past_delivered','customer_past_refusals','phone_fraud_history']:['phone_velocity_24h','customer_past_delivered','customer_past_refusals','phone_fraud_history'],status:'missing_inputs'},
  phone_velocity_24h:i===0?3:null,
  customer_past_delivered:null,
  customer_past_refusals:null,
  reasons:i===0?['Same phone placed 3+ orders in 24 hours','Address is very short / incomplete','Address has no landmark']:[]
 }));
 const orders=new Map(rows.map(o=>[o.order_id,o]));
 const connections=[{id:'demo-shop',kind:'shopify',name:'Indus Supply',active:true,options:{},setup:{status:'done'}}];
 const buyerProfiles=[{shop:'indus-supply-demo.myshopify.com',published_at:null,display_name:'Indus Supply',website_url:'https://indussupply.example.pk',return_policy_url:'',support_contact:'support@indussupply.example.pk',verification_level:'store_verified',badge_enabled:false}];
 const costProfile={default_margin_pct:35,packaging_paisa:5000,outbound_freight_paisa:25000,return_freight_paisa:10000,cod_fee_bps:200,message_cost_paisa:500,call_cost_paisa:1500,staff_review_paisa:2500,monthly_subscription_paisa:0,courier_rates:{},configured:false,updated_at:null};
 const shipments=new Map(), permissions=new Map(), attempts=new Map(), recoveries=new Map();
 const json=(body,status=200,headers={})=>new Response(JSON.stringify(body),{status,headers:{'Content-Type':'application/json',...headers}});
 const demoOnly=()=>json({detail:'This action needs an external provider or server. Use the guided tour to try its synthetic example.'},409);
 window.fetch=async (url,options={})=>{
  const u=new URL(String(url),'https://sandbox.invalid'),p=u.pathname,method=options.method||'GET';
  const body=typeof options.body==='string'?JSON.parse(options.body):{};
  if(p==='/api/auth/session'&&method==='GET')return json({merchant,memberships:[merchant]});
  if(p==='/api/orders'&&method==='GET'){
   const view=u.searchParams.get('view'),search=(u.searchParams.get('search')||'').toLowerCase();
   const list=rows.filter(o=>view==='conflicts'?o.storefront_conflict:view==='closed'?o.outcome||o.queue_status!=='open':view==='packing'?o.decision==='SHIP'&&o.verified&&!o.needs_review&&!o.outcome&&!o.storefront_conflict:!o.outcome&&o.queue_status==='open').filter(o=>[o.product,o.order_id,o.source_order_id].join(' ').toLowerCase().includes(search));
   return json(list,200,{'X-Total-Count':String(list.length)});
  }
  if(p==='/api/merchant/connections'&&method==='GET')return json(connections);
  if(p==='/api/merchant/buyer-cases'&&method==='GET')return json([]);
  if(p==='/api/merchant/buyer-profiles'&&method==='GET')return json(buyerProfiles);
  if(p==='/api/merchant/buyer-profiles'&&method==='PUT'){
   const found=buyerProfiles.find(s=>s.shop===body.shop);
   if(found){
    found.published_at=body.publish?new Date().toISOString():null;
    for(const k of ['display_name','website_url','return_policy_url','support_contact','badge_enabled'])if(k in body)found[k]=body[k];
   }
   return json({published:!!body.publish});
  }
  if(p==='/api/merchant/finance/costs'){
   if(method==='PUT'){Object.assign(costProfile,body,{configured:true,updated_at:new Date().toISOString()})}
   return json(costProfile);
  }
  if(p==='/api/merchant/ops/usage'&&method==='GET'){
   return json({counts:{orders:rows.length,verification_attempts:0,voice_jobs:0,buyer_links:0,buyer_cases:0},integration_jobs:{queued:0,running:0,done:0,failed:0},estimated_direct_usage_paisa:0,usage_breakdown:{verification_messages_paisa:0,voice_jobs_paisa:0,unit_message_cost_paisa:500,unit_call_cost_paisa:1500,configured_profile:false},tiers:{plans:[]},evidence_basis:'heuristic_prior',note:'Simulated workspace counts.'});
  }
  if(p==='/api/merchant/intelligence/couriers'&&method==='GET'){
   return json({city:u.searchParams.get('city'),couriers:[{city:'lahore',courier:'tcs',shipments:12,delivered:10,returned:2,refused:0,delivery_rate:0.8333,wilson_low:0.552,wilson_high:0.953,avg_billed_freight_paisa:24000,expected_contribution_paisa:54000,low_sample:true}]});
  }
  if(method==='GET'&&['/api/merchant/api-keys','/api/merchant/webhook-deliveries','/api/merchant/shopify/privacy'].includes(p))return json([]);
  if((p==='/api/merchant/finance/reconcile'||p==='/api/merchant/finance/loss-audit')&&method==='POST'){
   const sample=p.endsWith('loss-audit')?samples.audit:samples.statement
   return await options.body.get('file').text()===sample.csv?json(sample.report):demoOnly()
  }
  const parts=p.split('/'),index=parts.indexOf('orders'),order=orders.get(parts[index+1]);
  if(index<0||!order)return demoOnly();
  const action=parts[index+2],channel=parts[index+3],key=order.order_id+':'+channel;
  if(!action&&method==='GET')return json(order);
  if(action==='dispatch-address'&&method==='PUT'){
   if(!body.saved_at_source||!/[0-9]/.test(body.address))return json({detail:'Include a house or street number and save it at the source.'},422)
   order.next_action=null;order.addressChecked=true;return json({})
  }
  if(action==='verify'&&method==='POST'){
   const parsed=body.text.toLowerCase().trim().replace(/[.,!]/g,'');
   const yes=REPLY_CONFIRM.includes(parsed)||parsed==='ji mera order confirm kar dein',no=REPLY_DENY.includes(parsed)||parsed==='mujhe yeh order nahi chahiye';
   if(yes||no){order.decision=yes?'SHIP':'HOLD_CANCEL';order.verified=true}
   order.next_action=yes&&order.order_id==='CG-1042'&&!order.addressChecked?{action:'fix_address',title:'Ask for the missing address details',next_step:'Buyer confirmed. Check the source address before dispatch.'}:null;
   order.needs_review=!yes&&!no;order.decision_revision++;
   order.decision_why=yes?'Customer confirmed the order':no?'Customer declined the order':'Clarify the requested change with the buyer.';
   order.messages.push({text:body.text,source:'Recorded reply',intent:yes?'CONFIRM':no?'DENY':'UNCLEAR',at:new Date().toISOString(),decision_revision:order.decision_revision});
   return json({decision:order.decision});
  }
  if(action==='verification'&&!channel){
   const demo=order.order_id==='CG-1042'
   const log=['contact_opt_in','contact_queued','contact_accepted','whatsapp_delivered','whatsapp_read','whatsapp_inbound_received','auto_qa_replied','auto_qa_blocked']
   if(order.verified)log.push('whatsapp_ack_sent')
   return json({live_enabled:false,channels:['whatsapp','calls'].map(c=>demo&&c==='whatsapp'?{
    channel:c,opted_in:true,consent_source:'Sample checkout',
    attempt:{id:'demo',status:order.verified?(order.decision==='SHIP'?'confirmed':'denied'):'waiting_review',delivery_status:'read'},
    events:log.map((action,i)=>({action,reference:'Sample',at:'2026-12-18T10:'+String([10,11,12,12,12,12,13,14,18][i])+':00',actor:'demo'}))
   }:{channel:c,opted_in:permissions.get(order.order_id+':'+c)||false,attempt:null})})
  }
  if(action==='contact-consent'){permissions.set(key,body.opted_in);return json({})}
  if(action==='verification'&&channel&&method==='POST'){
   if(!permissions.get(key))return json({detail:'Record sample opt-in first.'},409);
   attempts.set(key,{id:'demo',status:'queued'});return json({});
  }
  if(action==='buyer-link'){
   if(method==='POST')return json({token:'sample.demo-preview-only-token',expires:new Date(Date.now()+48*3600*1000).toISOString()});
   if(method==='DELETE')return json({status:'revoked'});
  }
  if(action==='shipment'){
   if(method==='PUT')shipments.set(order.order_id,{...body,terminal:null,evidence_reference:null});
   return json({shipment:shipments.get(order.order_id)||null,recovery:recoveries.get(order.order_id)||null});
  }
  if(action==='recovery'&&method==='POST'){
   const prev=recoveries.get(order.order_id);
   const next={revision:(prev?prev.revision:0)+1,reason:body.reason,failure_category:body.failure_category||'unknown_failure',action:body.action};
   recoveries.set(order.order_id,next);return json({revision:next.revision,action:next.action});
  }
  if(action==='profit-advice'&&method==='GET'){
   if(order.order_id==='CG-1042'&&!order.addressChecked)return json(samples.advice);
   return json({...samples.advice,order_id:order.order_id,address_detail:null,recommended_action:'ship_now',actions:[],evidence_basis:'heuristic_prior',failure_probability:0.08+0.67*order.rule_score/100});
  }
  if(action==='outcome'&&method==='POST'){order.outcome=body.outcome;const shipment=shipments.get(order.order_id);if(shipment)shipment.terminal=body.outcome;return json({})}
  if(action==='refusal-evidence'&&shipments.has(order.order_id)){shipments.get(order.order_id).evidence_reference=body.confirmed?body.reference:null;return json({})}
  return demoOnly();
 };
 document.addEventListener('click',event=>{if(event.target.closest('a'))event.preventDefault()});
})();

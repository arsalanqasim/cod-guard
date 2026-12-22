(() => {
 const merchant={tenant_id:'sample',name:'Indus Supply · Demo store',role:'owner'};
 const fixtures=[
 ['Everyday tote + cap','Amina','Lahore',6450,'SHOPIFY','VERIFY_FIRST'],
 ['Canvas weekender','Omar','Karachi',8900,'WOOCOMMERCE','SHIP'],
 ['Cotton overshirt','Mina','Islamabad',3950,'SHOPIFY','SHIP'],
 ['Field notebook','Zain','Multan',1250,'SHADOW','SHIP'],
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
 const buyerProfiles=[{shop:'indus-supply-demo.myshopify.com',published_at:null}];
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
   if(found)found.published_at=body.publish?new Date().toISOString():null;
   return json({published:!!body.publish});
  }
  if(method==='GET'&&['/api/merchant/api-keys','/api/merchant/webhook-deliveries','/api/merchant/shopify/privacy'].includes(p))return json([]);
  if(p==='/api/merchant/finance/reconcile'&&method==='POST')return demoOnly();
  const parts=p.split('/'),index=parts.indexOf('orders'),order=orders.get(parts[index+1]);
  if(index<0||!order)return demoOnly();
  const action=parts[index+2],channel=parts[index+3],key=order.order_id+':'+channel;
  if(!action&&method==='GET')return json(order);
  if(action==='verify'&&method==='POST'){
   const parsed=body.text.toLowerCase().trim().replace(/[.,!]/g,'');
   const yes=REPLY_CONFIRM.includes(parsed),no=REPLY_DENY.includes(parsed);
   if(yes||no){order.decision=yes?'SHIP':'HOLD_CANCEL';order.verified=true}
   order.needs_review=!yes&&!no;order.decision_revision++;
   order.decision_why=yes?'Customer confirmed the order':no?'Customer declined the order':'Clarify the requested change with the buyer.';
   order.messages.push({text:body.text,source:'Recorded reply',intent:yes?'CONFIRM':no?'DENY':'UNCLEAR',at:new Date().toISOString(),decision_revision:order.decision_revision});
   return json({decision:order.decision});
  }
  if(action==='verification'&&!channel)return json({live_enabled:true,channels:['whatsapp','calls'].map(c=>({channel:c,opted_in:permissions.get(order.order_id+':'+c)||false,attempt:attempts.get(order.order_id+':'+c)||null}))});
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
   const next={revision:(prev?prev.revision:0)+1,reason:body.reason,action:body.action};
   recoveries.set(order.order_id,next);return json({revision:next.revision,action:next.action});
  }
  if(action==='outcome'&&method==='POST'){order.outcome=body.outcome;const shipment=shipments.get(order.order_id);if(shipment)shipment.terminal=body.outcome;return json({})}
  if(action==='refusal-evidence'&&shipments.has(order.order_id)){shipments.get(order.order_id).evidence_reference=body.confirmed?body.reference:null;return json({})}
  return demoOnly();
 };
 document.addEventListener('click',event=>{if(event.target.closest('a'))event.preventDefault()});
})();

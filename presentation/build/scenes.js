// Each beat belongs to one presenter-controlled scene. No external services.
const money=n=>'PKR '+Math.round(n).toLocaleString('en-US')
const button=(action,label,value='',cls='')=>'<button class="'+cls+'" data-do="'+action+'" data-value="'+value+'">'+label+'</button>'
const step=(at,content,cls='')=>'<div class="step '+cls+'" data-at="'+at+'">'+content+'</div>'
const row=(label,value,note='')=>'<div class="row"><span>'+label+(note?'<small>'+note+'</small>':'')+'</span><strong>'+value+'</strong></div>'
const sheet=(title,body)=>'<div class="sheet"><h3>'+title+'</h3>'+body+'</div>'
const sum=(label,value)=>'<div class="total"><span>'+label+'</span><b>'+value+'</b></div>'
const line=(at,...args)=>step(at,row(...args))
const img=(key,alt)=>'<button class="capture" data-do="zoom" data-value="'+key+'"><img alt="'+alt+'" src="'+images[key].src+'"></button>'
const slider=(key,label,lo,hi,val,inc=1)=>'<label>'+label+'<input id="'+key+'" type="range" min="'+lo+'" max="'+hi+'" step="'+inc+'" value="'+val+'"><output id="'+key+'Out"></output></label>'
function parcel(end=false){
 return `<svg viewBox="0 0 700 540" class="cover" role="img" aria-label="Illustrated parcel for Amina in Lahore, order 1042">
 <defs><pattern id="grid" width="28" height="28" patternUnits="userSpaceOnUse"><circle cx="3" cy="3" r="1.2" fill="#ffffff" opacity=".17"/></pattern>
 <linearGradient id="face" x2=".3" y2="1"><stop stop-color="#f2c99d"/><stop offset="1" stop-color="#cc9160"/></linearGradient>
 <linearGradient id="lid"><stop stop-color="#ffebcc"/><stop offset="1" stop-color="#ecc18d"/></linearGradient>
 <filter id="blur"><feGaussianBlur stdDeviation="16"/></filter></defs>
 <path fill="url(#grid)" d="M0 0h700v540H0z"/>
 <path class="route" d="M-10 365 Q50 454 108 394 T367 182 Q486 183 579 111 T724 164" stroke="#beafff" fill="none" stroke-width="3"/>
 <g fill="#dbd4ff" font-family="Source" font-size="17"><circle cx="108" cy="394" r="7"/><circle cx="579" cy="111" r="7"/><text x="51" y="429">Store</text><text x="552" y="88">Lahore</text></g>
 <ellipse cx="362" cy="425" rx="211" ry="42" fill="#080417" opacity=".6" filter="url(#blur)"/>
 <g class="parcel"><path fill="url(#face)" d="M148 169L401 232V449L148 378Z"/>
 <path fill="#a86b42" d="M401 232L555 144V352L401 449Z"/>
 <path fill="url(#lid)" d="M148 169L298 92L555 144L401 232Z"/>
 <path fill="#b48044" opacity=".65" d="M244 120L500 175V224L464 245V196L211 137Z"/>
 <path fill="none" stroke="#694126" opacity=".45" d="M228 128L482 186V233"/>
 <g transform="matrix(1 .26 0 1 177 206)"><rect rx="4" fill="#fffaf1" width="190" height="141"/>
 <text x="14" y="24" font-family="Barlow" font-size="16" fill="#292139">INDUS SUPPLY</text>
 <text x="14" y="64" font-family="Barlow" font-size="41" fill="#292139">#1042</text>
 <text x="14" y="87" font-family="Source" font-size="16">Amina · Lahore</text>
 ${Array.from({length:40},(_,i)=>'<rect x="'+(14+i*4)+'" y="102" width="'+(1+(i*i%7)%3)+'" height="24" fill="#201d2e"/>').join('')}</g>
 <g transform="matrix(.82 -.5 0 1 426 311)" fill="#502f1e"><path d="M0 0l12 -19 12 19h-8v28H8V0M35 0l12 -19 12 19h-8v28h-8V0"/><rect y="34" width="61" height="4"/></g></g>
 <g class="step" data-at="1.6" transform="translate(408 350)"><rect width="222" height="90" rx="13" fill="${end?'#baf4cf':'#e6dfff'}"/>
 <text x="19" y="29" font-family="Source" font-size="18" fill="#362657">${end?'Delivered & collected':'Cash on delivery'}</text>
 <text x="19" y="67" font-family="Barlow" font-size="34" fill="#292139">PKR 6,450</text></g></svg>`
}
function shop(){
 return '<div class="window shop"><div class="topbar"><i class="bag">S</i>Shopify <small style="color:#ddd">Indus Supply</small></div><div class="shopdata"><h3>Orders &nbsp; › &nbsp; #1042 &nbsp; <span class="pill">Payment pending</span></h3><article><b>Unfulfilled (2)</b>'+line(.6,'Everyday tote','4,950')+line(1.2,'Canvas cap','1,500')+line(2,'Total','PKR 6,450')+'</article><article><b>Customer</b><p>Amina<br>Lahore, Pakistan</p><small>Cash on delivery</small><p>WhatsApp opt-in recorded</p></article>'+step(3.1,'Order received → COD-Guard &nbsp; <b>#1042</b>','total')+'</div></div>'
}
function phone(muse=false){
 return '<section class="phone '+(muse?'muse':'')+'"><div class="phonehead">‹ <span class="avatar">'+(muse?'M':'IS')+'</span><span><strong>'+(muse?'Muse':'Indus Supply')+'</strong><small>'+(muse?'Merchant assistant':'Business account')+'</small></span><b>···</b></div><div class="thread" id="'+(muse?'assistant':'buyer')+'"></div><div class="compose">'+(muse?'Ask Muse':'Message')+'<b>↑</b></div></section>'
}
const duo=(left,right)=>'<div class="duo">'+left+right+'</div>'
const log=(title,body)=>'<section class="log"><h3>'+title+'</h3>'+body+'</section>'
const tool=name=>'<span class="tool">✓ '+name+'</span>'
const waStart='Please confirm or cancel cash-on-delivery order #1042. To stop WhatsApp order messages, reply STOP.'
const ask='20% discount mil sakta hai?'
const reply='We can’t offer a discount today. Would you like to keep the order at PKR 6,450?'
const confirm='Ji, mera order confirm kar dein.'
const ack='Thank you, your order #1042 is confirmed. We will dispatch it soon.'
const chats={
 whatsapp:[[.4,0,0,waStart+'<br><br><b style="color:#06765e">✓ Confirm &nbsp; × Cancel</b>'],[3.4,0,1,'Mera order kitne ka hai?'],[6,0,0,'The cash-on-delivery total for order #1042 is PKR 6,450. Please tap Confirm or Cancel to update your order.'],[10,0,1,ask]],
 muse:[[0,0,1,ask],[1,1,1,'Kisi buyer ko jawab chahiye?'],[3.6,1,0,tool('Checked WhatsApp threads')+'#1042 is asking for 20% off. The automatic reply was held.'],[7,1,1,'No discount today. Ask if she wants to keep the order.'],[10,1,0,tool('Prepared a reply')+reply+'<br><br><b>Approve this message?</b>']],
 approved:[[0,0,1,ask],[0,1,1,'Send the approved reply.'],[1.7,1,0,tool('Approval used once')+'Reply sent. The order total is unchanged.'],[3.4,0,0,reply],[6,0,1,confirm],[8.2,0,0,ack],[11,1,1,'Order ka status?'],[13.5,1,0,tool('Inspected #1042')+'Confirmed. Check the missing address details before handoff.']],
 rejected:[[0,0,1,ask],[.5,1,1,'Cancel that draft.'],[2,1,0,tool('Draft discarded')+'Nothing sent. The buyer is still waiting.']],
 voice:[[.5,0,1,'▷ ︳▂▅▇▃▂▆▃▇▅▂▅▃ &nbsp; 0:06'],[2.5,0,1,'<span lang="ur" dir="rtl">گھر نمبر بارہ، گلی پانچ، مسجد کے پاس۔</span>'],[6,0,0,'Shukriya, Fatima. We’ll check the address.']]
}
const nodes=items=>'<div class="board">'+items.map(([a,b],i)=>step(.4+i*.88,'<strong>'+a+'</strong><small>'+b+'</small>','node')).join('')+'</div>'
const tracking=()=>sheet('Shipment · TCS · DEMO-1042',
 line(.3,'Buyer confirmed','✓')+line(1.5,'Address corrected','Lahore','Staff saved the house number and landmark in Shopify.')+
 line(3,'Ready to pack','2 items')+line(4.5,'Seller links the tracking number','DEMO-1042')+
 step(6,sum('Delivered · cash at the door','PKR 6,450'))+step(7,'<small>Check the courier statement before counting this as settled.</small>'))
const risk=()=>sheet('Why verify #1042?',line(.4,'Three orders on one phone','+20','Within 24 hours at this store')+line(1.5,'Very short address','+15')+line(2.6,'No landmark','+5')+step(3.6,'<i class="bar" style="width:40%"></i>'+sum('Verify first','40 / 100'))+step(4.5,'<small>10 of 13 inputs available. The model skips this example.</small>'))
function comparison(){
 const checks=[
  ['WhatsApp confirmation',true,true,true],
  ['Automated Urdu calls',true,false,true],
  ['Review courier settlements',true,false,true],
  ['Book a courier directly',false,true,true],
  ['Rank six actions by expected profit',true,false,false],
  ['Approve AI replies about discounts',true,false,false],
  ['Let buyers reopen complaints',true,false,false],
 ]
 const mark=listed=>listed?'<span class="yes" aria-label="Documented">✓</span>':'<span aria-label="Not listed">—</span>'
 return '<div class="matrix"><table aria-label="Selected product features"><thead><tr><th>What can the team do?</th><th>COD-Guard</th><th>COD Order Shield</th><th>ConfirmFlow</th></tr></thead><tbody>'+
 checks.map(([task,ours,shield,flow],i)=>'<tr class="step" data-at="'+(.35+i*.46)+'"><th scope="row">'+task+'</th><td>'+(ours?mark(true):'<span class="planned">Planned</span>')+'</td><td>'+mark(shield)+'</td><td>'+mark(flow)+'</td></tr>').join('')+
 '</tbody></table><small>✓ Documented &nbsp; · &nbsp; — Not listed on the pages reviewed</small></div>'
}
const compare=()=>sheet('Expected contribution per order',slider('freight','Outbound freight · PKR',100,900,250,25)+slider('message','Message cost · PKR',0,60,5)+ '<div id="advice"></div><small>Three options for #1042. Estimates use the rule score and assumed costs.</small>')
const cash=()=>sheet('Monthly difference · 1,000 orders',slider('share','Orders contacted (%)',0,100,25,5)+slider('price','Cost per message · PKR',0,15,5)+slider('miss','Extra failed deliveries',0,25,0)+slider('lost','Good sales lost',0,10,0)+'<div id="savings"></div><small>PKR 350 per failure and PKR 1,000 per lost sale. Other costs held equal.</small>')
const record=()=>sheet('Courier statement &nbsp; / &nbsp; #1042',line(.4,'Cash collected','PKR 6,450')+line(1.5,'Expected freight','PKR 250')+line(2.6,'Billed freight','PKR 350')+step(3.8,sum('Extra freight to investigate','PKR 100'))+line(5,'Goods and other costs','PKR 4,300')+line(6,'Contribution after costs','PKR 1,800'))
const trust=()=>sheet('<span class="shield">✓</span> Indus Supply · Buyer Desk',line(.5,'indus-supply-demo.myshopify.com','✓ Listed')+line(1.7,'Delivered parcels','86 of 100','Sample settled shipments')+line(3,'Private order link','48 hours')+line(4,'Amina reports a missing cap','Open')+line(5.5,'Seller offers to send the cap','Answered')+step(7,sum('Still unresolved?','Reopen case')))
function evaluation(){
 return '<div class="plot"><h3>Orders flagged for attention</h3>'+
 step(.4,'<div class="row"><span>Orders with a bad outcome</span><strong>245 of 601</strong></div><div class="track"><i class="bar" style="width:40.77%"></i></div><p>40.77% caught</p>')+
 step(2.2,'<div class="row"><span>Genuine orders</span><strong>96 of 583</strong></div><div class="track"><i class="bar" style="width:16.47%"></i></div><p>16.47% flagged by mistake</p>')+
 step(4.5,'<p>Of the orders flagged, 71.85% had a bad outcome.</p>')+'</div>'
}
const scenes=[
['The problem',60,'Who pays for the return trip?','Amina orders a tote and a cap in Lahore. If she refuses the parcel, the seller could pay for both journeys.','dark',()=>parcel(),'Synthetic order · Indus Supply','Market','Ask for a show of hands. Would you send this parcel before speaking to Amina? The price on the label is what the buyer owes. It is much more than the seller earns. In this example the trip out costs 250 rupees and the return costs another 100. We will follow one order from checkout to the courier statement.'],
['Storefront',60,'One checkout, one order','Shopify sends an eligible order to the dispatch queue. The team keeps the same order number throughout.','mint',shop,'Shopify Admin · offline reconstruction','Connections','Point at the two items and the payment status. Payment is still pending because Amina will pay at the door. Show how the order number moves into the queue. If contact details are unavailable, staff must check the source. This is a fictional store.'],
['Dispatch desk',40,'Would you ship it?','The team has a few seconds to decide. Vote before opening the evidence behind the recommendation.','blue',()=>img('current','Indus Supply dispatch queue with order #1042'),'Portal capture · select to enlarge','Operations','Ask the panel to choose. A hold can lose a good customer. Shipping blindly can waste freight. Let someone explain their choice, then move to the evidence.'],
['Risk signals',40,'Three reasons to check','A busy phone number and a vague address deserve a question. The score measures warning signs and does not establish fraud.','peach',risk,'Rule points · synthetic order','Intelligence','Add the points aloud. Forty points does not mean a forty percent chance of refusal. The model lacks required history here. Demonstrate Ahmed’s cancellation in the deep dive if asked.'],
['Next action',40,'Which check is worth it?','Contribution is what stays with the seller after costs. Raise outbound freight to PKR 600. Which option now comes first?','mint',compare,'Illustrative costs · heuristic estimates','Address & costs','The underlying assumptions are uncertain. Raise freight to 600, then increase the message price to show where the choices change. A separate address check still applies. For our example the seller chooses WhatsApp and asks staff to verify the address.'],
['WhatsApp',70,'Amina has a question','With contact permission on record, the worker queues a confirmation. Amina asks about the total, then asks for a discount.','mint',()=>duo(phone(),log('Delivery log',line(.4,'Permission','Recorded')+line(1.1,'Confirmation','Sent')+line(2,'Delivery','Read')+line(6,'Order total','Answered')+line(10.4,'Discount','Held')+step(11,'<small>The seller decides what to offer.</small>'))),'WhatsApp · simulated messages','WhatsApp','The business can respond to a factual question from the order details. The new worker uses rules and templates. The buyer asks in Roman Urdu how much she owes. A discount would change the deal, so the worker records a hold. No live messages are sent.','whatsapp'],
['Merchant assistant',55,'The seller asks Muse','The merchant asks which buyer needs an answer. Muse reads the thread and prepares a reply for approval.','blue',()=>duo(phone(),phone(true)),'Buyer’s WhatsApp · Merchant’s Muse · simulated','Muse','Read the seller’s question as “Does a buyer need an answer?” The left phone belongs to Amina. On the right, the seller tells Muse what to offer. The prepared reply requires a decision. Reject it first if you want to demonstrate that nothing goes out.','muse'],
['Merchant decision',65,'One approval, one reply','The seller keeps the original price. Watch the approved reply reach WhatsApp, then follow Amina’s confirmation back to Muse.','mint',()=>duo(phone(),phone(true)),'Message approval · no Shopify price change','Muse','Amina says “Yes, please confirm my order.” Acknowledgement is automatic in this example. Muse checks the decision when the merchant asks. The confirmation alone does not fix the short address. Show the delivery trail in the demo app.','approved'],
['Voice & calls',60,'What if the buyer speaks Urdu?','Fatima sends a voice note from Islamabad. Staff check the transcript before using her address. Try the separate keypad call below.','peach',()=>duo(phone(),log('Staff review',step(2.7,'<p>Ghar number barah, gali paanch, masjid ke paas.</p>')+step(4.2,'<p>House 12, Street 5, near the mosque.</p>')+line(5,'Decision','Unchanged')+step(6,'<small>A staff member checks the source order and replies.</small>'))),'Silent voice-note simulation · sample transcript','Voice','This is a different buyer. The Urdu transcript could contain an error, especially in a number or name. The staff member checks before acting. Open the keypad example to show how someone without a voice note can respond.','voice'],
['Delivery',35,'Back to Amina’s parcel','Staff check the missing address details with Amina and save them in Shopify. The seller books the courier and links the parcel.','blue',tracking,'Simulated courier result · cash on delivery','Couriers','Return to the original order. Shipping is arranged outside COD-Guard. A linked tracking number connects a delivered event to the right order. We still need the statement to see what the seller kept.'],
['Recovery',40,'A missed doorbell','Hassan is away when the courier arrives in Multan. His missed delivery needs a second attempt without a refusal on his record.','peach',()=>sheet('Hassan · Multan · #1039',line(.5,'First attempt','Unavailable')+line(2,'Review','Retry requested')+line(3.6,'Staff approval','Approved')+line(5,'Manual courier handoff','Relayed')+step(6.5,sum('Second attempt','Delivered'))),'Alternative scenario · seller-arranged retry','Couriers','A missed doorstep can have many causes. Show the difference between a return and a refusal. Staff must corroborate a refusal before it is eligible for seller training.'],
['Buyer protection',60,'Can the buyer trust the store?','A buyer can check a participating store and use a private link to report a problem. Amina’s parcel arrived, but the cap was missing.','mint',trust,'Sample report and case · separate from settlement','Buyer Desk','Explain that a delivered status only proves the parcel arrived. Amina can report a missing item privately. The seller’s response stays attached to the case. A public store report is based on available outcomes and cannot guarantee any single purchase.'],
['Finance',40,'Where did PKR 100 go?','The courier charged more than the seller expected. The statement shows the difference and the amount left after recorded costs.','blue',record,'Synthetic statement · before any replacement costs','Finance','Subtract billed freight and costs from 6,450. The extra 100 is a question for the courier, not a proven overcharge. The replacement cap could reduce this margin further. Open Finance for the historical loss audit.'],
['Business impact',50,'When does it pay off?','Compare messaging every buyer with checking a smaller group. Move the sliders to see how quickly missed risks can erase the saving.','mint',cash,'What-if comparison · no measured savings','Finance','Start at 250 messages instead of 1,000. At five rupees each the difference is 3,750. Add eleven extra failures and the advantage disappears. A seller trial should also track staff time and lost good orders.'],
['Engineering',45,'How does it fit together?','The portal shows the order. Background workers handle slower jobs. The team can trace a decision back to the evidence.','dark',()=>nodes([['01 · Storefront','Shopify, WooCommerce or CSV'],['02 · FastAPI','Checks and records each order'],['03 · PostgreSQL','Keeps merchant data separate'],['04 · Redis + Celery','Run contact and voice jobs'],['05 · React portal','Staff review the evidence'],['06 · Outcomes','Courier and finance records']]),'Merchant platform · simplified data flow','Engineering','Explain this as a team. The front desk accepts orders, private filing cabinets separate stores, and workers handle messages. The portal brings the evidence back to the seller. The desktop demo uses synthetic data without those services.'],
['Evaluation',50,'How often did it catch a risk?','Of 601 test orders with a bad outcome, the policy flagged 245 and missed 356. A seller trial still has to show whether these checks save money.','dark',evaluation,'Locked test set · 1,184 synthetic orders','Evidence','Explain both errors. A missed risk can lead to a wasted journey. An unnecessary flag can make a good buyer wait. This benchmark uses synthetic examples with complete inputs. It does not measure live Shopify accuracy.'],
['Order recap',30,'Did the order earn its trip?','Amina confirmed. The parcel arrived. The seller found an extra freight charge and a missing item to resolve. That is what the order status alone would miss.','dark',()=>parcel(true),'Next test · contribution per 100 eligible orders','Evidence','Close by asking what the seller kept. The answer depends on the courier bill and the open complaint. A controlled seller trial would measure the real difference once returns settle. Now compare what the seller just did with the alternatives.'],
['Market comparison',60,'Why COD‑Guard?','The seller can compare six ways to handle an order, control what the assistant promises and resolve problems after delivery.','mint',comparison,'Selected features · December 2026 · see sources in Explore deeper','Market','All three tools confirm orders on WhatsApp. Both competitors offer courier booking, which is still planned here. Look at the last three rows. We compared the money left after each action, kept the seller in control of a sensitive reply and gave Amina a way to reopen the case. In the sample statement, we also caught PKR 100 in extra freight. A dash means we could not verify a feature on the vendor page. These are documented capabilities, not results from a head-to-head trial.']
]

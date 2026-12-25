"""Build the offline reports with the same calculations as the merchant API."""
from finance import HEADER, parse_statement, reconcile
from finance_audit import parse_loss_audit, compute_loss_audit
from decision_intelligence import recommend_actions


def examples():
    audit = "order_id,order_date,city,product,courier,amount_pkr,outcome,billed_freight_pkr,address_issue,confirmed_before_ship\n"
    for i in range(100):
        outcome = 'delivered' if i < 86 else 'returned' if i < 96 else 'refused'
        city = ['Lahore','Karachi','Multan'][i % 3]
        audit += f"H-{i},2026-12-{1+i%20:02d},{city},Tote,tcs,6450,{outcome},{250 if i<86 else 350},{int(i%3==0)},1\n"
    statement = ','.join(HEADER)+'\nCG-1042,tcs,DEMO-1042,delivered,6450,350,250,4200,100,\n'
    order = dict(order_id='CG-1042', amount_pkr=6450, courier='tcs', tracking='DEMO-1042',
                 outcome='delivered', evidence_outcome='delivered', evidence_courier='tcs',
                 tracking_number='DEMO-1042', billed_fee_paisa=None, data_source='SHOPIFY')
    return {
        'audit': dict(csv=audit, report=compute_loss_audit(parse_loss_audit(audit.encode()))),
        'statement': dict(csv=statement, report=reconcile(parse_statement(statement.encode()), {'CG-1042':order})),
        'advice': recommend_actions(order,{'rule_score':40}, address_detail={
            'city':'Lahore','completeness':'incomplete','issues':['too_short'],
            'missing_fields':['house','street','landmark'],'recommended_action':'Ask for the house or street and landmark.'}),
    }

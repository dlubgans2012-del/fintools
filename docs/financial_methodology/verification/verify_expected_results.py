"""Validate Capital Atlas specification numbers without importing the application.

Windows: python .\verification\verify_expected_results.py
Optional: python verify_expected_results.py path\13_financial_test_cases.json
Uses only the Python standard library. Does not call networks or modify fixtures.
"""
from pathlib import Path
from decimal import Decimal as D, localcontext
from fractions import Fraction as F
from datetime import date
import json, sys

def f(v): return F(str(v))
def dec(v):
    return D(v.numerator)/D(v.denominator) if isinstance(v,F) else D(str(v))
def rounded(v,exponent=2):
    """Exact rational ROUND_HALF_EVEN using integer quotient/remainder."""
    v=f(v); sign=-1 if v<0 else 1; v=abs(v)*10**exponent
    q,r=divmod(v.numerator,v.denominator)
    if 2*r>v.denominator or (2*r==v.denominator and q%2): q+=1
    return F(sign*q,10**exponent)

def xirr_bisection(rows):
    dates=[date.fromisoformat(x['date']) for x in rows]; origin=min(dates)
    flows=[(D(x['amount']),D((d-origin).days)/365) for x,d in zip(rows,dates)]
    def npv(rate): return sum((c/(1+rate)**t for c,t in flows),D(0))
    lo,hi=D('-.9'),D('1')
    assert npv(lo)*npv(hi)<0
    for _ in range(240):
        mid=(lo+hi)/2
        if npv(mid)>0: lo=mid
        else: hi=mid
    result=(lo+hi)/2
    assert abs(npv(result))<D('1e-32')
    return result

def calculate(case):
    a=case['input'];op=case['operation'];n=lambda k:f(a[k])
    if op=='net_worth':
        av=sum((f(x) for x in a['assets'] if x is not None),F(0));lv=sum(map(f,a['liabilities']),F(0))
        return {'known_net_subtotal':av-lv} if None in a['assets'] else {'assets':av,'liabilities':lv,'net_worth':av-lv}
    if op=='relative_change':
        out={'change':n('end')-n('start')}
        if n('start')>0:out['rate']=out['change']/n('start')
        return out
    if op=='net_worth_bridge':
        change=sum((n(x) for x in ['active','passive','capital_pnl','fx','capital_transfers','adjustments']),F(0))-n('expenses')
        return {'end':n('start')+change,'change':change}
    if op=='market_replacement':return {'net_worth':n('cash')+n('security_market_value')}
    if op=='fx_value':return {'value':n('amount')*n('base_per_currency')}
    if op=='fx_normalize':return {'quote_per_unit':n('rate')/n('nominal')}
    if op=='fx_cross':return {'usd_per_eur':n('uzs_per_eur')/n('uzs_per_usd')}
    if op=='fx_attribution':
        q,p0,p1,x0,x1=[n(k) for k in ['quantity','price0','price1','fx0','fx1']]
        return {'price_effect':q*(p1-p0)*x0,'fx_effect':q*p0*(x1-x0),'interaction':q*(p1-p0)*(x1-x0),'total':q*(p1*x1-p0*x0)}
    if op=='return_fx':return {'base_return':(1+n('local_return'))*(1+n('fx_return'))-1,'interaction':n('local_return')*n('fx_return')}
    if op=='base_currency_identity':
        assert a['currency']==a['base'];return {'value':n('amount'),'rate':F(1)}
    if op=='own_transfer':return {'source_after':n('source_before')-n('transfer')-n('fee'),'destination_after':n('destination_before')+n('transfer'),'income':F(0),'expense':n('fee'),'net_worth_change':-n('fee')}
    if op=='loan_drawdown':return {'cash_after':n('cash_before')+n('drawdown'),'principal_after':n('principal_before')+n('drawdown'),'income':F(0),'net_worth_change':F(0)}
    if op=='refund':return {'net_expense':n('original_expense')-n('refund'),'earned_income':F(0)}
    if op=='payroll':return {'cash_received':n('gross')-n('withheld_tax'),'income':n('gross'),'tax_expense':n('withheld_tax'),'net_worth_change':n('gross')-n('withheld_tax')}
    if op=='income':return {'total_income':n('salary')+n('passive')+n('other_income')}
    if op=='cash_flow':
        cfo=n('operating_in')-n('operating_out');cfi=-n('asset_purchase');cff=n('loan_draw')
        return {'cfo':cfo,'cfi':cfi,'cff':cff,'cash_flow':cfo+cfi+cff}
    if op=='free_cash_flow':return {'fcf':n('cfo')-n('mandatory_principal')-n('required_capex')}
    if op=='buy_position':
        basis=n('quantity')*n('price')+n('buy_fee');cash=n('cash_before')-basis;mv=n('quantity')*n('market_price')
        return {'cash_after':cash,'lot_basis':basis,'market_value':mv,'net_worth':cash+mv,'unrealized':mv-basis}
    if op=='trade_roundtrip':
        cost=n('quantity')*n('buy_price')+n('buy_fee');sale=n('quantity')*n('sell_price')-n('sell_fee')
        return {'realized':sale-cost,'net_sale':sale,'basis':cost}
    if op=='fifo_disposal':
        remain=n('sell_qty');disposed=F(0);remaining_qty=F(0);remaining_basis=F(0)
        for lot in a['lots']:
            q=f(lot['qty']);basis=f(lot['total_basis']);taken=min(q,remain)
            disposed+=basis*taken/q;remain-=taken;remaining_qty+=q-taken;remaining_basis+=basis*(q-taken)/q
        assert remain==0
        return {'disposed_basis':disposed,'realized':n('sell_qty')*n('sell_price')-n('sell_fee')-disposed,'remaining_qty':remaining_qty,'remaining_basis':remaining_basis}
    if op=='unrealized':return {'unrealized':n('market_value')-n('remaining_basis')}
    if op=='stock_split':
        qty=n('qty_before')*n('split_new')/n('split_old');return {'qty_after':qty,'basis_after':n('basis_before'),'unit_basis':n('basis_before')/qty,'income':F(0)}
    if op=='bond_coupon':return {'earned_coupon':n('coupon_received')-n('purchased_accrued_interest'),'receivable_recovered':n('purchased_accrued_interest'),'cash_received':n('coupon_received')}
    if op=='simple_interest':
        start=date.fromisoformat(a['start']);end=date.fromisoformat(a['end_exclusive']);days=(end-start).days;assert days>=0
        if a['day_count']=='ACT/ACT_ISDA':
            total=F(0);cur=start
            while cur<end:
                boundary=min(end,date(cur.year+1,1,1));year_days=(date(cur.year+1,1,1)-date(cur.year,1,1)).days
                total+=F((boundary-cur).days,year_days);cur=boundary
        else:total=F(days,365 if a['day_count']=='ACT/365F' else 360)
        interest=n('principal')*n('annual_rate')*total
        return {'unrounded_interest':interest,'settled_interest':rounded(interest),'days':days}
    if op=='capitalize_interest':return {'principal_after':n('principal_before')+n('accrued_interest'),'receivable_after':F(0),'additional_income':F(0),'cash_distributed':F(0)}
    if op=='pay_interest':return {'receivable_after':n('receivable_before')-n('payment'),'cash_after':n('cash_before')+n('payment'),'additional_income':F(0)}
    if op=='loan_payment':
        out={'principal_after':n('principal_before')-n('principal_paid'),'cash_out':n('principal_paid')+n('interest_paid')}
        if a['interest_previously_accrued']:out.update(additional_expense=F(0),net_worth_change_on_payment=F(0))
        else:out.update(expense=n('interest_paid'),net_worth_change=-n('interest_paid'))
        return out
    if op=='loan_effective_rate':return {'rate':(dec(n('repayment')/n('net_disbursed'))**(D(365)/a['days']))-1}
    if op=='dti':
        out={'burden_net':n('monthly_payments')/n('net_income')}
        if a['gross_income'] is not None:out['dti_gross']=n('monthly_payments')/n('gross_income')
        return out
    if op=='roi':return {'rate':(n('net_sale')+n('net_distributions')-n('initial_cost'))/n('initial_cost')}
    if op=='cagr':return {'rate':dec(n('terminal')/n('initial'))**(D(365)/a['days'])-1}
    if op=='xirr':
        if case['id']=='XIRR006':
            c=[f(x['amount']) for x in a['cashflows']];disc=c[1]**2-4*c[0]*c[2];assert disc==0
            return {'rate':-c[1]/(2*c[0])-1,'root_multiplicity':2}
        return {'rate':xirr_bisection(a['cashflows'])}
    if op=='twr':
        factor=F(1)
        for x in a['segments']:factor*=f(x['end_before_flow'])/f(x['begin_after_flow'])
        return {'rate':factor-1}
    if op=='modified_dietz':
        cf=sum((f(x['amount']) for x in a['cashflows']),F(0))
        weighted=sum((f(x['amount'])*F(a['days']-x['elapsed_days'],a['days']) for x in a['cashflows']),F(0))
        return {'rate':(n('end')-n('begin')-cf)/(n('begin')+weighted)}
    if op=='real_return':return {'rate':(1+n('nominal'))/(1+n('inflation'))-1}
    if op=='dividend_yield':return {'rate':n('dividend_per_share')/n('price')}
    if op=='net_return':return {'rate':(n('end')+n('gross_dividend')-n('withheld_tax')-n('separate_fee')-n('start'))/n('start')}
    if op=='savings_rate':
        out={'amount':n('disposable_cash_income')-n('consumption')}
        if n('disposable_cash_income')>0:out['rate']=out['amount']/n('disposable_cash_income')
        return out
    if op=='fi_target':return {'target':max(F(0),n('annual_spend')-n('external_income_outside_pool'))/n('withdrawal_rate')}
    if op=='emergency_coverage':return {'months':n('reserve')/n('monthly_essentials')}
    if op=='concentration':
        values=list(map(f,a['amounts']));s=sum(values);w=[v/s for v in values];hhi=sum(x*x for x in w)
        return {'hhi':hhi,'top1':max(w),'effective_n':1/hhi}
    if op=='future_value':
        i=(1+D(a['annual_effective']))**(D(1)/12)-1;balance=D(a['initial']);contribution=D(a['monthly_contribution'])
        for _ in range(a['months']):balance=balance*(1+i)+contribution
        return {'future_value':rounded(str(balance))}
    if op=='compound_interest':
        factor=(1+n('annual_nominal')/a['periods_per_year'])**(a['periods_per_year']*a['years'])
        return {'future_value':rounded(n('initial')*factor),'effective_rate':factor-1}
    if op=='round_money':return {'value':rounded(n('value'),a['currency_exponent'])}
    if op=='ownership_valuation':
        assert a['valuation_basis']=='full_object'
        return {'past_owned_value':n('full_object_value')*n('past_selected_share'),'current_owned_value':n('full_object_value')*n('current_selected_share')}
    if op=='loan_rate_reset':
        balance=n('principal');total=F(0);out={}
        for month in range(1,a['periods']+1):
            rate=n('initial_annual_nominal' if month<a['reset_period'] else 'reset_annual_nominal')/a['periods_per_year']
            if month in (1,a['reset_period']):
                pv_factor=sum(((1+rate)**-k for k in range(1,a['periods']-month+2)),F(0))
                payment=rounded(balance/pv_factor,a['currency_exponent'])
                out['initial_payment' if month==1 else 'reset_payment']=payment
                if month==a['reset_period']:out['balance_before_reset']=balance
            interest=rounded(balance*rate,a['currency_exponent'])
            paid=payment if month<a['periods'] else balance+interest
            balance-=paid-interest;total+=paid
        out.update(final_payment=paid,total_payments=total,total_interest=total-n('principal'),total_including_fee=total+n('upfront_fee'),ending_balance=balance)
        return out
    raise AssertionError('No independent numerical implementation: '+op)

def main():
    default=Path(__file__).resolve().parents[1]/'docs/13_financial_test_cases.json'
    if not default.exists():default=Path(__file__).resolve().parents[1]/'capital_atlas_methodology/13_financial_test_cases.json'
    path=Path(sys.argv[1]) if len(sys.argv)>1 else default
    data=json.loads(path.read_text(encoding='utf-8'));seen=set();passed=[];contract=[]
    with localcontext() as ctx:
        ctx.prec=50
        for case in data['cases']:
            assert case['id'] not in seen;seen.add(case['id'])
            assert all(k in case for k in data['case_required_fields'])
            assert isinstance(case['input'],dict) and isinstance(case['expected'],dict)
            assert isinstance(case['expected'].get('status'),str)
            assert all(isinstance(case[k],str) and case[k] for k in ['id','operation','description','rounding','rationale','stage'])
            assert D(case['tolerance']['absolute'])>=0 and D(case['tolerance']['relative'])>=0
            assert case['verification']['kind'] in ('arithmetic_oracle','contract_assertion')
            if case['verification']['kind']=='contract_assertion':contract.append(case['id']);continue
            calculated=calculate(case);tol=D(case['tolerance']['absolute'])
            numeric_fields=0
            for key,expect in case['expected'].items():
                if key=='status' or expect is None or isinstance(expect,(bool,list,dict)):continue
                try: expected=D(str(expect))
                except Exception:continue
                assert key in calculated,(case['id'],'missing calculated',key)
                got=dec(calculated[key]);assert abs(got-expected)<=tol,(case['id'],key,str(got),str(expected),str(tol))
                numeric_fields+=1
            assert numeric_fields>0,case['id']
            passed.append(case['id'])
        # Quadratic roots in the contract case are additionally verified analytically.
        for x in (F(11,10),F(6,5)):assert -100*x*x+230*x-132==0
        assert (date(2025,1,1)-date(2024,1,1)).days==366
        # Monthly tax and repayment examples independently use exact rational cents.
        balance=F(10000)
        for _ in range(12):
            interest=rounded(balance/100);tax=rounded(interest/10);balance+=interest-tax
        assert balance==F(1113509,100)
        balance=F(10000);total=F(0)
        for month in range(1,13):
            interest=rounded(balance/100);payment=F(88849,100) if month<12 else balance+interest
            balance-=payment-interest;total+=payment
        assert balance==0 and payment==F(88847,100) and total+100==F(1076186,100)
    print(json.dumps({'fixture_count':len(data['cases']),'independent_numeric_cases_passed':len(passed),'contract_cases_schema_checked_only':len(contract),'extra_checks':['quadratic roots','Gregorian366-day year','monthly deposit taxes with rational rounding','loan schedule with rational rounding'],'application_tested':False,'python_version':sys.version.split()[0]},ensure_ascii=False,indent=2))

if __name__=='__main__':main()

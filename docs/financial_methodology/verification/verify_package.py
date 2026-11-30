"""Read-only verification of the unpacked specification; standard library only."""
from pathlib import Path
import re,json,hashlib,sys
ROOT=Path(__file__).resolve().parents[1]
def main():
 docs=ROOT/'docs';texts={p.name:p.read_text(encoding='utf-8') for p in docs.iterdir() if p.is_file()}
 names=['00_executive_summary.md','01_product_research.md','02_accounting_methodology.md','03_financial_metrics.md','04_multicurrency_methodology.md','05_assets_and_liabilities.md','06_data_model.md','07_er_diagram.md','08_risk_methodology.md','09_financial_simulators.md','10_ai_advisor_methodology.md','11_import_requirements.md','12_security_requirements.md','13_financial_test_cases.json','14_development_roadmap.md','15_open_questions.md','16_sources.md']
 assert set(texts)==set(names)
 for n,s in texts.items():
  assert '\ufffd' not in s,n
  if n.endswith('.md'):
   assert not re.search(r'^\+(?:\||```|#|$|[А-Яа-я`])',s,re.M),n
   assert len(re.findall(r'^```',s,re.M))%2==0,n
   for b in re.findall(r'^```json\n(.*?)^```',s,re.M|re.S):json.loads(b)
 cards=re.split(r'(?=^## (?:CAP|INC|RET|DEBT|RES)\d{2}\.)',texts['03_financial_metrics.md'],flags=re.M)[1:]
 assert len(cards)==43
 for b in cards:
  b=re.split(r'\n## ',b,maxsplit=1)[0]
  assert [int(x) for x in re.findall(r'^(\d+)\. \*\*',b,re.M)]==list(range(1,13)),b[:80]
 assert len(re.findall(r'^### [AL]\d{2}\.',texts['05_assets_and_liabilities.md'],re.M))==15
 assert len(re.findall(r'^### R\d{2}\.',texts['08_risk_methodology.md'],re.M))==13
 assert len(re.findall(r'^## \d+\. SIM\d{2}',texts['09_financial_simulators.md'],re.M))==16
 for p in ['Portfolio Performance','Ghostfolio','Wealthfolio','Actual Budget','Firefly III','Kubera','Monarch','YNAB','Empower','Sharesight']:assert p in texts['01_product_research.md']
 for c in ['USD','EUR','RUB','UZS','THB','VND']:assert c in texts['04_multicurrency_methodology.md']
 assert 'Windows ACL' in texts['12_security_requirements.md']
 sources=set(re.findall(r'^\| ([PDFSM]\d{2}) \|',texts['16_sources.md'],re.M));refs=set()
 for s in texts.values():
  for bracket in re.findall(r'\[([^]\n]+)\]',s):
   refs.update(re.findall(r'\b[PDFSM]\d{2}\b',bracket))
   for p,a,b in re.findall(r'([PDFSM])(\d{2})[–-][PDFSM]?(\d{2})',bracket):refs.update(f'{p}{i:02}' for i in range(int(a),int(b)+1))
 assert not refs-sources,refs-sources
 fixtures=json.loads(texts['13_financial_test_cases.json']);ids={x['id'] for x in fixtures['cases']}
 groups={'net_worth':['NW001','NW004'],'fx_revaluation':['FX007','FX008'],'own_transfers':['ACC001','ACC002'],'asset_purchase_sale':['TRD001','TRD002','TRD003'],'interest_accrual':['DEP001'],'capitalization':['DEP005'],'loan_repayment':['DEBT001','DEBT002','DEBT006'],'investment_return':['RET001','RET006'],'xirr':['XIRR001','XIRR005','XIRR006'],'twr':['TWR001','TWR003'],'inflation':['RET004'],'financial_independence':['RES004','RES005'],'negative_flows':['XIRR008','RES002'],'zero_values':['NW002','NW006','SIM002'],'missing_data':['NW004','DEBT005','IMP005'],'missing_fx':['FX004'],'leap_year':['DEP002','XIRR002'],'month_year_boundaries':['DATE001','DEP003']}
 assert all(set(v)<=ids for v in groups.values())
 diagrams=re.findall(r'^```mermaid\n(.*?)^```',texts['07_er_diagram.md'],re.M|re.S)
 assert len(diagrams)==10 and all('erDiagram' in b for b in diagrams)
 assert 'holding_versions' in diagrams[-1]
 manifest=json.loads((ROOT/'manifest.json').read_text())
 for item in manifest['files']:
  b=(ROOT/item['path']).read_bytes();assert len(b)==item['bytes'] and hashlib.sha256(b).hexdigest()==item['sha256'],item['path']
 print(json.dumps(dict(required_documents=17,metric_cards_with_12_fields=43,products=10,asset_classes=15,risk_categories=13,simulators=16,required_test_groups=18,test_group_mapping=groups,fixture_count=len(ids),source_ids=len(sources),source_references_resolved=True,er_blocks=len(diagrams),manifest_files_verified=len(manifest['files']),application_tested=False),ensure_ascii=False,indent=2))
if __name__=='__main__':main()

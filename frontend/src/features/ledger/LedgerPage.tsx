import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ErrorPanel, Loading } from '../../app/Status';
import { FinancialNav } from '../../components/FinancialNav';
import { api } from '../../lib/api';
import { AccountPanel } from './AccountPanel';
import { SyntheticMode, useSyntheticMode } from './SyntheticMode';
import { EventHistory } from './EventHistory';
import { localDate, type ReferenceData, type Snapshot } from './ledger';

export function LedgerPage({ view }: { view: 'accounts' | 'events' }) {
  const mode = useSyntheticMode();
  const { enabled } = mode;
  const client = useQueryClient();
  const asOf = localDate();
  const reference = useQuery({ queryKey: ['ledger', 'reference'], queryFn: () => api<ReferenceData>('/ledger/reference') });
  const snapshot = useQuery({ queryKey: ['ledger', 'accounts', asOf], queryFn: () => api<Snapshot>(`/ledger/accounts?as_of=${asOf}`) });
  function refresh() {
    void client.invalidateQueries({ queryKey: ['ledger'] });
    void client.invalidateQueries({ queryKey: ['analytics'] });
    void client.invalidateQueries({ queryKey: ['fx'] });
  }

  return (
    <div className="ledger">
      <div className="page-heading">
        <h1>{view === 'accounts' ? 'Счета' : 'Доходы и расходы'}</h1>
        <p>{view === 'accounts' ? 'Остатки по проведённым операциям. Каждая валюта сверяется отдельно.' : 'Доходы, расходы, переводы и погашения по вашим счетам.'}</p>
      </div>
      <FinancialNav />
      <SyntheticMode {...mode} />
      {reference.data && snapshot.data ? (
        view === 'accounts' ?
          <AccountPanel snapshot={snapshot.data} reference={reference.data} enabled={enabled} refresh={refresh} /> :
          <EventHistory accounts={snapshot.data.accounts} reference={reference.data} enabled={enabled} refresh={refresh} />
      ) : reference.isError || snapshot.isError ? (
        <ErrorPanel label="Не удалось загрузить финансовую книгу." retry={() => { void reference.refetch(); void snapshot.refetch(); }} />
      ) : <Loading label="Загрузка финансовой книги…" />}
    </div>
  );
}

import { FlaskConical } from 'lucide-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { NavLink } from 'react-router-dom';
import { ErrorPanel, Loading } from '../../app/Status';
import { api } from '../../lib/api';
import { AccountPanel } from './AccountPanel';
import { EventHistory } from './EventHistory';
import { localDate, type ReferenceData, type Snapshot } from './ledger';

export function LedgerPage({ view }: { view: 'accounts' | 'events' }) {
  const [enabled, setEnabled] = useState(() => sessionStorage.getItem('capital-atlas-synthetic') === 'yes');
  const client = useQueryClient();
  const asOf = localDate();
  const reference = useQuery({ queryKey: ['ledger', 'reference'], queryFn: () => api<ReferenceData>('/ledger/reference') });
  const snapshot = useQuery({ queryKey: ['ledger', 'accounts', asOf], queryFn: () => api<Snapshot>(`/ledger/accounts?as_of=${asOf}`) });
  function refresh() {
    void client.invalidateQueries({ queryKey: ['ledger'] });
  }

  return (
    <div className="ledger">
      <div className="page-heading">
        <h1>{view === 'accounts' ? 'Счета' : 'Доходы и расходы'}</h1>
        <p>{view === 'accounts' ? 'Остатки по проведённым операциям. Каждая валюта сверяется отдельно.' : 'Доходы, расходы, переводы и погашения по вашим счетам.'}</p>
      </div>
      <nav className="ledger-nav" aria-label="Финансовая книга">
        <NavLink to="/accounts">Счета</NavLink>
        <NavLink to="/cash-flow">Операции</NavLink>
      </nav>
      <aside className="ledger-mode">
        <FlaskConical aria-hidden size={20} />
        <div>
          <strong>Тестовая финансовая книга</strong>
          <p>Используйте только вымышленные названия и суммы.</p>
          <label className="ledger-checkbox"><input type="checkbox" checked={enabled} onChange={(event) => {
            setEnabled(event.target.checked);
            sessionStorage.setItem('capital-atlas-synthetic', event.target.checked ? 'yes' : 'no');
          }} />Подтверждаю, что использую синтетические данные</label>
        </div>
      </aside>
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

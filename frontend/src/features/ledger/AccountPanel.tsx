import { Archive, Landmark, Plus, Wallet, CreditCard } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '../../components/ui/button';
import { accountLabels, displayDate, formatMinor, write, type Account, type Currency, type ReferenceData, type Snapshot } from './ledger';
import { useSubmission } from './useSubmission';

const accountIcons = { bank: Landmark, cash: Wallet, liability: CreditCard };

export function AccountPanel({ snapshot, reference, enabled, refresh }: {
  snapshot: Snapshot;
  reference: ReferenceData;
  enabled: boolean;
  refresh: () => void;
}) {
  const [adding, setAdding] = useState(false);
  const [showArchived, setShowArchived] = useState(false);
  const [archiving, setArchiving] = useState<string>();
  const [confirmingZero, setConfirmingZero] = useState<string>();
  const submission = useSubmission();
  const currencyByCode = new Map<string, Currency>(reference.currencies.map((currency) => [currency.code, currency]));
  const visible = snapshot.accounts.filter((account) => showArchived || !account.archived_at);

  function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const body = Object.fromEntries(fields);
    void submission.submit(JSON.stringify(body), (key) => write<Account>('/accounts', 'POST', body, key), () => {
      setAdding(false);
      refresh();
    });
  }

  function archive(account: Account) {
    void submission.submit(account.id, () => write<Account>(`/accounts/${account.id}/archive`, 'PUT'), () => {
      setArchiving(undefined);
      refresh();
    });
  }

  function confirmZero(event: FormEvent<HTMLFormElement>, account: Account) {
    event.preventDefault();
    const effective_date = new FormData(event.currentTarget).get('effective_date');
    const body = { effective_date };
    void submission.submit(JSON.stringify([account.id, body]), () => write<Account>(
      `/accounts/${account.id}/opening-zero`, 'PUT', body,
    ), () => {
      setConfirmingZero(undefined);
      refresh();
    });
  }

  return (
    <>
      <section className="ledger-balances" aria-label="Сверка по валютам">
        {snapshot.balances.map((balance) => {
          const exponent = currencyByCode.get(balance.currency_code)!.exponent;
          return (
            <article className="panel ledger-balance" key={balance.currency_code}>
              <span className="ledger-currency">{balance.currency_code}</span>
              {!balance.opening_balances_complete && <p>По журналу. Часть начальных остатков не подтверждена.</p>}
              <dl>
                <div><dt>Активы</dt><dd>{formatMinor(balance.assets_minor, exponent)}</dd></div>
                <div><dt>Обязательства</dt><dd>{formatMinor(balance.liabilities_minor, exponent)}</dd></div>
                <div className="ledger-net"><dt>Чистый капитал</dt><dd>{formatMinor(balance.net_worth_minor, exponent)}</dd></div>
              </dl>
            </article>
          );
        })}
      </section>

      <section className="panel ledger-panel" aria-labelledby="account-list-title">
        <div className="ledger-toolbar">
          <h2 id="account-list-title">Мои счета</h2>
          <Button disabled={!enabled} onClick={() => { setAdding(!adding); submission.setError(''); }}>
            <Plus aria-hidden />Добавить счёт
          </Button>
        </div>
        {adding && (
          <form className="ledger-form" onSubmit={add}>
            <fieldset disabled={!enabled || submission.busy}>
              <div className="ledger-fields">
                <label>Название счёта<input name="name" required maxLength={100} autoFocus /></label>
                <label>Тип счёта<select name="kind">{Object.entries(accountLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
                <label>Валюта<select name="currency_code" defaultValue={reference.base_currency}>{reference.currencies.map(({ code, name }) => <option key={code} value={code}>{code} · {name}</option>)}</select></label>
              </div>
              <div className="ledger-actions">
                <Button type="submit">Сохранить счёт</Button>
                <Button type="button" variant="outline" onClick={() => setAdding(false)}>Отмена</Button>
              </div>
            </fieldset>
          </form>
        )}
        {snapshot.accounts.some((account) => account.archived_at) && (
          <label className="ledger-checkbox"><input type="checkbox" checked={showArchived} onChange={(event) => setShowArchived(event.target.checked)} />Показать архивные счета</label>
        )}
        {!visible.length ? <p className="ledger-empty">Здесь появятся остатки после добавления счёта и проведения операций.</p> : (
          <ul className="ledger-list">
            {visible.map((account) => {
              const Icon = accountIcons[account.kind];
              const exponent = currencyByCode.get(account.currency_code)!.exponent;
              return (
                <li className="ledger-account" key={account.id}>
                  <span className="ledger-icon"><Icon size={19} aria-hidden /></span>
                  <div className="ledger-item-name">
                    <strong>{account.name}</strong>
                    <small>{accountLabels[account.kind]} · {account.currency_code}{account.archived_at && ' · В архиве'}</small>
                    {account.opening_status === 'unknown' && <small>Начальный остаток не подтверждён</small>}
                    {account.opening_status === 'confirmed_zero' && account.opening_date && <small>Начальный ноль на {displayDate(account.opening_date)}</small>}
                  </div>
                  <strong className="ledger-amount" data-testid="account-balance">{formatMinor(account.balance_minor, exponent, account.currency_code)}</strong>
                  <div className="ledger-actions">
                    {archiving === account.id ? (
                      <>
                        <Button size="sm" variant="outline" disabled={!enabled || submission.busy} onClick={() => archive(account)}>Подтвердить архивирование</Button>
                        <Button size="sm" variant="ghost" onClick={() => setArchiving(undefined)}>Отмена</Button>
                      </>
                    ) : (
                      <>
                        <Button size="sm" variant="outline" asChild><Link to={`/cash-flow?account=${account.id}`}>История</Link></Button>
                        {!account.archived_at && <Button size="sm" variant="ghost" aria-label={`Архивировать счёт ${account.name}`} disabled={!enabled} onClick={() => { setArchiving(account.id); submission.setError(''); }}><Archive aria-hidden /></Button>}
                      </>
                    )}
                  </div>
                  {!account.archived_at && account.opening_status === 'unknown' && (
                    confirmingZero === account.id ? (
                      <form className="ledger-fields ledger-opening" onSubmit={(event) => confirmZero(event, account)}>
                        <label>Дата начального нуля<input name="effective_date" type="date" defaultValue={snapshot.as_of} max={snapshot.as_of} required /></label>
                        <div className="ledger-actions">
                          <Button type="submit" size="sm" disabled={!enabled || submission.busy}>Сохранить подтверждение</Button>
                          <Button type="button" size="sm" variant="ghost" onClick={() => setConfirmingZero(undefined)}>Отмена</Button>
                        </div>
                      </form>
                    ) : <Button className="ledger-opening" size="sm" variant="ghost" disabled={!enabled} onClick={() => {
                      setConfirmingZero(account.id);
                      submission.setError('');
                    }}>Подтвердить начальный ноль<span className="sr-only"> для счёта {account.name}</span></Button>
                  )}
                </li>
              );
            })}
          </ul>
        )}
        {submission.error && <p className="action-error" role="alert">{submission.error}</p>}
      </section>
    </>
  );
}

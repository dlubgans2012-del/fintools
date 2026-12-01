import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { ErrorPanel, Loading } from '../../app/Status';
import { Button } from '../../components/ui/button';
import { api } from '../../lib/api';
import { errorMessage } from '../ledger/ledger';
import { SyntheticMode, useSyntheticMode } from '../ledger/SyntheticMode';
import { FinancialNav } from '../../components/FinancialNav';
import { analyticsWrite, categoryLabel, sources, type Category } from './analytics';

export function CategoriesPage() {
  const mode = useSyntheticMode();
  const [kind, setKind] = useState<Category['kind']>('expense');
  const [showArchive, setShowArchive] = useState(false);
  const [rename, setRename] = useState<string>();
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState('');
  const client = useQueryClient();
  const query = useQuery({ queryKey: ['analytics', 'categories'], queryFn: () => api<Category[]>('/analytics/categories') });
  const catalog = query.data ?? [];

  async function save(path: string, method: 'POST' | 'PUT' | 'PATCH', body?: object) {
    if (saving || !mode.enabled) return false;
    setSaving(true); setError(''); setStatus('');
    try {
      const result = await analyticsWrite<Category>(path, method, body);
      client.setQueryData<Category[]>(['analytics', 'categories'], (previous = []) =>
        [...previous.filter(({ code }) => code !== result.code), result].sort((first, second) => first.name.localeCompare(second.name, 'ru')));
      void client.invalidateQueries({ queryKey: ['ledger', 'reference'] });
      void client.invalidateQueries({ queryKey: ['analytics'] });
      setRename(undefined);
      setStatus(method === 'PUT' ? 'Категория в архиве.' : 'Категория сохранена.');
      return true;
    } catch (failure) {
      setError(errorMessage(failure));
      return false;
    } finally {
      setSaving(false);
    }
  }

  function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    void save('/categories', 'POST', {
      name: fields.get('name'), kind,
      parent_code: fields.get('parent') || null,
      income_source: kind === 'income' ? fields.get('source') : null,
    }).then((success) => { if (success) form.reset(); });
  }

  return <div className="analytics-page">
    <div className="page-heading"><h1>Категории</h1></div>
    <FinancialNav />
    <SyntheticMode {...mode} />
    {query.isError ? <ErrorPanel label="Не удалось загрузить категории." retry={() => void query.refetch()} /> :
      query.isPending ? <Loading label="Загрузка категорий…" /> :
      <section className="panel ledger-panel analytics-panel">
        <div className="ledger-toolbar"><h2>Справочник категорий</h2>
          <label className="ledger-checkbox"><input type="checkbox" checked={showArchive} onChange={(event) => setShowArchive(event.target.checked)} />Показывать архивные</label>
        </div>
        {error && <p className="action-error" role="alert">{error}</p>}
        {status && <p className="analytics-help" role="status">{status}</p>}
        <form className="ledger-form" onSubmit={create}>
          <h3>Новая категория</h3>
          <fieldset disabled={!mode.enabled || saving}>
            <div className="ledger-fields">
              <label>Название категории<input name="name" required maxLength={100} /></label>
              <label>Тип категории<select value={kind} onChange={(event) => setKind(event.target.value as Category['kind'])}>
                <option value="expense">Расход</option><option value="income">Доход</option>
              </select></label>
              <label>Родительская категория<select key={kind} name="parent">
                <option value="">Нет</option>
                {catalog.filter((item) => !item.archived_at && item.kind === kind)
                  .map((item) => <option value={item.code} key={item.code}>{categoryLabel(item, catalog)}</option>)}
              </select></label>
              {kind === 'income' && <label>Источник дохода<select name="source" required defaultValue="">
                <option value="" disabled>Выберите источник</option>
                {Object.entries(sources).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select></label>}
            </div>
            <div className="ledger-actions"><Button type="submit">Создать категорию</Button></div>
          </fieldset>
        </form>
        {(['income', 'expense'] as const).map((group) => <section className="analytics-category-group" key={group}>
          <h3>{group === 'income' ? 'Доходы' : 'Расходы'}</h3>
          <ul className="analytics-breakdown">{catalog.filter((item) => item.kind === group && (showArchive || !item.archived_at)).map((item) => <li key={item.code}>
            <div><span>{categoryLabel(item, catalog)}{item.income_source && <small>{sources[item.income_source]}</small>}</span>
              <div className="ledger-actions">
                <Button type="button" variant="outline" size="sm" aria-label={`Переименовать: ${item.name}`} disabled={!mode.enabled || saving} onClick={() => setRename(item.code)}>Переименовать</Button>
                {!item.archived_at && <Button type="button" variant="ghost" size="sm" aria-label={`Архивировать: ${item.name}`} disabled={!mode.enabled || saving} onClick={() => void save(`/categories/${item.code}/archive`, 'PUT')}>В архив</Button>}
              </div>
            </div>
            {rename === item.code && <form className="ledger-form" onSubmit={(event) => {
              event.preventDefault();
              const name = new FormData(event.currentTarget).get('name');
              void save(`/categories/${item.code}`, 'PATCH', { name });
            }}>
              <div className="ledger-fields"><label>Новое название<input name="name" autoFocus defaultValue={item.name} maxLength={100} required /></label></div>
              <div className="ledger-actions"><Button type="submit" disabled={!mode.enabled || saving}>Сохранить название</Button>
                <Button type="button" variant="ghost" onClick={() => setRename(undefined)}>Отмена</Button></div>
            </form>}
          </li>)}</ul>
        </section>)}
      </section>}
  </div>;
}

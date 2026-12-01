import { FlaskConical } from 'lucide-react';
import { useState } from 'react';

export function useSyntheticMode() {
  const [enabled, setEnabled] = useState(() => sessionStorage.getItem('capital-atlas-synthetic') === 'yes');
  return {
    enabled,
    change: (value: boolean) => {
      setEnabled(value);
      sessionStorage.setItem('capital-atlas-synthetic', value ? 'yes' : 'no');
    },
  };
}

export function SyntheticMode({ enabled, change }: ReturnType<typeof useSyntheticMode>) {
  return (
    <aside className="ledger-mode">
      <FlaskConical aria-hidden size={20} />
      <div>
        <strong>Тестовая финансовая книга</strong>
        <p>Используйте только вымышленные названия и суммы.</p>
        <label className="ledger-checkbox"><input type="checkbox" checked={enabled} onChange={(event) => change(event.target.checked)} />Подтверждаю, что использую синтетические данные</label>
      </div>
    </aside>
  );
}

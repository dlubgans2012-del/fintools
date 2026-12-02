import { Link } from 'react-router-dom';
import { CircleDollarSign, Monitor, PanelLeft, SunMoon } from 'lucide-react';
import { useOutletContext } from 'react-router-dom';
import { SegmentedControl } from '../../components/SegmentedControl';
import { Card } from '../../components/ui/card';
import type { PreferencesContext } from './preferences';

export function SettingsPage() {
  const { preferences, save, saving } = useOutletContext<PreferencesContext>();
  return (
    <>
      <div className="page-heading">
        <h1>Настройки</h1>
        <p>Параметры интерфейса сохраняются на этом компьютере.</p>
      </div>
      <Card className="settings-card">
        <h2><Monitor size={19} aria-hidden /> Интерфейс</h2>
        <div className="setting-row">
          <div className="setting-label"><SunMoon size={18} aria-hidden /><span>Оформление</span></div>
          <SegmentedControl
            label="Тема оформления"
            items={[{ value: 'dark', label: 'Тёмная' }, { value: 'light', label: 'Светлая' }]}
            value={preferences.theme}
            onChange={(theme) => save({ theme })}
            disabled={saving}
          />
        </div>
        <div className="setting-row">
          <div className="setting-label"><PanelLeft size={18} aria-hidden /><span>Боковое меню на компьютере</span></div>
          <SegmentedControl
            label="Вид бокового меню"
            items={[{ value: 'expanded', label: 'Развёрнутое' }, { value: 'collapsed', label: 'Свёрнутое' }]}
            value={preferences.sidebar_collapsed ? 'collapsed' : 'expanded'}
            onChange={(value) => save({ sidebar_collapsed: value === 'collapsed' })}
            disabled={saving}
          />
        </div>
      </Card>
      <Card className="settings-card">
        <h2><CircleDollarSign size={19} aria-hidden /> Базовая валюта</h2>
        <div className="setting-row">
          <p id="currency-note">USD используется демонстрационной книгой. <Link to="/fx-rates">Валюту финансовой книги можно изменить в разделе «Валютные курсы».</Link></p>
          <select className="setting-select" aria-label="Базовая валюта" aria-describedby="currency-note" disabled value={preferences.base_currency}>
            <option value="USD">USD · Доллар США</option>
          </select>
        </div>
      </Card>
    </>
  );
}

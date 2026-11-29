import { Layers3, PanelLeftClose, PanelLeftOpen } from 'lucide-react';
import { Link, NavLink } from 'react-router-dom';
import { Button } from '../components/ui/button';
import { Tooltip, TooltipContent, TooltipTrigger } from '../components/ui/tooltip';
import { navigation, settingsDestination, type Destination } from './navigation';

export function Brand({ compact = false, onNavigate }: { compact?: boolean; onNavigate?: (path: string) => void }) {
  return (
    <Link to="/" className="brand" aria-label="Capital Atlas — обзор" onClick={() => onNavigate?.('/')}>
      <span className="brand-mark"><Layers3 size={21} strokeWidth={1.9} aria-hidden /></span>
      {!compact && <span>Capital <b>Atlas</b></span>}
    </Link>
  );
}

function SideLink({ item, compact, onNavigate }: {
  item: Destination;
  compact: boolean;
  onNavigate?: (path: string) => void;
}) {
  const navLink = (
    <NavLink to={item.path} end className="side-link" aria-label={item.label} onClick={() => onNavigate?.(item.path)}>
      <item.icon size={17} strokeWidth={1.7} aria-hidden />
      {!compact && <span>{item.label}</span>}
    </NavLink>
  );
  return compact ? (
    <Tooltip>
      <TooltipTrigger asChild>{navLink}</TooltipTrigger>
      <TooltipContent side="right" sideOffset={8}>{item.label}</TooltipContent>
    </Tooltip>
  ) : navLink;
}

export function SidebarNavigation({ compact = false, onNavigate }: {
  compact?: boolean;
  onNavigate?: (path: string) => void;
}) {
  return (
    <nav className="sidebar-nav" aria-label="Основная навигация">
      <div className="nav-groups">
        {navigation.map((group) => (
          <div className="nav-group" key={group.label}>
            {!compact && <div className="nav-heading">{group.label}</div>}
            {group.items.map((item) => (
              <SideLink key={item.path} item={item} compact={compact} onNavigate={onNavigate} />
            ))}
          </div>
        ))}
      </div>
      <div className="nav-settings">
        <SideLink item={settingsDestination} compact={compact} onNavigate={onNavigate} />
      </div>
    </nav>
  );
}

export function Sidebar({ compact, toggle, disabled }: {
  compact: boolean;
  toggle: () => void;
  disabled: boolean;
}) {
  return (
    <aside className={`desktop-sidebar${compact ? ' sidebar-compact' : ''}`}>
      <Brand compact={compact} />
      <SidebarNavigation compact={compact} />
      <div className="sidebar-footer">
        <Button
          variant="ghost"
          className="collapse-button"
          aria-label={compact ? 'Развернуть меню' : 'Свернуть меню'}
          aria-expanded={!compact}
          disabled={disabled}
          onClick={toggle}
        >
          {compact ? <PanelLeftOpen aria-hidden /> : <PanelLeftClose aria-hidden />}
          {!compact && <span>Свернуть меню</span>}
        </Button>
      </div>
    </aside>
  );
}

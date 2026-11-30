import { ChevronRight, Menu, Moon, Sun, X } from 'lucide-react';
import { Dialog } from 'radix-ui';
import { useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { Button } from '../components/ui/button';
import { Tooltip, TooltipContent, TooltipTrigger } from '../components/ui/tooltip';
import type { Theme } from '../features/settings/preferences';
import { Brand, SidebarNavigation } from './Sidebar';

export function Header({ label, theme, toggleTheme, disabled }: {
  label: string;
  theme: Theme;
  toggleTheme: () => void;
  disabled: boolean;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const { pathname } = useLocation();
  const navigated = useRef(false);

  function closeAfterNavigation(path: string) {
    navigated.current = path !== (pathname.replace(/\/$/, '') || '/');
    setMenuOpen(false);
  }

  const themeLabel = theme === 'dark' ? 'Включить светлую тему' : 'Включить тёмную тему';
  return (
    <header className="topbar">
      <div className="topbar-inner">
        <Dialog.Root open={menuOpen} onOpenChange={setMenuOpen}>
          <Dialog.Trigger asChild>
            <Button variant="ghost" size="icon" className="icon-button mobile-menu-button" aria-label="Открыть меню">
              <Menu aria-hidden />
            </Button>
          </Dialog.Trigger>
          <Dialog.Portal>
            <Dialog.Overlay className="mobile-overlay" />
            <Dialog.Content className="mobile-drawer" aria-describedby={undefined} onCloseAutoFocus={(event) => {
              if (!navigated.current) return;
              navigated.current = false;
              event.preventDefault();
              document.getElementById('main-content')?.focus();
            }}>
              <Dialog.Title className="sr-only">Меню Capital Atlas</Dialog.Title>
              <div className="drawer-heading">
                <Brand onNavigate={closeAfterNavigation} />
                <Dialog.Close asChild>
                  <Button variant="ghost" size="icon" className="icon-button" aria-label="Закрыть меню">
                    <X aria-hidden />
                  </Button>
                </Dialog.Close>
              </div>
              <SidebarNavigation onNavigate={closeAfterNavigation} />
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>

        <div className="breadcrumb">
          <span className="breadcrumb-root">Рабочее пространство</span>
          <ChevronRight size={14} className="breadcrumb-divider" aria-hidden />
          <span className="breadcrumb-current">{label}</span>
        </div>

        <div className="topbar-actions">
          <span className="demo-badge"><span aria-hidden /> Демо</span>
          <Tooltip>
            <TooltipTrigger asChild>
              <Button variant="ghost" size="icon" className="icon-button theme-button" aria-label={themeLabel} disabled={disabled} onClick={toggleTheme}>
                {theme === 'dark' ? <Sun aria-hidden /> : <Moon aria-hidden />}
              </Button>
            </TooltipTrigger>
            <TooltipContent sideOffset={8}>{themeLabel}</TooltipContent>
          </Tooltip>
        </div>
      </div>
    </header>
  );
}

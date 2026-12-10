import React from 'react';
import { ShieldAlert, MessagesSquare, Radar, FileText, Sun, Moon } from 'lucide-react';
import type { PageRoute } from '../assets/knowledgeData';

interface AppHeaderProps {
  activeRoute: Exclude<PageRoute, 'hero'>;
  onNavigate: (route: PageRoute, itemId?: string) => void;
  rightSlot?: React.ReactNode;
  isDark: boolean;
  onToggleTheme: () => void;
}

export function AppHeader({
  activeRoute,
  onNavigate,
  rightSlot,
  isDark,
  onToggleTheme,
}: AppHeaderProps) {
  const navItems: Array<{
    route: Exclude<PageRoute, 'hero'>;
    label: string;
    icon: React.ReactNode;
  }> = [
    {
      route: 'chat',
      label: 'Cyberguard Chat',
      icon: <MessagesSquare className="w-4 h-4 shrink-0" aria-hidden="true" />,
    },
    {
      route: 'cve',
      label: 'CVE and ATT&CK',
      icon: <Radar className="w-4 h-4 shrink-0" aria-hidden="true" />,
    },
    {
      route: 'report',
      label: 'Report Generator',
      icon: <FileText className="w-4 h-4 shrink-0" aria-hidden="true" />,
    },
  ];

  return (
    <header className="sticky top-0 z-30 h-14 px-gutter-md md:px-gutter-lg bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest border-b border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-between gap-gutter-md">
      <div className="flex items-center gap-gutter-md md:gap-gutter-lg min-w-0">
        <button
          type="button"
          onClick={() => onNavigate('hero')}
          className="flex items-center gap-gutter-sm group focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent rounded-sm whitespace-nowrap shrink-0 cursor-pointer"
        >
          <div className="w-8 h-8 rounded-sm bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary flex items-center justify-center">
            <ShieldAlert className="w-4 h-4" aria-hidden="true" />
          </div>
          <span className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface group-hover:text-light-primary dark:group-hover:text-dark-primary transition-colors">
            CyberGuard
          </span>
        </button>

        <nav aria-label="Navegación principal" className="flex items-center gap-gutter-xs overflow-x-auto">
          {navItems.map((item) => {
            const isActive = activeRoute === item.route;
            return (
              <button
                key={item.route}
                type="button"
                onClick={() => onNavigate(item.route)}
                aria-current={isActive ? 'page' : undefined}
                className={`inline-flex items-center gap-gutter-xs px-gutter-sm md:px-gutter-md py-gutter-xs rounded-sm font-body text-label-lg whitespace-nowrap shrink-0 transition-colors cursor-pointer ${
                  isActive
                    ? 'bg-light-surface-container-high dark:bg-dark-surface-container-high text-light-primary dark:text-dark-primary border border-light-primary/50 dark:border-dark-primary/50'
                    : 'text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface hover:bg-light-surface-container dark:hover:bg-dark-surface-container border border-transparent'
                }`}
              >
                {item.icon}
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>
      </div>

      <div className="flex items-center gap-gutter-sm shrink-0">
        {rightSlot && <div className="hidden md:flex items-center gap-gutter-sm">{rightSlot}</div>}
        <button
          type="button"
          onClick={onToggleTheme}
          aria-label={isDark ? 'Cambiar a modo claro' : 'Cambiar a modo oscuro'}
          className="inline-flex items-center justify-center w-8 h-8 rounded-sm bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant border border-light-outline-variant dark:border-dark-outline-variant hover:text-light-primary dark:hover:text-dark-primary transition-colors cursor-pointer"
        >
          {isDark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
        </button>
      </div>
    </header>
  );
}

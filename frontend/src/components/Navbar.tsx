import React from 'react';
import { SessionInfo } from '../lib/types';

interface NavbarProps {
  session: SessionInfo | null;
  darkMode: boolean;
  onToggleDarkMode: () => void;
  onBrandClick: () => void;
  onLoginClick?: () => void;
  onLogoutClick?: () => void;
  showProfile?: boolean;
}

function initialsFromName(name: string): string {
  const parts = (name || 'Guest').trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return 'GR';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

export const Navbar: React.FC<NavbarProps> = ({
  session,
  darkMode,
  onToggleDarkMode,
  onBrandClick,
  onLoginClick,
  onLogoutClick,
  showProfile = false,
}) => {
  return (
    <header className="w-full bg-light-secondary-container dark:bg-dark-secondary-container border-b border-light-outline-variant dark:border-dark-outline-variant">
      <div className="max-w-7xl mx-auto px-page-margin py-gutter-md flex items-center justify-between gap-gutter-md min-h-[72px]">
        <button
          type="button"
          onClick={onBrandClick}
          className="flex items-center gap-gutter-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-light-primary rounded"
        >
          <img
            src="/assets/cleardoc-logo.png"
            alt="ClearDoc logo"
            className="w-10 h-10 rounded object-cover"
          />
          <span className="font-title text-title-lg text-light-on-surface dark:text-dark-on-surface">
            ClearDoc
          </span>
        </button>

        <div className="flex items-center gap-gutter-md">
          {showProfile && session?.authenticated ? (
            <div className="flex items-center gap-gutter-md">
              <div className="flex flex-col items-center gap-gutter-xs">
                <div className="w-9 h-9 rounded-full bg-light-primary text-light-on-primary flex items-center justify-center font-label text-label-md">
                  <span>{initialsFromName(session.display_name)}</span>
                </div>
                <span className="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface leading-none">
                  {session.display_name}
                </span>
              </div>
              {onLogoutClick && (
                <button
                  type="button"
                  onClick={onLogoutClick}
                  className="px-gutter-md py-1.5 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-high transition-colors duration-state-change"
                >
                  Sign out
                </button>
              )}
            </div>
          ) : (
            onLoginClick && (
              <button
                type="button"
                onClick={onLoginClick}
                className="inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-2.5 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-lg hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-high transition-colors duration-state-change"
              >
                <span>Login</span>
              </button>
            )
          )}

          <button
            type="button"
            aria-label={darkMode ? 'Switch to light mode' : 'Switch to dark mode'}
            onClick={onToggleDarkMode}
            className="inline-flex items-center justify-center w-10 h-10 rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-high transition-colors duration-state-change"
          >
            <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
              {darkMode ? 'light_mode' : 'dark_mode'}
            </span>
          </button>
        </div>
      </div>
    </header>
  );
};

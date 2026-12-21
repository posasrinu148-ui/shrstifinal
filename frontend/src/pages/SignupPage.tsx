import React, { useState } from 'react';
import { Navbar } from '../components/Navbar';

interface SignupPageProps {
  darkMode: boolean;
  authConfigured: boolean;
  onToggleDarkMode: () => void;
  onBrandClick: () => void;
  onContinueGuest: (displayName: string) => void;
  onGoLogin: () => void;
  onGoogleNotice: () => void;
}

export const SignupPage: React.FC<SignupPageProps> = ({
  darkMode,
  authConfigured,
  onToggleDarkMode,
  onBrandClick,
  onContinueGuest,
  onGoLogin,
  onGoogleNotice,
}) => {
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');

  return (
    <div className="min-h-screen flex flex-col bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest">
      <Navbar
        session={null}
        darkMode={darkMode}
        onToggleDarkMode={onToggleDarkMode}
        onBrandClick={onBrandClick}
      />

      <main className="flex-1 flex items-center justify-center px-gutter-md py-section">
        <div className="w-full max-w-md rounded-lg bg-light-surface-container-lowest dark:bg-dark-surface-container-low text-light-on-surface dark:text-dark-on-surface p-gutter-xl border border-light-outline-variant dark:border-dark-outline-variant shadow-sm flex flex-col gap-gutter-lg">
          <header className="flex flex-col gap-gutter-xs">
            <h1 className="font-headline text-headline-md">Create your account</h1>
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              {authConfigured
                ? 'Start proofreading documents with ClearDoc.'
                : 'Persistent user accounts and passwords are not included in this MVP schema. Entering your name starts a private server-issued guest session.'}
            </p>
          </header>

          <form
            className="flex flex-col gap-gutter-md"
            onSubmit={(e) => {
              e.preventDefault();
              const combined = `${firstName} ${lastName}`.trim() || 'Guest Reviewer';
              onContinueGuest(combined);
            }}
          >
            <label className="flex flex-col gap-gutter-xs w-full">
              <span className="font-label text-label-md">First name</span>
              <input
                type="text"
                value={firstName}
                onChange={(e) => setFirstName(e.target.value)}
                placeholder="First name"
                className="w-full px-gutter-md py-2.5 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-body text-body-md focus:border-light-primary focus:ring-1 focus:ring-light-primary"
              />
            </label>

            <label className="flex flex-col gap-gutter-xs w-full">
              <span className="font-label text-label-md">Last name</span>
              <input
                type="text"
                value={lastName}
                onChange={(e) => setLastName(e.target.value)}
                placeholder="Last name"
                className="w-full px-gutter-md py-2.5 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-body text-body-md focus:border-light-primary focus:ring-1 focus:ring-light-primary"
              />
            </label>

            {authConfigured && (
              <>
                <label className="flex flex-col gap-gutter-xs w-full">
                  <span className="font-label text-label-md">Email</span>
                  <input
                    type="email"
                    placeholder="you@example.com"
                    inputMode="email"
                    className="w-full px-gutter-md py-2.5 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-body text-body-md focus:border-light-primary focus:ring-1 focus:ring-light-primary"
                  />
                </label>
                <label className="flex flex-col gap-gutter-xs w-full">
                  <span className="font-label text-label-md">Create a password</span>
                  <input
                    type="password"
                    placeholder="Create a password"
                    autoComplete="new-password"
                    className="w-full px-gutter-md py-2.5 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-body text-body-md focus:border-light-primary focus:ring-1 focus:ring-light-primary"
                  />
                </label>
              </>
            )}

            <button
              type="submit"
              className="w-full mt-gutter-xs inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-3 rounded bg-light-primary text-light-on-primary font-label text-label-lg hover:bg-light-secondary transition-colors duration-state-change"
            >
              <span>{authConfigured ? 'Create account' : 'Start Guest Session'}</span>
            </button>

            <button
              type="button"
              onClick={onGoogleNotice}
              className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-3 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-lg hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-high transition-colors duration-state-change"
            >
              <svg className="w-4 h-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" fill="#4285F4" />
                <path d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" fill="#34A853" />
                <path d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z" fill="#FBBC05" />
                <path d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" fill="#EA4335" />
              </svg>
              <span>Continue with Google</span>
            </button>

            <button
              type="button"
              onClick={onGoLogin}
              className="text-center font-body text-body-sm underline text-light-on-surface-variant dark:text-dark-on-surface-variant"
            >
              Already have a session? Back to Login
            </button>
          </form>
        </div>
      </main>
    </div>
  );
};
